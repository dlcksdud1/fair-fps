from __future__ import annotations

import asyncio
import ipaddress
import json
import os
from pathlib import Path

try:  # Support both `python server/secure_server.py` and package-based tests.
    from .game_core import GameCore
    from .security_store import SecurityStore
except ImportError:
    from game_core import GameCore
    from security_store import SecurityStore
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

HOST = os.getenv("FAIR_FPS_HOST", "0.0.0.0")
PORT = int(os.getenv("FAIR_FPS_SECURE_WS_PORT", "7778"))
MAX_MESSAGE = 8192
DEFAULT_DATABASE_PATH = Path(__file__).with_name("fairfps.sqlite3")
store = SecurityStore(os.getenv("FAIR_FPS_DATABASE_PATH", str(DEFAULT_DATABASE_PATH)))
game = GameCore("secure", security_store=store)


async def record_event(player_id: str | None, event_type: str, detail: str,
                       ip_address: str | None = None) -> None:
    try:
        await store.record_event(player_id, event_type, detail, ip_address)
    except Exception as exc:
        print(f"[DB ERROR] event={event_type} player={player_id} error={exc}", flush=True)


async def handle(ws: ServerConnection) -> None:
    if ws.request.path != "/ws":
        await ws.close(code=1008, reason="use /ws")
        return

    remote = ws.remote_address
    remote_ip = None
    if remote:
        try:
            remote_ip = ipaddress.ip_address(remote[0]).compressed
        except (ValueError, TypeError):
            pass

    display_name = ""
    token = ""
    try:
        raw_join = await asyncio.wait_for(ws.recv(), timeout=10)
        if not isinstance(raw_join, str) or len(raw_join.encode("utf-8")) > MAX_MESSAGE:
            raise ValueError("invalid join message")
        request = json.loads(raw_join)
        if (not isinstance(request, dict)
                or set(request) != {"type", "display_name", "session_token"}
                or request.get("type") != "join"
                or not isinstance(request.get("display_name"), str)
                or not isinstance(request.get("session_token"), str)):
            raise ValueError("expected join with display_name and session_token")
        display_name = request["display_name"].strip()
        token = request["session_token"]
        if not 1 <= len(display_name) <= 24 or any(ord(char) < 32 for char in display_name):
            raise ValueError("display name must contain 1-24 printable characters")
    except (asyncio.TimeoutError, ConnectionClosed, json.JSONDecodeError, ValueError) as exc:
        try:
            await record_event(None, "join_rejected", str(exc), remote_ip)
            await ws.send(json.dumps({"type": "join_rejected", "reason": "valid player name and session required"}))
            await ws.close(code=1008, reason="valid join required")
        except ConnectionClosed:
            pass
        return

    try:
        session = await store.start_or_resume_session(token, display_name, remote_ip)
    except Exception as exc:
        print(f"[DB ERROR] session check failed ip={remote_ip} error={exc}", flush=True)
        await ws.close(code=1011, reason="session store unavailable")
        return
    if "error" in session:
        reason = session.get("reason", session["error"])
        event = "reconnect_blocked" if session["error"] in {"banned", "ip_banned"} else "session_rejected"
        await record_event(session.get("session_id"), event, str(reason), remote_ip)
        print(f"[RECONNECT BLOCKED] ip={remote_ip} reason={session['error']}", flush=True)
        try:
            response_type = "banned" if session["error"] in {"banned", "ip_banned"} else "join_rejected"
            await ws.send(json.dumps({"type": response_type, "reason": str(reason)}))
            await ws.close(code=1008, reason="player banned")
        except ConnectionClosed:
            pass
        return

    async def send(message: dict) -> None:
        await ws.send(json.dumps(message, separators=(",", ":")))

    async def close(code: int = 1008, reason: str = "policy violation") -> None:
        await ws.close(code=code, reason=reason)

    player_id = await game.connect(
        send, close, persistent_id=session["session_id"], display_name=display_name,
        session_token=session["token"], remote_ip=remote_ip,
    )
    if player_id is None:
        return
    try:
        async for raw in ws:
            if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_MESSAGE:
                await game._flag(player_id, "message", "invalid or oversized payload", "invalid message")
                continue
            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await game._flag(player_id, "message", "malformed JSON", "invalid JSON")
                continue
            if isinstance(message, dict):
                await game.process(player_id, message)
            else:
                await game._flag(player_id, "message", "expected JSON object", "invalid message")
    except ConnectionClosed:
        pass
    finally:
        await game.disconnect(player_id)


async def main() -> None:
    await store.open()
    print(f"SQLite security log store ready: {store.path}", flush=True)
    try:
        async with serve(handle, HOST, PORT, max_size=MAX_MESSAGE):
            print(f"FairFPS secure WebSocket server listening on ws://{HOST}:{PORT}/ws", flush=True)
            await asyncio.Future()
    finally:
        await store.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Server stopped")
