# FairFPS 관리자 대시보드

Python 보안 서버의 SQLite DB에서 플레이어, 밴 상태, 보안 이벤트와 탐지 통계를 조회합니다. 밴 해제 기능도 제공합니다.

## 실행

먼저 별도 터미널에서 보안 게임 서버를 켜 DB 파일을 준비합니다.

```powershell
cd C:\fair-fps\fair-fps
python server\secure_server.py
```

터미널 1에서 프로젝트의 관리자 API를 실행합니다.

```powershell
cd C:\fair-fps\fair-fps\server
python -m pip install -r requirements.txt
$env:FAIR_FPS_ADMIN_KEY = (python -c "import secrets; print(secrets.token_urlsafe(32))")
python -m uvicorn admin_api:app --host 127.0.0.1 --port 8000
```

터미널 2에서 화면을 실행합니다.

```powershell
cd C:\fair-fps\fair-fps\admin
npm install
npm run dev
```

브라우저에서 `http://127.0.0.1:5173`을 열고 터미널 1에서 생성한 관리자 키를 입력합니다. 보안 게임 서버와 관리자 API가 같은 DB를 쓰도록, 별도 경로를 설정했다면 두 터미널 모두 `FAIR_FPS_DATABASE_PATH`를 동일하게 지정해야 합니다.

관리자 API에는 플레이어 IP와 밴 해제 기능이 포함됩니다. 기본 실행 주소인 `127.0.0.1`을 유지하고 LAN이나 인터넷에 공개하지 마세요.
