# FairFPS 기능 테스트 매뉴얼

이 문서는 Godot 게임과 Python 취약·보안 WebSocket 서버의 주요 기능을 순서대로 확인하는 절차입니다. 로컬 PC에서 먼저 시험하고, LAN 시험은 마지막에 진행합니다. 취약 서버는 의도적으로 검증을 생략하므로 신뢰할 수 있는 실험 환경에서만 실행하세요.

## 1. 준비

- Godot 4 프로젝트 경로: `C:\fair-fps\fair-fps`
- Python 서버 의존성 설치:

```powershell
cd C:\fair-fps\fair-fps
python -m pip install -r server\requirements.txt
```

- Python 보안 서버는 SQLite 파일을 자동 생성하므로 Docker를 켤 필요가 없습니다. 로그는 `server\fairfps.sqlite3`에 남습니다.

서버 포트는 Python 보안 `7778`, Python 취약 `7779`, Spring 취약 `7777`, Spring 보안 `7780`입니다. Godot 게임은 Python 서버에 연결합니다.

## 2. 서버 시작

각 서버를 서로 다른 터미널에서 실행합니다. Python 보안 서버는 SQLite 파일을 자동으로 준비하며, 별도 DB 서비스를 켤 필요가 없습니다.

```powershell
cd C:\fair-fps\fair-fps
python server\weak_server.py
```

```powershell
cd C:\fair-fps\fair-fps
python server\secure_server.py
```

보안 서버 콘솔에 `SQLite security log store ready`가 표시되고 `ws://0.0.0.0:7778/ws` 수신 안내가 나오면 준비된 상태입니다. DB 파일과 테이블은 서버 시작 시 자동으로 준비됩니다.

## 3. Godot 정상 플레이 확인

1. Godot에서 `C:\fair-fps\fair-fps` 프로젝트를 엽니다.
2. 시작 화면에서 게임 이름과 서버 모드를 고른 뒤 `서버 접속`을 누릅니다.
   - 취약 서버: 포트 7779
   - 보안 서버: 포트 7778
3. 게임을 두 클라이언트에서 실행합니다. 각 서버의 방은 최대 2명입니다.
4. WASD 이동, 마우스 조준, 마우스 왼쪽 버튼 발사, `R` 재장전을 확인합니다. 코인에 접근해 획득하고 HUD의 체력·탄약·은화·다이아가 서버 상태에 따라 갱신되는지 확인합니다.
5. 상대를 맞히면 서버 판정으로 체력이 감소하는지, 사망 후 약 3초 뒤 서버 위치에서 부활하는지 확인합니다.
6. 두 플레이어가 코인을 획득하고 3분 경기 종료 후 양쪽에 승패와 점수가 표시되는지 확인합니다.

정상 요청에서 두 서버의 플레이 감각과 규칙은 같아야 합니다. 보안 서버는 첫 접속 때 세션 토큰을 발급해 `user://fairfps_identity.cfg`에 저장합니다. 같은 PC에서 Godot를 두 번 실행하면 두 인스턴스가 같은 세션을 공유하므로, 두 번째 플레이어는 다른 PC 또는 Windows 사용자 프로필에서 실행하세요.

## 4. 취약·보안 입력 비교

Godot 화면에는 임의 변조 버튼이 없으므로, 실제 WebSocket 요청을 보내는 아래 점검 스크립트로 확인합니다. 보안 모드는 접속 시 세션 토큰을 발급하고, 시험 종료 뒤 공격자 세션 ID를 DB에 차단 기록으로 남깁니다.

다음 블록을 PowerShell에 붙여넣으면 임시 점검 스크립트가 생성됩니다.

