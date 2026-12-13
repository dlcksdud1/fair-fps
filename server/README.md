# FairFPS servers

For the full step-by-step gameplay, attack, ban, database, and LAN checklist, see [TEST_MANUAL.md](TEST_MANUAL.md).

Both game servers use WebSocket and share the same game rules and JSON messages. Their validation policies differ:

| Server | Transport | Address | Validation |
| --- | --- | --- | --- |
| `weak_server.py` | WebSocket | `ws://127.0.0.1:7779/ws` | Deliberately accepts altered movement, ammo, damage, reload, and pickup values |
| `secure_server.py` | WebSocket | `ws://127.0.0.1:7778/ws` | Checks movement, ammo, fire interval, reload, and pickup requests; rejects tampering and logs `[CHEAT DETECTED]` |

Both use 100 HP, 25 damage per hit, 12 rounds, 0.2-second fire interval, 1.5-second reload, 3-second respawn, a 3-minute match, and the same item spawn rules. Valid play should behave the same on both.

Clients send `move_input` messages with `dx`, `dy`, and `rotation`; the servers compute player positions using server time and the shared movement speed. The secure server rejects oversized input vectors and ignores client coordinates. The weak server trusts the vector magnitude and still accepts legacy client-supplied coordinates, so altered inputs can demonstrate speed and teleport cheats.

When the local cheat simulator proxy is listening on `127.0.0.1:7781`, Godot detects and uses it automatically at the next connection; otherwise Godot connects directly to the selected server. The proxy can replace that player’s movement input with direct `position` updates to pass through walls and add a `wall_penetration` shot field. The weak server accepts these values; the secure server rejects them and applies its violation policy. Invisible perimeter colliders in `scene/main.tscn` keep ordinary movement inside the map on both servers; weak-server direct `position` updates intentionally bypass them for the wall-pass demonstration.

The secure server allows a 100 px coin pickup distance to match Godot's pickup collision area and movement update delay. A distance rejection is logged as `[PICKUP REJECTED]` and does not count toward the three-strike disconnect rule.

Match lifecycle is `waiting → playing → finished/resetting → waiting`. A three-strike violation or an active player's disconnect sends one `match_end` result to connected clients, then closes both sockets. A new round starts only after the previous clients have disconnected; it resets scores, violations, ammo/reload/fire timers, coins, projectiles, and the match timer. Connections arriving during result delivery are rejected with `room_restarting` and can reconnect.

## Install and start

Run from the project root:

```powershell
cd C:\fair-fps\fair-fps
python -m pip install -r server\requirements.txt
python server\secure_server.py
```

Replace the last line with `python server\weak_server.py` to run the vulnerable mode. In Godot, open the project and select a name and server from the startup lobby.

The secure server creates and opens `server\fairfps.sqlite3` automatically, so Python game-server logging does not require Docker or a separate database service. The file persists across server restarts. Set `FAIR_FPS_DATABASE_PATH` to choose a different SQLite file.

Godot first shows a lobby where the player can choose a display name and server. The name can be changed on a later connection. Secure mode issues an opaque session token on the first join and Godot saves it in `user://fairfps_identity.cfg`; reconnects present that token. SQLite stores only the token's SHA-256 hash. The associated session ID is the persistent ban identity, so changing the display name does not clear a ban. Three violations ban that session; the server records the session ID, timestamp, source IP, and reason in `player_sessions` and `security_events` and rejects the token on reconnect. The database file is `server\fairfps.sqlite3` by default.

This is a session ban, not account authentication: a player who deletes local data can request another session. The database also supports administrator-managed IP restrictions through `ip_bans`; IP bans are not automatic because multiple people may share one public/LAN IP. To restrict an address manually, open the SQLite file with a SQLite client and run:

```powershell
INSERT INTO ip_bans (ip_address, reason) VALUES ('192.168.0.25', 'administrator restriction') ON CONFLICT (ip_address) DO UPDATE SET reason = excluded.reason, banned_at = CURRENT_TIMESTAMP;
```

View recent secure-server events and ban records from the project root with Python's built-in SQLite module:

```powershell
python -c "import sqlite3; c=sqlite3.connect('server/fairfps.sqlite3'); [print(r) for r in c.execute('SELECT occurred_at, player_id, ip_address, event_type, detail FROM security_events ORDER BY id DESC LIMIT 100')]"
python -c "import sqlite3; c=sqlite3.connect('server/fairfps.sqlite3'); [print(r) for r in c.execute('SELECT occurred_at, player_id, detail FROM security_events WHERE event_type=? ORDER BY id DESC LIMIT 20', ('match_end',))]"
python -c "import sqlite3; c=sqlite3.connect('server/fairfps.sqlite3'); [print(r) for r in c.execute('SELECT session_id, display_name, last_ip, banned_at, ban_reason FROM player_sessions WHERE banned_at IS NOT NULL')]"
python -c "import sqlite3; c=sqlite3.connect('server/fairfps.sqlite3'); [print(r) for r in c.execute('SELECT ip_address, banned_at, reason FROM ip_bans ORDER BY banned_at DESC')]"
```

The Python game servers bind to `0.0.0.0` by default. The Godot client uses `127.0.0.1`; for another PC on the same LAN, uncomment the `host = "192.168.0.10"` line in `script/network_manager.gd` and replace the example with the server PC's LAN IPv4 address. Keep the selected server mode's port: secure Python is TCP port `7778`; weak Python is `7779`. Allow the matching inbound TCP port in Windows Firewall on the server PC. In elevated PowerShell, for example:

```powershell
New-NetFirewallRule -DisplayName "FairFPS Secure Python WebSocket" -Direction Inbound -Protocol TCP -LocalPort 7778 -Action Allow -Profile Private
```

Use port `7779` and a different rule name when testing the weak server. Configure Python bind address and ports with `FAIR_FPS_HOST` (default `0.0.0.0`), `FAIR_FPS_SECURE_WS_PORT` (default `7778`), and `FAIR_FPS_WEAK_WS_PORT` (default `7779`). The Spring backend is separate, uses PostgreSQL, and does not serve the Godot game. It uses `127.0.0.1:7780` in secure mode and `127.0.0.1:7777` in vulnerable mode. Internet connections from outside the LAN also require router port forwarding and an appropriate public deployment setup.

Both servers move bullets at 700 px/s and apply damage when a bullet reaches a player's collision rectangle. Bullets stop at the map walls or expire at their range limit. The weak server also retains its older `move`, `shoot`, `reload`, and `state` aliases.

## 관리자 대시보드

플레이어와 보안 이벤트를 조회하고 밴을 해제하는 화면은 `admin/`에 있습니다. 실행 절차와 관리자 키 설정은 [관리자 안내](../admin/README.md)를 참고하세요. Python API는 `127.0.0.1:8000`에만 바인딩하세요. 게임 서버와 다른 DB 파일을 쓰지 않도록 `FAIR_FPS_DATABASE_PATH` 설정도 맞춰야 합니다.
