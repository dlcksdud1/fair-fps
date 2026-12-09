import asyncio
import json
import secrets
import unittest
from unittest.mock import patch

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from server import secure_server
from server.game_core import GameCore


class MemorySecurityStore:
    def __init__(self):
        self.events = []
        self.banned = {}
        self.sessions = {}

    async def record_event(self, player_id, event_type, detail, ip_address=None):
        self.events.append((player_id, event_type, detail, ip_address))

    async def start_or_resume_session(self, token, display_name, ip_address):
        session_id = self.sessions.get(token) if token else None
        if session_id in self.banned:
            return {"error": "banned", "session_id": session_id,
                    "reason": self.banned[session_id]}
        if session_id is None:
            token = secrets.token_urlsafe(32)
            session_id = secrets.token_hex(16)
            self.sessions[token] = session_id
        return {"session_id": session_id, "token": token}

    async def ban_player(self, player_id, reason, ip_address=None):
        self.banned[player_id] = reason


class SecureServerIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = MemorySecurityStore()
        self.game = GameCore("secure", security_store=self.store)
        self.game_patch = patch.object(secure_server, "game", self.game)
        self.store_patch = patch.object(secure_server, "store", self.store)
        self.game_patch.start()
        self.store_patch.start()
        self.server = await serve(secure_server.handle, "127.0.0.1", 0, max_size=8192)
        self.port = self.server.sockets[0].getsockname()[1]
        self.clients = []

    async def asyncTearDown(self):
        for client in self.clients:
            await client.close()
        self.server.close()
        await self.server.wait_closed()
        if self.game.match_task is not None and not self.game.match_task.done():
            self.game.match_task.cancel()
            await asyncio.gather(self.game.match_task, return_exceptions=True)
        self.store_patch.stop()
        self.game_patch.stop()

    async def connect_player(self, display_name):
        client = await connect(f"ws://127.0.0.1:{self.port}/ws")
        self.clients.append(client)
        await client.send(json.dumps({
            "type": "join", "display_name": display_name, "session_token": "",
        }))
        welcome = await self.receive_type(client, "welcome")
        return client, int(welcome["id"]), welcome["session_token"]

    async def receive_type(self, client, message_type):
        while True:
            raw = await asyncio.wait_for(client.recv(), timeout=3)
            message = json.loads(raw)
            if message.get("type") == message_type:
                return message

    async def test_gameplay_validation_strikes_and_reconnect_ban(self):
        player_one, slot_one, token_one = await self.connect_player("Test One")
        player_two, slot_two, _token_two = await self.connect_player("Test Two")
        session_one = self.game.player_ids[slot_one]
        self.assertEqual((slot_one, slot_two), (1, 2))

        # Normal movement is accepted and the server publishes its computed position.
        starting_x = self.game.players[slot_one]["x"]
        await asyncio.sleep(0.03)
        await player_one.send(json.dumps({
            "type": "move_input", "dx": 1.0, "dy": 0.0, "rotation": 0.0,
        }))
        position = await self.receive_type(player_two, "position")
        self.assertEqual(position["id"], slot_one)
        self.assertGreater(position["x"], starting_x)

        # A normal shot reaches both clients and consumes server-owned ammunition.
        await player_one.send(json.dumps({"type": "shoot_request", "rotation": 0.0}))
        await self.receive_type(player_one, "bullet_spawn")
        await self.receive_type(player_two, "bullet_spawn")
        self.assertEqual(self.game.players[slot_one]["ammo"], 11)

        # Client-supplied coin value/type is ignored; the server owns the reward.
        player_position = self.game.players[slot_one]
        self.game.coins[9001] = {
            "coin_id": 9001, "coin_type": "silver", "amount": 1,
            "x": player_position["x"], "y": player_position["y"], "spawner": 0, "point": 0,
        }
        player_position["alive"] = False
        await player_one.send(json.dumps({"type": "collect_coin", "coin_id": 9001}))
        dead_pickup = await self.receive_type(player_one, "coin_rejected")
        self.assertEqual(dead_pickup["reason"], "player is dead")
        self.assertIn(9001, self.game.coins)
        self.assertEqual(player_position["silver"], 0)
        player_position["alive"] = True

        await player_one.send(json.dumps({
            "type": "collect_coin", "coin_id": 9001, "coin_type": "diamond", "amount": 999999,
        }))
        currency = await self.receive_type(player_one, "currency_update")
        self.assertEqual((currency["silver"], currency["diamond"]), (1, 0))

        # Three tampering attempts: client coordinates, an over-fast shot, and forged currency state.
        await player_one.send(json.dumps({
            "type": "position", "x": 999999.0, "y": 999999.0, "rotation": 0.0,
        }))
        await self.receive_type(player_one, "request_rejected")

        await player_one.send(json.dumps({"type": "shoot_request", "rotation": 0.0}))
        await self.receive_type(player_one, "request_rejected")

        await player_one.send(json.dumps({
            "type": "state", "silver": 999999, "diamond": 999999,
        }))
        result_one = await self.receive_type(player_one, "match_end")
        result_two = await self.receive_type(player_two, "match_end")
        self.assertEqual(result_one["winner"], slot_two)
        self.assertEqual(result_two["winner"], slot_two)
        self.assertEqual(result_one["forfeit_player"], slot_one)
        self.assertEqual(self.game.players[slot_one]["silver"], 1)
        self.assertEqual(self.store.banned[session_one], "three invalid requests")

        # A reconnect with the same stable ID is refused by the server handler.
        await player_one.wait_closed()
        reconnect = await connect(f"ws://127.0.0.1:{self.port}/ws")
        self.clients.append(reconnect)
        await reconnect.send(json.dumps({
            "type": "join", "display_name": "Test One", "session_token": token_one,
        }))
        banned = await self.receive_type(reconnect, "banned")
        self.assertEqual(banned["reason"], "three invalid requests")
        await player_two.wait_closed()

        # Once both old sockets are cleaned up, the next player starts a clean round.
        for _ in range(100):
            if self.game.phase == "waiting" and not self.game.clients:
                break
            await asyncio.sleep(0.01)
        self.assertEqual(self.game.phase, "waiting")
        next_player, next_slot, _token = await self.connect_player("Next Player")
        self.assertEqual(next_slot, 1)
        self.assertEqual(self.game.phase, "playing")
        self.assertFalse(self.game.match_ended)
        self.assertEqual(self.game.players[next_slot]["silver"], 0)
        self.assertEqual(self.game.violations[next_slot], 0)

    async def test_active_disconnect_forfeits_and_closes_remaining_player(self):
        player_one, slot_one, _token_one = await self.connect_player("Disconnect One")
        player_two, slot_two, _token_two = await self.connect_player("Disconnect Two")

        await player_one.close()
        result = await self.receive_type(player_two, "match_end")
        self.assertEqual(result["winner"], slot_two)
        self.assertEqual(result["loser"], slot_one)
        self.assertEqual(result["reason"], "opponent_disconnected")
        await player_two.wait_closed()


if __name__ == "__main__":
    unittest.main()