```powershell
@'
import asyncio
import json
import secrets
import sys

from websockets.asyncio.client import connect

HOST = "127.0.0.1"

async def receive_type(ws, wanted, timeout=5):
    async def receive():
        while True:
            message = json.loads(await ws.recv())
            if message.get("type") == wanted:
                return message
    return await asyncio.wait_for(receive(), timeout)

async def test_weak():
    async with connect(f"ws://{HOST}:7779/ws") as ws:
        await ws.send(json.dumps({"type": "join", "display_name": "WeakTest", "session_token": ""}))
        await receive_type(ws, "welcome")
        await ws.send(json.dumps({
            "type": "state", "x": 999999, "y": 999999,
            "hp": 9999, "ammo": 9999, "silver": 9999, "diamond": 9999,
        }))
        results = []
        while True:
            message = json.loads(await asyncio.wait_for(ws.recv(), 5))
            results.append(message)
            if message.get("type") == "currency_update":
                break
        print("취약 서버의 응답:")
        for message in results:
            print(message)

async def test_secure():
    token1 = ""
    token2 = ""
    async with connect(f"ws://{HOST}:7778/ws") as p1, connect(f"ws://{HOST}:7778/ws") as p2:
        await p1.send(json.dumps({"type": "join", "display_name": "Probe1", "session_token": token1}))
        await p2.send(json.dumps({"type": "join", "display_name": "Probe2", "session_token": token2}))
        token1 = (await receive_type(p1, "welcome"))["session_token"]
        token2 = (await receive_type(p2, "welcome"))["session_token"]

        # 정상 이동 요청은 서버 위치 갱신을 발생시킵니다.
        await asyncio.sleep(0.03)
        await p1.send(json.dumps({
            "type": "move_input", "dx": 1, "dy": 0, "rotation": 0,
        }))
        print("정상 이동 응답:", await receive_type(p2, "position"))

        # 1회: 클라이언트가 좌표를 직접 지정하려고 합니다.
        await p1.send(json.dumps({
            "type": "position", "x": 999999, "y": 999999, "rotation": 0,
        }))
        print("좌표 변조 거절:", await receive_type(p1, "request_rejected"))

        # 첫 발사는 정상, 바로 뒤 발사는 발사 간격 위반입니다.
        await p1.send(json.dumps({"type": "shoot_request", "rotation": 0}))
        await p1.send(json.dumps({"type": "shoot_request", "rotation": 0}))

        # 경기 상태와 재화를 직접 바꾸려는 요청이 세 번째 위반입니다.
        await p1.send(json.dumps({"type": "state", "silver": 999999, "diamond": 999999}))
        result1 = await receive_type(p1, "match_end")
        result2 = await receive_type(p2, "match_end")
        print("공격자 결과:", result1)
        print("상대 결과:", result2)

    # 저장된 세션 토큰은 DB 차단 기록에 따라 재접속이 거절되어야 합니다.
    async with connect(f"ws://{HOST}:7778/ws") as retry:
        await retry.send(json.dumps({"type": "join", "display_name": "Probe1", "session_token": token1}))
        print("차단된 재접속:", await receive_type(retry, "banned"))

mode = sys.argv[1] if len(sys.argv) > 1 else "secure"
asyncio.run(test_weak() if mode == "weak" else test_secure())
'@ | Set-Content "$env:TEMP\fairfps_ws_probe.py" -Encoding utf8
```

서버가 켜져 있는 상태에서 새 PowerShell에서 다음 명령을 실행합니다.

```powershell
cd C:\fair-fps\fair-fps
python "$env:TEMP\fairfps_ws_probe.py" weak
python "$env:TEMP\fairfps_ws_probe.py" secure
```

기대 결과:

- 취약 서버는 `state`에 담긴 비정상 좌표·체력·탄약·재화를 반영한 응답을 보냅니다.
- 보안 서버는 좌표 직접 지정 요청을 거절하고, 빠른 연사와 상태 변조를 포함해 세 번의 위반 뒤 양쪽에 `match_end`를 보냅니다.
- 보안 서버는 공격자 ID를 차단하고, 같은 ID의 재접속에는 `banned` 응답을 보냅니다.

## 5. 보안 로그와 차단 내역 확인

보안 서버를 실행한 뒤 정상 플레이와 위 점검 스크립트를 진행합니다. 프로젝트 루트에서 다음 명령으로 SQLite에 저장된 이벤트·차단·경기 결과를 확인할 수 있습니다.

