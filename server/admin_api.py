import os
import sqlite3
from pathlib import Path
from contextlib import closing
from fastapi import FastAPI, HTTPException
import secrets
from fastapi import Depends, Security
from fastapi.security import APIKeyHeader
from fastapi import Query
from datetime import datetime, timedelta, timezone

app = FastAPI(
    title="FairFPS Admin API",
    version="1.0.0"
)

ADMIN_KEY = os.getenv("FAIR_FPS_ADMIN_KEY")

if not ADMIN_KEY:
    raise RuntimeError("FAIR_FPS_ADMIN_KEY is not configured")

api_key_header = APIKeyHeader(
    name="X-Admin-Key",
    auto_error=False
)

def verify_admin(api_key: str = Security(api_key_header)):
    if not api_key or not secrets.compare_digest(api_key, ADMIN_KEY):
        raise HTTPException(
            status_code=401,
            detail="Invalid admin key"
        )

# 데이터베이스 경로
DB_PATH = Path(os.getenv(
    "FAIR_FPS_DATABASE_PATH",
    str(Path(__file__).with_name("fairfps.sqlite3"))
)).resolve()


# 데이터베이스 연결
def get_db(write: bool = False):
    if not DB_PATH.is_file():
        raise HTTPException(
            status_code=503,
            detail="Database not found"
        )

    mode = "rw" if write else "ro"

    conn = sqlite3.connect(
        DB_PATH.as_uri() + f"?mode={mode}",
        uri=True,
        timeout=5.0
    )

    conn.row_factory = sqlite3.Row
    return conn


@app.get("/")
def root():
    return {
        "service": "FairFPS Admin API",
        "status": "running"
    }


# 플레이어 목록 조회
@app.get("/api/admin/players",
         dependencies=[Depends(verify_admin)])
def get_players():
    with closing(get_db()) as conn:
        rows = conn.execute("""
            SELECT
                session_id,
                display_name,
                issued_at,
                last_seen,
                last_ip,
                banned_at,
                ban_reason
            FROM player_sessions
            ORDER BY last_seen DESC
        """).fetchall()

        return [dict(row) for row in rows]

@app.post(
    "/api/admin/players/{session_id}/unban",
    dependencies=[Depends(verify_admin)]
)
def unban_player(session_id: str):
    with closing(get_db(write=True)) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")

            # 플레이어 존재 여부 확인
            player = conn.execute("""
                SELECT session_id, display_name,
                       banned_at, last_ip
                FROM player_sessions
                WHERE session_id = ?
            """, (session_id,)).fetchone()

            if player is None:
                raise HTTPException(
                    status_code=404,
                    detail="Player not found"
                )

            # 이미 밴 해제된 플레이어인지 확인
            if player["banned_at"] is None:
                raise HTTPException(
                    status_code=409,
                    detail="Player is not banned"
                )

            # 세션 밴 해제
            conn.execute("""
                UPDATE player_sessions
                SET banned_at = NULL,
                    ban_reason = NULL
                WHERE session_id = ?
            """, (session_id,))

            # 게임 플레이어 밴 해제
            conn.execute("""
                UPDATE game_players
                SET banned_at = NULL,
                    ban_reason = NULL
                WHERE player_id = ?
            """, (session_id,))

            # 관리자 작업 로그 기록
            conn.execute("""
                INSERT INTO security_events (
                    mode,
                    player_id,
                    event_type,
                    detail,
                    ip_address
                )
                VALUES (
                    'secure',
                    ?,
                    'player_unbanned',
                    'Player unbanned by administrator',
                    ?
                )
            """, (session_id, player["last_ip"]))

    return {
        "success": True,
        "session_id": session_id,
        "display_name": player["display_name"],
        "message": "Player unbanned successfully"
    }

@app.get(
    "/api/admin/events",
    dependencies=[Depends(verify_admin)]
)
def get_events(
    limit: int = Query(default=100, ge=1, le=500)
):
    with closing(get_db()) as conn:
        rows = conn.execute("""
            SELECT
                e.id,
                e.occurred_at,
                e.mode,
                e.player_id,
                p.display_name,
                e.event_type,
                e.detail,
                e.ip_address
            FROM security_events e
            LEFT JOIN player_sessions p
                ON e.player_id = p.session_id
            ORDER BY e.id DESC
            LIMIT ?
        """, (limit,)).fetchall()

        return [dict(row) for row in rows]

@app.get(
    "/api/admin/stats",
    dependencies=[Depends(verify_admin)]
)
def get_stats():
    with closing(get_db()) as conn:
        with conn:
            conn.execute("BEGIN")

            # 전체 보안 이벤트 집계
            totals = conn.execute("""
                SELECT
                    COUNT(CASE
                        WHEN event_type = 'cheat_detected'
                        THEN 1
                    END) AS total_detections,

                    COUNT(CASE
                        WHEN event_type = 'player_banned'
                        THEN 1
                    END) AS total_bans,

                    COUNT(CASE
                        WHEN event_type = 'player_unbanned'
                        THEN 1
                    END) AS total_unbans

                FROM security_events
                WHERE mode = 'secure'
            """).fetchone()

            # 치트 탐지 유형별 집계
            cheat_types = conn.execute("""
                SELECT
                    CASE
                        WHEN detail LIKE
                            'action=move_input %'
                            THEN 'Movement'

                        WHEN detail LIKE
                            'action=shoot_request detail=shot too fast %'
                            THEN 'Rapid Fire'

                        WHEN detail LIKE
                            'action=shoot_request %'
                            THEN 'Invalid Shot'

                        WHEN detail LIKE
                            'action=position %'
                            THEN 'Teleport'

                        WHEN detail LIKE
                            'action=state %'
                            THEN 'State Manipulation'

                        ELSE 'Other'
                    END AS name,

                    COUNT(*) AS count

                FROM security_events
                WHERE event_type = 'cheat_detected'
                  AND mode = 'secure'

                GROUP BY name
                ORDER BY count DESC
            """).fetchall()

            # 최근 24개 시간 구간
            now = datetime.now(timezone.utc).replace(
                minute=0,
                second=0,
                microsecond=0
            )

            start = now - timedelta(hours=23)
            end = now + timedelta(hours=1)

            hourly_rows = conn.execute("""
                SELECT
                    strftime(
                        '%Y-%m-%d %H:00:00',
                        occurred_at
                    ) AS hour,

                    COUNT(*) AS count

                FROM security_events
                WHERE event_type = 'cheat_detected'
                  AND mode = 'secure'
                  AND occurred_at >= ?
                  AND occurred_at < ?

                GROUP BY hour
                ORDER BY hour
            """, (
                start.strftime("%Y-%m-%d %H:%M:%S"),
                end.strftime("%Y-%m-%d %H:%M:%S")
            )).fetchall()

            hourly_map = {
                row["hour"]: row["count"]
                for row in hourly_rows
            }

            hourly = []

            for i in range(24):
                hour = start + timedelta(hours=i)
                key = hour.strftime(
                    "%Y-%m-%d %H:%M:%S"
                )

                hourly.append({
                    "hour": hour.isoformat(),
                    "count": hourly_map.get(key, 0)
                })

    return {
        "total_detections": totals["total_detections"],
        "total_bans": totals["total_bans"],
        "total_unbans": totals["total_unbans"],
        "cheat_types": [
            dict(row) for row in cheat_types
        ],
        "hourly_detections": hourly
    }