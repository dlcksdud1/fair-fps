from __future__ import annotations

import asyncio
import json
import math
import random
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Protocol

MAX_HP = 100
MAGAZINE_SIZE = 12
BULLET_DAMAGE = 25
BULLET_SPEED = 700.0
BULLET_RANGE = 1050.0
PROJECTILE_TICK = 1 / 60
MAX_MOVE_INTERVAL = 0.1
MOVE_STEP = 4.0
MAX_MOVE_STEPS = 64
MOVE_SPEED = 250.0
# Player-center limits keep the rotated player hitbox inside the arena perimeter.
MAP_MIN_X, MAP_MAX_X = 45.0, 4349.0
MAP_MIN_Y, MAP_MAX_Y = -1108.0, 1907.0
# Godot's pickup overlap is about 72 px; this leaves room for position-update delay.
COIN_PICKUP_DISTANCE = 100.0
FIRE_COOLDOWN = 0.2
RELOAD_SECONDS = 1.5
RESPAWN_SECONDS = 3.0
MATCH_SECONDS = 180
SPAWNS = {1: (116.0, 122.0), 2: (4250.0, 141.0)}
MARKERS = [(0, -19), (-27, -10), (24, -10), (-27, 17), (0, 21), (26, 16), (-28, 0), (17, 10), (0, 0), (-1, -9)]
SPAWNERS = [
    ("silver", 5.0, 0.2, (150.0, 320.0)),
    ("silver", 5.0, 0.2, (4237.0, 323.0)),
    ("diamond", 10.0, 1.0, (2200.0, 277.0)),
]
Send = Callable[[dict], Awaitable[None]]
Close = Callable[[int, str], Awaitable[None]]


class SecurityEventStore(Protocol):
    async def record_event(self, player_id: str | None, event_type: str, detail: str,
                           ip_address: str | None = None) -> None: ...
    async def ban_player(self, player_id: str, reason: str,
                         ip_address: str | None = None) -> None: ...


SCENE_DIR = Path(__file__).resolve().parents[1] / "scene"


@dataclass(frozen=True)
class HitBox:
    x: float
    y: float
    angle: float
    half_width: float
    half_height: float

    def contact(self, x: float, y: float, dx: float, dy: float, distance: float) -> float | None:
        """Return the first contact along a ray segment, in world pixels."""
        cosine, sine = math.cos(self.angle), math.sin(self.angle)
        ox, oy = x - self.x, y - self.y
        axes = (
            (ox * cosine + oy * sine, dx * cosine + dy * sine, self.half_width),
            (-ox * sine + oy * cosine, -dx * sine + dy * cosine, self.half_height),
        )
        entry, exit_distance = 0.0, distance
        for origin, direction, half_size in axes:
            if abs(direction) < 1e-9:
                if abs(origin) > half_size:
                    return None
                continue
            near = (-half_size - origin) / direction
            far = (half_size - origin) / direction
            entry = max(entry, min(near, far))
            exit_distance = min(exit_distance, max(near, far))
            if entry > exit_distance:
                return None
        return entry


def _vector(value: str) -> tuple[float, float]:
    x, y = value.removeprefix("Vector2(").removesuffix(")").split(",")
    return float(x), float(y)


def _wall_hitboxes() -> tuple[HitBox, ...]:
    # The Walls node contains instances of two rectangle-based wall scenes.
    # Read their transforms and sizes from Godot's scenes to avoid a duplicate map.
    scene = (SCENE_DIR / "main.tscn").read_text(encoding="utf-8")
    sizes = {}
    for filename in ("wall.tscn", "gu_seok_wall.tscn"):
        resource_id = re.search(r'path="res://scene/' + re.escape(filename) + r'" id="([^"]+)"', scene)[1]
        wall_scene = (SCENE_DIR / filename).read_text(encoding="utf-8")
        sizes[resource_id] = _vector(re.search(r"^size = (Vector2\([^\n]+\))$", wall_scene, re.M)[1])

    walls = []
    for section in scene.split("\n[node ")[1:]:
        header, _, body = section.partition("\n")
        properties = dict(line.split(" = ", 1) for line in body.splitlines() if " = " in line)
        if header.startswith('name="Walls" '):
            parent_x, parent_y = _vector(properties.get("position", "Vector2(0, 0)"))
        if 'parent="Walls"' not in header:
            continue
        resource_id = re.search(r'instance=ExtResource\("([^"]+)"\)', header)[1]
        width, height = sizes[resource_id]
        x, y = _vector(properties.get("position", "Vector2(0, 0)"))
        scale_x, scale_y = _vector(properties.get("scale", "Vector2(1, 1)"))
        angle = float(properties.get("rotation", "0"))
        walls.append(HitBox(parent_x + x, parent_y + y, angle,
                            width * abs(scale_x) / 2, height * abs(scale_y) / 2))
    return tuple(walls)


