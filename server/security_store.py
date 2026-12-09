from __future__ import annotations

import asyncio
import hashlib
import re
import secrets
import sqlite3
import uuid
from pathlib import Path


class SecurityStore:
    """SQLite storage for secure-server sessions, bans, and audit events."""

    def __init__(self, database_path: str) -> None:
        self.path = Path(database_path)
        self.connection: sqlite3.Connection | None = None
        self.lock = asyncio.Lock()

    async def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS security_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                occurred_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                mode TEXT NOT NULL,
                player_id TEXT,
                event_type TEXT NOT NULL,
                detail TEXT NOT NULL,
                ip_address TEXT
            );
            CREATE TABLE IF NOT EXISTS player_sessions (
                session_id TEXT PRIMARY KEY,
                token_hash TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_ip TEXT,
                banned_at TEXT,
                ban_reason TEXT
            );
            CREATE TABLE IF NOT EXISTS ip_bans (
                ip_address TEXT PRIMARY KEY,
                banned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                reason TEXT NOT NULL,
                created_by_session_id TEXT
            );
            CREATE TABLE IF NOT EXISTS game_players (
                player_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                banned_at TEXT,
                ban_reason TEXT
            );
        """)
        self.connection.commit()

    async def start_or_resume_session(
        self, token: str, display_name: str, ip_address: str | None
    ) -> dict:
        display_name = display_name.strip()
        if not 1 <= len(display_name) <= 24 or any(ord(char) < 32 for char in display_name):
            return {"error": "invalid_name"}
        if token and re.fullmatch(r"[A-Za-z0-9_-]{40,50}", token) is None:
            return {"error": "invalid_token"}

        async with self.lock:
            connection = self._connection()
            if ip_address:
                row = connection.execute(
                    "SELECT reason FROM ip_bans WHERE ip_address = ?", (ip_address,)
                ).fetchone()
                if row:
                    return {"error": "ip_banned", "reason": row["reason"]}

            if token:
                token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
                row = connection.execute(
                    "SELECT session_id, banned_at, ban_reason FROM player_sessions WHERE token_hash = ?",
                    (token_hash,),
                ).fetchone()
                if row is None:
                    return {"error": "invalid_token"}
                if row["banned_at"] is not None:
                    return {"error": "banned", "session_id": row["session_id"],
                            "reason": row["ban_reason"] or "security violations"}
                session_id = row["session_id"]
                connection.execute(
                    "UPDATE player_sessions SET display_name = ?, last_seen = CURRENT_TIMESTAMP, last_ip = ? "
                    "WHERE session_id = ?", (display_name, ip_address, session_id),
                )
                connection.execute(
                    "INSERT INTO game_players (player_id) VALUES (?) "
                    "ON CONFLICT (player_id) DO UPDATE SET last_seen = CURRENT_TIMESTAMP",
                    (session_id,),
                )
                connection.commit()
                return {"session_id": session_id, "token": token}

            token = secrets.token_urlsafe(32)
            session_id = uuid.uuid4().hex
            connection.execute(
                "INSERT INTO player_sessions (session_id, token_hash, display_name, last_ip) "
                "VALUES (?, ?, ?, ?)",
                (session_id, hashlib.sha256(token.encode("utf-8")).hexdigest(),
                 display_name, ip_address),
            )
            connection.execute("INSERT INTO game_players (player_id) VALUES (?)", (session_id,))
            connection.commit()
            return {"session_id": session_id, "token": token}

    async def record_event(
        self, player_id: str | None, event_type: str, detail: str,
        ip_address: str | None = None,
    ) -> None:
        async with self.lock:
            connection = self._connection()
            connection.execute(
                "INSERT INTO security_events (mode, player_id, event_type, detail, ip_address) "
                "VALUES ('secure', ?, ?, ?, ?)",
                (player_id[:64] if player_id is not None else None,
                 event_type[:64], detail[:512], ip_address),
            )
            connection.commit()

    async def ban_player(self, player_id: str, reason: str, ip_address: str | None = None) -> None:
        async with self.lock:
            connection = self._connection()
            with connection:
                connection.execute(
                    "UPDATE player_sessions SET banned_at = COALESCE(banned_at, CURRENT_TIMESTAMP), "
                    "ban_reason = ? WHERE session_id = ?", (reason[:512], player_id),
                )
                connection.execute(
                    "INSERT INTO game_players (player_id, banned_at, ban_reason) VALUES (?, CURRENT_TIMESTAMP, ?) "
                    "ON CONFLICT (player_id) DO UPDATE SET "
                    "banned_at = COALESCE(game_players.banned_at, CURRENT_TIMESTAMP), "
                    "ban_reason = excluded.ban_reason", (player_id, reason[:512]),
                )
                connection.execute(
                    "INSERT INTO security_events (mode, player_id, event_type, detail, ip_address) "
                    "VALUES ('secure', ?, 'player_banned', ?, ?)",
                    (player_id, reason[:512], ip_address),
                )

    async def ban_ip(self, ip_address: str, reason: str, created_by: str | None = None) -> None:
        async with self.lock:
            connection = self._connection()
            connection.execute(
                "INSERT INTO ip_bans (ip_address, reason, created_by_session_id) VALUES (?, ?, ?) "
                "ON CONFLICT (ip_address) DO UPDATE SET reason = excluded.reason, "
                "banned_at = CURRENT_TIMESTAMP", (ip_address, reason[:512], created_by),
            )
            connection.commit()

    async def close(self) -> None:
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def _connection(self) -> sqlite3.Connection:
        if self.connection is None:
            raise RuntimeError("SecurityStore is not open")
        return self.connection
