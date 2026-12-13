# FairFPS

Godot 4 multiplayer shooter security project. The project compares weak and secure server-side validation and provides a game client for local experiments.

## Game

Open this directory in Godot. The main scene is `scene/main.tscn`. A simple lobby lets players choose a display name and one of the Python WebSocket game servers: secure on port 7778 or weak on port 7779. The Python secure server issues persistent session tokens and stores security events, bans, and match results in a local SQLite file without requiring Docker. The separate Spring backend uses PostgreSQL on port 7780.

## Servers

- `server/secure_server.py`: secure WebSocket game server on port 7778
- `server/weak_server.py`: intentionally vulnerable WebSocket server for controlled testing
- `backend/`: Spring Boot backend with secure and vulnerable profiles

See [server/README.md](server/README.md) for setup and run commands.

The [cheat simulator](tools/README.md) proxies an existing Godot player through `127.0.0.1:7781` and modifies that player’s outgoing values for weak-versus-secure server experiments.

## 관리자 대시보드

보안 서버의 플레이어·밴 내역과 탐지 로그를 브라우저에서 확인하려면 [관리자 대시보드 안내](admin/README.md)를 참고하세요. API는 기본적으로 로컬 PC에서만 열립니다.