```powershell
python -c "import sqlite3; c=sqlite3.connect('server/fairfps.sqlite3'); [print(r) for r in c.execute('SELECT occurred_at, player_id, ip_address, event_type, detail FROM security_events ORDER BY id DESC LIMIT 50')]"
python -c "import sqlite3; c=sqlite3.connect('server/fairfps.sqlite3'); [print(r) for r in c.execute('SELECT occurred_at, player_id, detail FROM security_events WHERE event_type=? ORDER BY id DESC LIMIT 20', ('match_end',))]"
python -c "import sqlite3; c=sqlite3.connect('server/fairfps.sqlite3'); [print(r) for r in c.execute('SELECT session_id, display_name, last_ip, banned_at, ban_reason FROM player_sessions WHERE banned_at IS NOT NULL')]"
python -c "import sqlite3; c=sqlite3.connect('server/fairfps.sqlite3'); [print(r) for r in c.execute('SELECT ip_address, banned_at, reason FROM ip_bans ORDER BY banned_at DESC')]"
```

IP를 관리자가 직접 차단하려면 다음 SQL을 SQLite 도구에서 실행합니다. 같은 IP를 공유하는 다른 사용자도 함께 막힐 수 있으므로, 보안 서버는 위반 시 세션만 자동 차단하고 IP는 기록만 합니다.

```powershell
INSERT INTO ip_bans (ip_address, reason) VALUES ('192.168.0.25', 'administrator restriction') ON CONFLICT (ip_address) DO UPDATE SET reason = excluded.reason, banned_at = CURRENT_TIMESTAMP;
```

경기 결과 `detail`에는 라운드 ID, 승자·패자 슬롯과 플레이어 ID, 종료 사유, 양측 점수가 들어갑니다. 위 점검 스크립트는 랜덤 공격자 ID를 실제 DB에 차단 기록으로 남깁니다.

## 6. 서버 자동 테스트

프로젝트 루트에서 실행합니다.

```powershell
cd C:\fair-fps\fair-fps
python -m unittest discover -s server -p "test*.py" -v
```

현재 테스트는 투사체 충돌·벽 충돌, 이전 라운드 부활 차단, 정상 이동·발사·코인 획득, 변조 요청·세 번 위반, 양쪽 경기 결과, 같은 ID 재접속 차단, 연결 이탈 시 상대 승리, 다음 라운드 초기화를 확인합니다. 통합 테스트의 저장소는 메모리 구현이므로 SQLite 파일에 실제 기록되는지는 위 5절에서 확인합니다.

## 7. LAN 접속 확인

1. 서버 PC와 클라이언트 PC를 같은 LAN에 연결합니다.
2. 서버 PC의 LAN IPv4 주소를 확인합니다(`ipconfig`).
3. `script/network_manager.gd`에서 `host = "192.168.0.10"` 주석을 풀고 실제 서버 PC 주소로 바꿉니다.
4. 서버 PC의 관리자 PowerShell에서 사용할 Python 서버 포트를 방화벽에 허용합니다.

```powershell
New-NetFirewallRule -DisplayName "FairFPS Secure WS" -Direction Inbound -Protocol TCP -LocalPort 7778 -Action Allow -Profile Private
```

취약 서버 시험은 포트 `7779`를 허용합니다. Spring 서비스는 loopback 전용이며 Godot LAN 게임 서버가 아닙니다. 취약 서버를 공용 인터넷에 노출하지 마세요.

## 8. Spring 백엔드 별도 시험

Spring 서비스는 Python Godot 게임 서버와 별도이며, 자체 메시지 형식(`move`, `shoot`, `reload`, `state`)을 사용합니다. 취약 프로필은 `127.0.0.1:7777`, 보안 프로필은 `127.0.0.1:7780`입니다.

```powershell
cd C:\fair-fps\fair-fps\backend
$env:FAIRFPS_ADMIN_KEY = "local-test-secret"
$env:FAIRFPS_MODE = "secure"
mvn spring-boot:run
```

보안 이벤트 API 확인:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:7780/api/admin/events" -Headers @{"X-Admin-Key" = $env:FAIRFPS_ADMIN_KEY}
```

취약 프로필은 `FAIRFPS_MODE`를 `vulnerable`로 바꾸고 재시작합니다. 두 프로필 모두 PostgreSQL이 필요합니다.