@dataclass(eq=False)
class Projectile:
    shooter_id: int
    x: float
    y: float
    dx: float
    dy: float
    started: float
    limit: float
    damage: int
    distance: float = 0.0


class GameCore:
    """Shared game rules; transports provide only send and close callbacks."""

    def __init__(self, mode: str, security_store: SecurityEventStore | None = None) -> None:
        self.mode = mode
        self.secure = mode == "secure"
        self.validate = mode != "weak"
        self.security_store = security_store
        self.clients: dict[int, tuple[Send, Close]] = {}
        self.player_ids: dict[int, str] = {}
        self.player_ips: dict[int, str | None] = {}
        self.players: dict[int, dict] = {}
        self.updated_at: dict[int, float] = {}
        self.last_shot: dict[int, float] = {}
        self.reload_until: dict[int, float] = {}
        self.violations: dict[int, int] = {}
        self.coins: dict[int, dict] = {}
        self.coin_id = 0
        self.spawners: list[dict] = []
        self.match_start: float | None = None
        self.phase = "waiting"
        self.round_id = 0
        self.match_ended = False
        self.match_task: asyncio.Task | None = None
        self.walls = _wall_hitboxes()
        self.projectiles: dict[Projectile, None] = {}

    @staticmethod
    def _number(value: object) -> float | None:
        if type(value) not in (int, float):
            return None
        try:
            result = float(value)
        except (OverflowError, ValueError):
            return None
        return result if math.isfinite(result) else None

    @staticmethod
    def _new_player(player_id: int) -> dict:
        x, y = SPAWNS[player_id]
        return {"x": x, "y": y, "rotation": 0.0, "hp": MAX_HP, "ammo": MAGAZINE_SIZE,
                "alive": True, "silver": 0, "diamond": 0, "name": f"Player {player_id}"}

    async def _send(self, player_id: int, message: dict) -> None:
        client = self.clients.get(player_id)
        if client:
            await client[0](message)

    async def broadcast(self, message: dict) -> None:
        for send, _ in list(self.clients.values()):
            try:
                await send(message)
            except Exception:
                pass

    async def connect(self, send: Send, close: Close, persistent_id: str | None = None,
                      display_name: str = "Player", session_token: str | None = None,
                      remote_ip: str | None = None) -> int | None:
        if self.phase in {"finished", "resetting"}:
            await send({"type": "room_restarting"})
            await close(1013, "previous match is finishing")
            return None

        player_id = next((i for i in (1, 2) if i not in self.clients), None)
        if player_id is None:
            await send({"type": "full"})
            await close(1008, "room full")
            if persistent_id is not None:
                await self._record_event(persistent_id, "room_full", "two player slots are occupied")
            return None

        if not self.clients:
            self._prepare_waiting_room()
        self.clients[player_id] = (send, close)
        self.player_ids[player_id] = persistent_id or str(player_id)
        self.players[player_id] = self._new_player(player_id)
        self.players[player_id]["name"] = display_name
        self.player_ips[player_id] = remote_ip
        now = time.monotonic()
        self.updated_at[player_id] = now
        self.last_shot[player_id] = 0.0
        self.reload_until[player_id] = 0.0
        self.violations[player_id] = 0
        if len(self.clients) == len(SPAWNS):
            self._start_match()
        welcome = {"type": "welcome", "id": player_id, "name": display_name}
        if session_token is not None:
            welcome["session_token"] = session_token
        await send(welcome)
        await send({"type": "snapshot", "players": {
            slot: self.players[slot] for slot in self.clients
        }})
        await send({"type": "match_timer", "remaining": MATCH_SECONDS,
                    "started": self.phase == "playing"})
        for coin in self.coins.values():
            await send({"type": "coin_spawn", **coin})
        identity = self.player_ids[player_id]
        await self.broadcast({"type": "snapshot", "players": {
            slot: self.players[slot] for slot in self.clients
        }})
        await self._record_event(identity, "connected", f"slot={player_id}")
        print(f"[CONNECT] mode={self.mode} player={player_id} identity={identity}", flush=True)
        return player_id

    async def _record_event(self, identity: str | None, event_type: str,
                            detail: str, ip_address: str | None = None) -> None:
        if self.security_store is None:
            return
        if ip_address is None:
            ip_address = next((address for slot, value in self.player_ids.items()
                               if value == identity
                               for address in (self.player_ips.get(slot),)), None)
        try:
            await self.security_store.record_event(identity, event_type, detail, ip_address)
        except Exception as exc:
            print(f"[DB ERROR] event={event_type} player={identity} error={exc}", flush=True)

    def _prepare_waiting_room(self) -> None:
        if self.match_task is not None and not self.match_task.done():
            self.match_task.cancel()
        self.match_task = None
        self.phase = "waiting"
        self.match_start = None
        self.match_ended = False
        self.players.clear()
        self.player_ids.clear()
        self.player_ips.clear()
        self.updated_at.clear()
        self.last_shot.clear()
        self.reload_until.clear()
        self.violations.clear()
        self.coins.clear()
        self.coin_id = 0
        self.spawners.clear()
        self.projectiles.clear()

    def _start_match(self) -> None:
        if len(self.clients) < len(SPAWNS):
            return
        if self.match_task is not None and not self.match_task.done():
            self.match_task.cancel()
        self.round_id += 1
        self.phase = "playing"
        self.projectiles.clear()
        self.match_start = time.monotonic()
        self.match_ended = False
        names = {
            player_id: self.players.get(player_id, {}).get("name", f"Player {player_id}")
            for player_id in self.clients
        }
        self.players = {player_id: self._new_player(player_id) for player_id in SPAWNS}
        for player_id, name in names.items():
            self.players[player_id]["name"] = name
        self.updated_at = {player_id: self.match_start for player_id in self.clients}
        self.last_shot = {player_id: 0.0 for player_id in self.clients}
        self.reload_until = {player_id: 0.0 for player_id in self.clients}
        self.violations = {player_id: 0 for player_id in self.clients}
        self.coins.clear()
        self.coin_id = 0
        now = self.match_start
        self.spawners = [
            {"type": kind, "interval": interval, "scale": scale, "base": base,
             "next": now + interval, "max": len(MARKERS)}
            for kind, interval, scale, base in SPAWNERS
        ]
        self.match_task = asyncio.create_task(self._run_match())

    async def _run_match(self) -> None:
        last_remaining = MATCH_SECONDS + 1
        while self.clients and self.phase == "playing" and self.match_start is not None:
            await asyncio.sleep(PROJECTILE_TICK)
            if not self.clients:
                break
            now = time.monotonic()
            remaining = max(0, MATCH_SECONDS - int(now - self.match_start))
            if remaining != last_remaining:
                await self.broadcast({"type": "match_timer", "remaining": remaining,
                                      "started": True})
                last_remaining = remaining
            if remaining == 0:
                p1 = self.players.get(1) or self._new_player(1)
                p2 = self.players.get(2) or self._new_player(2)
                if p1["diamond"] != p2["diamond"]:
                    winner = 1 if p1["diamond"] > p2["diamond"] else 2
                elif p1["silver"] != p2["silver"]:
                    winner = 1 if p1["silver"] > p2["silver"] else 2
                else:
                    winner = 0
                await self._finish_match(winner, "time_limit")
                break
            if self.projectiles:
                await self._advance_projectiles(now)
            for spawner_id, spawner in enumerate(self.spawners):
                if now >= spawner["next"]:
                    self._spawn_coin(spawner_id, spawner)
                    spawner["next"] += spawner["interval"]

    @staticmethod
    def _player_hitbox(x: float, y: float, rotation: float) -> HitBox:
        cosine, sine = math.cos(rotation), math.sin(rotation)
        return HitBox(x + 0.745 * cosine + sine,
                      y + 0.745 * sine - cosine, rotation, 13.5, 22.0)

    @staticmethod
    def _boxes_overlap(first: HitBox, second: HitBox) -> bool:
        dx, dy = second.x - first.x, second.y - first.y
        for angle in (first.angle, second.angle):
            for axis_angle in (angle, angle + math.pi / 2):
                axis_x, axis_y = math.cos(axis_angle), math.sin(axis_angle)
                distance = abs(dx * axis_x + dy * axis_y)
                first_radius = (first.half_width * abs(math.cos(first.angle - axis_angle))
                                + first.half_height * abs(math.sin(first.angle - axis_angle)))
                second_radius = (second.half_width * abs(math.cos(second.angle - axis_angle))
                                 + second.half_height * abs(math.sin(second.angle - axis_angle)))
                if distance > first_radius + second_radius:
                    return False
        return True

    def _move_player(self, x: float, y: float, dx: float, dy: float,
                     rotation: float) -> tuple[float, float]:
        steps = max(1, min(MAX_MOVE_STEPS, math.ceil(max(abs(dx), abs(dy)) / MOVE_STEP)))
        step_x, step_y = dx / steps, dy / steps
        for _ in range(steps):
            next_x = x + step_x
            if not any(self._boxes_overlap(self._player_hitbox(next_x, y, rotation), wall)
                       for wall in self.walls):
                x = next_x
            next_y = y + step_y
            if not any(self._boxes_overlap(self._player_hitbox(x, next_y, rotation), wall)
                       for wall in self.walls):
                y = next_y
        return (min(max(x, MAP_MIN_X), MAP_MAX_X),
                min(max(y, MAP_MIN_Y), MAP_MAX_Y))

    def _spawn_coin(self, spawner_id: int, spawner: dict) -> None:
        occupied = {coin["point"] for coin in self.coins.values() if coin["spawner"] == spawner_id}
        available = [i for i in range(len(MARKERS)) if i not in occupied]
        if not available or len(occupied) >= spawner["max"]:
            return
        point_id = random.choice(available)
        dx, dy = MARKERS[point_id]
        x, y = spawner["base"]
        self.coin_id += 1
        coin = {"coin_id": self.coin_id, "coin_type": spawner["type"], "amount": 1,
                "x": x + dx * spawner["scale"], "y": y + dy * spawner["scale"],
                "spawner": spawner_id, "point": point_id}
        self.coins[self.coin_id] = coin
        event = {key: value for key, value in coin.items() if key not in ("spawner", "point")}
        asyncio.create_task(self.broadcast({"type": "coin_spawn", **event}))

    async def _finish_match(self, winner: int, reason: str,
                            forfeit_player: int | None = None) -> None:
        if self.phase != "playing":
            return
        finishing_round = self.round_id
        self.phase = "finished"
        self.match_ended = True
        self.projectiles.clear()
        p1 = self.players.get(1) or self._new_player(1)
        p2 = self.players.get(2) or self._new_player(2)
        loser = forfeit_player or (3 - winner if winner in (1, 2) else 0)
        player1_identity = self.player_ids.get(1)
        player2_identity = self.player_ids.get(2)
        winner_identity = self.player_ids.get(winner) if winner in (1, 2) else None
        loser_identity = self.player_ids.get(loser) if loser in (1, 2) else None
        result_detail = json.dumps({
            "round_id": self.round_id,
            "winner_slot": winner,
            "loser_slot": loser,
            "player1_id": player1_identity,
            "player2_id": player2_identity,
            "winner_player_id": winner_identity,
            "loser_player_id": loser_identity,
            "reason": reason,
            "scores": {
                "player1": {"diamond": p1["diamond"], "silver": p1["silver"]},
                "player2": {"diamond": p2["diamond"], "silver": p2["silver"]},
            },
        }, separators=(",", ":"))
        await self._record_event(loser_identity or winner_identity, "match_end", result_detail)
        await self.broadcast({
            "type": "match_end",
            "round_id": self.round_id,
            "winner": winner,
            "loser": loser,
            "p1_diamond": p1["diamond"],
            "p1_silver": p1["silver"],
            "p2_diamond": p2["diamond"],
            "p2_silver": p2["silver"],
            "forfeit_player": forfeit_player or 0,
            "reason": reason,
        })
        await asyncio.sleep(0.25)
        if self.phase != "finished" or self.round_id != finishing_round:
            return
        self.phase = "resetting"
        for player_id, (_, close) in tuple(self.clients.items()):
            code = 1008 if player_id == forfeit_player else 1000
            close_reason = "match forfeited" if player_id == forfeit_player else "match finished"
            try:
                await close(code, close_reason)
            except Exception:
                pass

    async def disconnect(self, player_id: int) -> None:
        client = self.clients.pop(player_id, None)
        if client is not None:
            was_playing = self.phase == "playing"
            identity = self.player_ids.get(player_id, str(player_id))
            remote_ip = self.player_ips.get(player_id)
            for shot in tuple(self.projectiles):
                if shot.shooter_id == player_id:
                    del self.projectiles[shot]
            await self._record_event(identity, "disconnected", f"slot={player_id}")
            await self.broadcast({"type": "leave", "id": player_id})
            print(f"[DISCONNECT] mode={self.mode} player={player_id} identity={identity}", flush=True)
            if was_playing and self.clients:
                remaining_player = next(iter(self.clients))
                await self._finish_match(remaining_player, "opponent_disconnected", player_id)
            elif was_playing:
                self.phase = "waiting"
                self.match_ended = True
                self.projectiles.clear()
            self.player_ids.pop(player_id, None)
            self.player_ips.pop(player_id, None)
            if not self.clients and self.phase in {"finished", "resetting"}:
                self.phase = "waiting"

    async def _flag(self, player_id: int, action: str, detail: str, reason: str) -> None:
        self.violations[player_id] = self.violations.get(player_id, 0) + 1
        count = self.violations[player_id]
        identity = self.player_ids.get(player_id, str(player_id))
        event_detail = f"action={action} detail={detail} count={count}"
        await self._record_event(identity, "cheat_detected", event_detail)
        print(f"[CHEAT DETECTED] mode=secure player={player_id} identity={identity} {event_detail}", flush=True)
        await self._send(player_id, {"type": "request_rejected", "reason": reason})
        if count >= 3 and self.phase == "playing":
            client = self.clients.get(player_id)
            if client:
                if self.security_store is not None:
                    try:
                        await self.security_store.ban_player(
                            identity, "three invalid requests", self.player_ips.get(player_id)
                        )
                    except Exception as exc:
                        print(f"[DB ERROR] ban player={identity} error={exc}", flush=True)
                opponent_id = 2 if player_id == 1 else 1
                winner = opponent_id if opponent_id in self.clients else 0
                await self._finish_match(winner, "cheat_detected", player_id)

    async def process(self, player_id: int, message: dict) -> None:
        player = self.players.get(player_id)
        if player is None:
            return
        if not isinstance(message.get("type"), str):
            if self.secure:
                await self._flag(player_id, "message", "missing or invalid type", "invalid message")
            return
        kind = message["type"]
        if self.phase != "playing":
            return

        if kind == "move_input":
            extra = set(message) - {"type", "dx", "dy", "rotation"}
            dx, dy, rotation = (self._number(message.get(key)) for key in ("dx", "dy", "rotation"))
            if self.secure:
                reason = None
                if extra:
                    reason = f"unexpected movement fields={sorted(extra)}"
                elif dx is None or dy is None or rotation is None:
                    reason = "movement input must be finite numbers"
                elif not player["alive"]:
                    return
                elif math.hypot(dx, dy) > 1.01:
                    reason = "movement input magnitude exceeds 1"
                if reason:
                    await self._flag(player_id, kind, reason, "invalid movement input")
                    return
            if dx is None or dy is None:
                if self.secure:
                    return
                dx, dy = 0.0, 0.0
            if rotation is None:
                rotation = player["rotation"]
            magnitude = math.hypot(dx, dy)
            if self.validate and magnitude > 1.0:
                dx, dy = dx / magnitude, dy / magnitude

            now = time.monotonic()
            elapsed = min(max(0.0, now - self.updated_at[player_id]), MAX_MOVE_INTERVAL)
            rotation = math.atan2(math.sin(rotation), math.cos(rotation))
            move_x = dx * MOVE_SPEED * elapsed
            move_y = dy * MOVE_SPEED * elapsed
            if not math.isfinite(move_x) or not math.isfinite(move_y):
                return
            player["x"], player["y"] = self._move_player(
                player["x"], player["y"], move_x, move_y, rotation
            )
            player["rotation"] = rotation
            self.updated_at[player_id] = now
            await self.broadcast({"type": "position", "id": player_id,
                                  "x": player["x"], "y": player["y"], "rotation": rotation})

        elif kind == "position":
            if self.secure:
                await self._flag(player_id, kind, "client-supplied coordinates are not accepted", "send movement input")
                return
            x, y, rotation = (self._number(message.get(key)) for key in ("x", "y", "rotation"))
            if x is None or y is None or rotation is None:
                return
            # Only the weak server honors the simulator's explicit noclip position flag.
            if message.get("noclip") is not True:
                x = min(max(x, MAP_MIN_X), MAP_MAX_X)
                y = min(max(y, MAP_MIN_Y), MAP_MAX_Y)
            player.update(x=x, y=y, rotation=math.atan2(math.sin(rotation), math.cos(rotation)))
            if "hp" in message:
                player["hp"] = max(0, min(MAX_HP, int(self._number(message["hp"]) or 0)))
                await self.broadcast({"type": "hp_update", "id": player_id, "hp": player["hp"]})
            if "ammo" in message:
                player["ammo"] = int(self._number(message["ammo"]) or 0)
                await self._send(player_id, {"type": "ammo_update", "ammo": player["ammo"], "reloading": False})
            self.updated_at[player_id] = time.monotonic()
            await self.broadcast({"type": "position", "id": player_id,
                                  "x": x, "y": y, "rotation": player["rotation"]})

        elif kind == "shoot_request":
            extra = set(message) - {"type", "rotation"}
            rotation = self._number(message.get("rotation"))
            now = time.monotonic()
            if self.validate:
                reason = None
                if extra:
                    reason = "untrusted shot fields"
                elif rotation is None or not player["alive"] or player["ammo"] <= 0 or now < self.reload_until.get(player_id, 0.0):
                    reason = "shot not allowed"
                elif now - self.last_shot.get(player_id, 0.0) < FIRE_COOLDOWN - 0.02:
                    reason = "shot too fast"
                if reason:
                    if self.secure:
                        await self._flag(player_id, kind, reason, reason)
                    else:
                        await self._send(player_id, {"type": "shoot_rejected", "reason": reason})
                    return
            elif rotation is None:
                rotation = player["rotation"]
            if not self.validate:
                if self._number(message.get("x")) is not None:
                    player["x"] = self._number(message["x"])
                if self._number(message.get("y")) is not None:
                    player["y"] = self._number(message["y"])
                if self._number(message.get("ammo")) is not None:
                    player["ammo"] = int(self._number(message["ammo"]))
            rotation = math.atan2(math.sin(rotation), math.cos(rotation))
            self.last_shot[player_id] = now
            player["ammo"] = max(0, player["ammo"] - 1)
            session = self.clients.get(player_id)
            dx, dy = math.cos(rotation), math.sin(rotation)
            muzzle_x = player["x"] + 32.28 * dx - 9.0 * dy
            muzzle_y = player["y"] + 32.28 * dy + 9.0 * dx
            damage = BULLET_DAMAGE
            if not self.validate:
                requested_damage = self._number(message.get("damage"))
                if requested_damage is not None:
                    damage = int(requested_damage)
            limit = BULLET_RANGE
            penetrates_walls = not self.validate and message.get("wall_penetration") is True
            if not penetrates_walls:
                for wall in self.walls:
                    contact = wall.contact(muzzle_x, muzzle_y, dx, dy, limit)
                    if contact is not None:
                        limit = contact

            await self._send(player_id, {"type": "ammo_update", "ammo": player["ammo"], "reloading": False})
            await self.broadcast({"type": "bullet_spawn", "shooter_id": player_id,
                                  "x": muzzle_x, "y": muzzle_y, "rotation": rotation})
            if session is not None and self.clients.get(player_id) is session and not self.match_ended:
                shot = Projectile(player_id, muzzle_x, muzzle_y, dx, dy,
                                  time.monotonic(), limit, damage)
                self.projectiles[shot] = None
            print(f"[SHOT] mode={self.mode} player={player_id} ammo={player['ammo']}", flush=True)
            if self.secure:
                await self._record_event(self.player_ids.get(player_id, str(player_id)),
                                         "shot", f"ammo={player['ammo']}")

        elif kind == "reload_request":
            extra = set(message) - {"type"}
            now = time.monotonic()
            if self.validate:
                reason = None
                if extra:
                    reason = "untrusted reload fields"
                elif not player["alive"] or player["ammo"] >= MAGAZINE_SIZE or now < self.reload_until.get(player_id, 0.0):
                    reason = "reload not allowed"
                if reason:
                    if self.secure:
                        await self._flag(player_id, kind, reason, reason)
                    else:
                        await self._send(player_id, {"type": "request_rejected", "reason": reason})
                    return
                duration = RELOAD_SECONDS
            else:
                duration = self._number(message.get("reload_time")) if "reload_time" in message else RELOAD_SECONDS
                duration = max(0.0, duration or 0.0)
            deadline = now + duration
            self.reload_until[player_id] = deadline
            await self._send(player_id, {"type": "ammo_update", "ammo": player["ammo"], "reloading": True})
            asyncio.create_task(self._finish_reload(player_id, deadline))

        elif kind == "collect_coin":
            coin_id_value = message.get("coin_id")
            if self.secure and type(coin_id_value) is not int:
                await self._flag(player_id, kind, f"invalid coin_id={coin_id_value}", "invalid coin id")
                return
            try:
                coin_id = int(coin_id_value)
            except (TypeError, ValueError, OverflowError):
                coin_id = -1
            coin = self.coins.get(coin_id)
            if coin is None:
                if self.secure:
                    await self._flag(player_id, kind, f"unknown coin_id={coin_id_value}", "unknown coin")
                else:
                    await self._send(player_id, {"type": "coin_rejected", "coin_id": coin_id, "reason": "unknown coin"})
                return
            if self.secure and not player["alive"]:
                detail = f"reason=player is dead coin_id={coin_id}"
                await self._record_event(self.player_ids.get(player_id, str(player_id)),
                                         "pickup_rejected", detail)
                await self._send(player_id, {
                    "type": "coin_rejected", "coin_id": coin_id, "reason": "player is dead",
                })
                return
            distance = math.hypot(player["x"] - coin["x"], player["y"] - coin["y"])
            if self.validate and distance > COIN_PICKUP_DISTANCE:
                if self.secure:
                    identity = self.player_ids.get(player_id, str(player_id))
                    detail = f"reason=out of reach distance={distance:.1f}px"
                    await self._record_event(identity, "pickup_rejected", detail)
                    print(f"[PICKUP REJECTED] mode=secure player={player_id} identity={identity} {detail}", flush=True)
                await self._send(player_id, {"type": "coin_rejected", "coin_id": coin_id, "reason": "out of reach"})
                return
            kind_value = coin["coin_type"]
            amount = coin["amount"]
            if not self.validate:
                kind_value = message.get("coin_type", kind_value)
                amount = self._number(message.get("amount")) or amount
            player[kind_value if kind_value in ("silver", "diamond") else "silver"] += int(amount)
            self.coins.pop(coin_id, None)
            await self.broadcast({"type": "coin_remove", "coin_id": coin_id})
            await self._send(player_id, {"type": "currency_update", "silver": player["silver"], "diamond": player["diamond"]})

        elif kind == "state":
            if self.validate:
                if self.secure:
                    await self._flag(player_id, kind, "client attempted to set game state", "client state is not accepted")
                else:
                    await self._send(player_id, {"type": "request_rejected", "reason": "client state is not accepted"})
                return
            for key in ("x", "y", "rotation", "hp", "ammo", "alive", "silver", "diamond"):
                if key in message:
                    value = self._number(message[key])
                    if key == "alive" and isinstance(message[key], bool):
                        player[key] = message[key]
                    elif value is not None:
                        player[key] = value if key in ("x", "y", "rotation") else int(value)
            await self.broadcast({"type": "position", "id": player_id, "x": player["x"], "y": player["y"], "rotation": player["rotation"]})
            await self.broadcast({"type": "hp_update", "id": player_id, "hp": player["hp"]})
            await self._send(player_id, {"type": "ammo_update", "ammo": player["ammo"], "reloading": False})
            await self._send(player_id, {"type": "currency_update", "silver": player["silver"], "diamond": player["diamond"]})

        else:
            if self.secure:
                await self._flag(player_id, kind, "unsupported message type", "unknown request")

    async def _advance_projectiles(self, now: float) -> None:
        for shot in tuple(self.projectiles):
            if shot not in self.projectiles or now < shot.started:
                continue
            distance = min(shot.limit, (now - shot.started) * BULLET_SPEED)
            x = shot.x + shot.dx * shot.distance
            y = shot.y + shot.dy * shot.distance
            contacts = []
            for target_id, target in self.players.items():
                if target_id == shot.shooter_id or target_id not in self.clients or not target["alive"]:
                    continue
                # Match the rotated 27 x 44 collision rectangle in Player.tscn.
                hitbox = self._player_hitbox(target["x"], target["y"], target["rotation"])
                contact = hitbox.contact(x, y, shot.dx, shot.dy, distance - shot.distance)
                if contact is not None and shot.distance + contact < shot.limit:
                    contacts.append((contact, target_id))
            if contacts:
                del self.projectiles[shot]
                await self._hit(min(contacts)[1], shot.damage)
            elif distance >= shot.limit:
                del self.projectiles[shot]
            else:
                shot.distance = distance

    async def _hit(self, player_id: int, damage: int) -> None:
        player = self.players[player_id]
        if not player["alive"]:
            return
        player["hp"] = max(0, min(MAX_HP, player["hp"] - damage))
        if player["hp"] == 0:
            player["alive"] = False
            asyncio.create_task(self._respawn(player_id, self.round_id))
        await self.broadcast({"type": "hp_update", "id": player_id, "hp": player["hp"]})
        print(f"[HIT] mode={self.mode} player={player_id} hp={player['hp']}", flush=True)
        if self.secure:
            await self._record_event(self.player_ids.get(player_id, str(player_id)),
                                     "hit_received", f"damage={damage} hp={player['hp']}")

    async def _respawn(self, player_id: int, round_id: int) -> None:
        await asyncio.sleep(RESPAWN_SECONDS)
        if round_id != self.round_id or self.phase != "playing":
            return
        player = self.players.get(player_id)
        if player is None or player["alive"]:
            return
        x, y = SPAWNS[player_id]
        player.update(x=x, y=y, rotation=0.0, hp=MAX_HP, alive=True, ammo=MAGAZINE_SIZE)
        self.updated_at[player_id] = time.monotonic()
        self.reload_until[player_id] = 0.0
        await self.broadcast({"type": "player_respawn", "id": player_id, "x": x, "y": y, "hp": MAX_HP})
        await self._send(player_id, {"type": "ammo_update", "ammo": MAGAZINE_SIZE, "reloading": False})

    async def _finish_reload(self, player_id: int, deadline: float) -> None:
        await asyncio.sleep(max(0.0, deadline - time.monotonic()))
        if self.reload_until.get(player_id) != deadline:
            return
        self.reload_until[player_id] = 0.0
        player = self.players[player_id]
        player["ammo"] = MAGAZINE_SIZE
        await self._send(player_id, {"type": "ammo_update", "ammo": MAGAZINE_SIZE, "reloading": False})
        print(f"[RELOAD] mode={self.mode} player={player_id} complete", flush=True)
        if self.secure:
            await self._record_event(self.player_ids.get(player_id, str(player_id)),
                                     "reload", f"ammo={self.players[player_id]['ammo']}")
