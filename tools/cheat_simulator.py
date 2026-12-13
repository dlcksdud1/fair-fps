from __future__ import annotations

import asyncio
import json
import math
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from websockets.asyncio.client import connect
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed


PROXY_HOST = "127.0.0.1"
PROXY_PORT = 7781
MOVE_SPEED = 250.0
MAX_MOVE_INTERVAL = 0.1


class CheatSimulator:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("FairFPS Cheat Simulator")
        self.root.geometry("620x610")
        self.root.minsize(560, 540)
        self.events: queue.Queue[tuple[str, str]] = queue.Queue()
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()
        self.proxy_server = None
        self.proxy_target: tuple[str, int] | None = None
        self.proxy_secure = False
        self.proxy_client_active = False
        self.target_host = tk.StringVar(value="127.0.0.1")
        self.server = tk.StringVar(value="취약 서버 (7779)")
        self.god_mode = tk.BooleanVar(value=True)
        self.unlimited_ammo = tk.BooleanVar(value=True)
        self.speed_boost = tk.BooleanVar(value=True)
        self.wall_pass = tk.BooleanVar(value=True)
        self.wall_penetration = tk.BooleanVar(value=True)
        self.auto_fire = tk.BooleanVar(value=False)
        self.aim_override = tk.BooleanVar(value=False)
        self.angle = tk.DoubleVar(value=0.0)
        self.cheats = {
            "god_mode": True, "unlimited_ammo": True, "speed_boost": True,
            "wall_pass": True, "wall_penetration": True, "auto_fire": False,
        }
        self.rotation = 0.0
        self.client_rotation = 0.0
        self.player_id = 0
        self.player_x = 0.0
        self.player_y = 0.0
        self.player_position_known = False
        self.status = tk.StringVar(value="Godot 클라이언트를 이 프록시로 연결하세요.")
        for name, variable in (
            ("god_mode", self.god_mode), ("unlimited_ammo", self.unlimited_ammo),
            ("speed_boost", self.speed_boost), ("wall_pass", self.wall_pass),
            ("wall_penetration", self.wall_penetration), ("auto_fire", self.auto_fire),
        ):
            variable.trace_add("write", lambda *_args, key=name, source=variable: self.cheats.__setitem__(key, source.get()))
        self.angle.trace_add("write", lambda *_args: self._sync_rotation())

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self._drain_events)

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def _sync_rotation(self) -> None:
        try:
            self.rotation = float(self.angle.get())
        except (tk.TclError, ValueError):
            self.rotation = 0.0

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="FairFPS Cheat Simulator", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(
            outer,
            text="별도 플레이어로 입장하지 않고 Godot 플레이어의 연결을 중계·변조합니다.",
            wraplength=580,
        ).pack(anchor="w", pady=(4, 12))

        connection = ttk.LabelFrame(outer, text="중계 대상 서버", padding=10)
        connection.pack(fill="x")
        ttk.Label(connection, text="서버 주소").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Entry(connection, textvariable=self.target_host, width=22).grid(row=0, column=1, sticky="ew", pady=4)
        ttk.Label(connection, text="서버 모드").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=4)
        ttk.Combobox(
            connection, textvariable=self.server,
            values=("취약 서버 (7779)", "보안 서버 (7778)"), state="readonly",
        ).grid(row=1, column=1, sticky="ew", pady=4)
        self.proxy_button = ttk.Button(connection, text="프록시 시작", command=self.toggle_proxy)
        self.proxy_button.grid(row=0, column=2, rowspan=2, padx=(12, 0), sticky="ns")
        connection.columnconfigure(1, weight=1)
        ttk.Label(
            connection, text="Godot 주소: 127.0.0.1   포트: 7781",
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 0))

        cheats = ttk.LabelFrame(outer, text="변조 옵션", padding=10)
        cheats.pack(fill="x", pady=12)
        ttk.Checkbutton(cheats, text="갓모드: HP 1000 및 피격 시 복구", variable=self.god_mode).pack(anchor="w", pady=2)
        ttk.Checkbutton(cheats, text="탄약 무제한 (탄약 9999 보충)", variable=self.unlimited_ammo).pack(anchor="w", pady=2)
        ttk.Checkbutton(cheats, text="이동 속도 3배", variable=self.speed_boost).pack(anchor="w", pady=2)
        ttk.Checkbutton(cheats, text="벽 통과 (좌표 변조)", variable=self.wall_pass).pack(anchor="w", pady=2)
        ttk.Checkbutton(cheats, text="벽 관통 탄환", variable=self.wall_penetration).pack(anchor="w", pady=2)
        ttk.Checkbutton(cheats, text="자동 발사", variable=self.auto_fire).pack(anchor="w", pady=2)
        aim = ttk.Frame(cheats)
        aim.pack(fill="x", pady=(6, 0))
        ttk.Label(aim, text="발사 각도").pack(side="left")
        ttk.Spinbox(aim, from_=-math.pi, to=math.pi, increment=0.1, textvariable=self.angle, width=10).pack(side="left", padx=8)
        ttk.Label(aim, text="라디안 (0 = 오른쪽)").pack(side="left")
        ttk.Checkbutton(
            cheats, text="강제 조준 각도 사용 (기본: 게임 커서 방향)",
            variable=self.aim_override,
        ).pack(anchor="w", pady=(4, 0))

        ttk.Label(outer, textvariable=self.status, wraplength=580).pack(anchor="w", pady=(0, 8))
        log_frame = ttk.LabelFrame(outer, text="프록시 로그", padding=8)
        log_frame.pack(fill="both", expand=True)
        self.log = tk.Text(log_frame, height=8, state="disabled", wrap="word")
        self.log.pack(fill="both", expand=True)
        self._write_log("1) 프록시 시작  2) Godot에서 '시뮬레이터 프록시' 체크  3) 게임 접속")

    def _endpoint(self) -> tuple[str, int, bool]:
        host = self.target_host.get().strip()
        if not host:
            raise ValueError("대상 서버 주소를 입력하세요.")
        secure = self.server.get().startswith("보안")
        return host, 7778 if secure else 7779, secure

    def toggle_proxy(self) -> None:
        if self.proxy_server is not None:
            asyncio.run_coroutine_threadsafe(self._stop_proxy(), self.loop)
            return
        try:
            host, port, secure = self._endpoint()
        except ValueError as exc:
            messagebox.showerror("접속 정보", str(exc))
            return
        self.proxy_button.configure(state="disabled")
        asyncio.run_coroutine_threadsafe(self._start_proxy(host, port, secure), self.loop)

    async def _start_proxy(self, host: str, port: int, secure: bool) -> None:
        try:
            self.proxy_server = await serve(self._handle_player, PROXY_HOST, PROXY_PORT, max_size=8192)
            self.proxy_target = (host, port)
            self.proxy_secure = secure
            self.events.put(("button", "프록시 중지"))
            self.events.put(("status", f"프록시 대기 중 · 대상 {host}:{port} · Godot은 127.0.0.1:7781로 접속"))
            self.events.put(("log", f"프록시 시작: 127.0.0.1:7781 → {host}:{port}"))
        except OSError as exc:
            self.events.put(("status", f"프록시 시작 실패: {exc}"))
            self.events.put(("button", "프록시 시작"))

    async def _stop_proxy(self) -> None:
        server = self.proxy_server
        if server is not None:
            server.close(close_connections=True)
            await server.wait_closed()
            self.proxy_server = None
        self.proxy_target = None
        self.proxy_secure = False
        self.player_id = 0
        self.player_position_known = False
        self.events.put(("status", "프록시가 중지되었습니다."))
        self.events.put(("button", "프록시 시작"))

    async def _handle_player(self, client: ServerConnection) -> None:
        if self.proxy_client_active:
            await client.close(code=1013, reason="simulator proxies one player at a time")
            return
        self.proxy_client_active = True
        if self.proxy_target is None:
            await client.close(code=1013, reason="simulator proxy is stopped")
            self.proxy_client_active = False
            return
        host, port = self.proxy_target
        self.player_id = 0
        self.player_position_known = False
        try:
            async with connect(f"ws://{host}:{port}/ws", open_timeout=8, max_size=8192) as upstream:
                self.events.put(("status", f"Godot 플레이어를 {host}:{port}로 중계 중"))
                self.events.put(("log", f"플레이어 연결 중계 시작: {host}:{port}"))
                send_lock = asyncio.Lock()

                async def send_upstream(data: str) -> None:
                    async with send_lock:
                        await upstream.send(data)

                to_server = asyncio.create_task(self._forward_to_server(client, send_upstream))
                to_client = asyncio.create_task(self._forward_to_client(upstream, client, send_upstream))
                done, pending = await asyncio.wait((to_server, to_client), return_when=asyncio.FIRST_COMPLETED)
                for task in pending:
                    task.cancel()
                await asyncio.gather(*done, *pending, return_exceptions=True)
        except Exception as exc:
            self.events.put(("status", f"중계 연결 종료: {exc}"))
            self.events.put(("log", f"중계 오류: {exc}"))
        finally:
            self.proxy_client_active = False
            self.player_id = 0
            self.player_position_known = False
            if self.proxy_server is not None:
                self.events.put(("status", "플레이어 연결이 종료되었습니다. Godot에서 다시 접속할 수 있습니다."))
                self.events.put(("log", "플레이어 연결 종료"))

    async def _forward_to_server(self, client: ServerConnection, send_upstream) -> None:
        loop = asyncio.get_running_loop()
        last_move = loop.time()
        god_mode_initialized = False
        ammo_initialized = False
        last_shot = 0.0
        async for raw in client:
            try:
                message = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                await send_upstream(raw)
                continue
            if not isinstance(message, dict):
                await send_upstream(raw)
                continue

            kind = message.get("type")
            now = loop.time()
            if kind == "move_input":
                dx = float(message.get("dx", 0.0))
                dy = float(message.get("dy", 0.0))
                self.client_rotation = float(message.get("rotation", self.client_rotation))
                shot_rotation = self.rotation if self.aim_override.get() else self.client_rotation
                scale = 3.0 if self.cheats["speed_boost"] else 1.0
                if self.cheats["wall_pass"] and self.player_position_known:
                    elapsed = min(max(now - last_move, 0.0), MAX_MOVE_INTERVAL) or 0.05
                    self.player_x += dx * scale * MOVE_SPEED * elapsed
                    self.player_y += dy * scale * MOVE_SPEED * elapsed
                    message = {
                        "type": "position", "x": self.player_x, "y": self.player_y,
                        "rotation": shot_rotation, "noclip": True,
                    }
                else:
                    message["dx"] = dx * scale
                    message["dy"] = dy * scale
                    if self.aim_override.get():
                        message["rotation"] = self.rotation
                last_move = now
                await send_upstream(json.dumps(message, separators=(",", ":")))

                state: dict[str, int | bool] = {"type": "state"}
                if self.cheats["god_mode"] and not god_mode_initialized:
                    state.update(hp=1000, alive=True)
                    god_mode_initialized = True
                elif not self.cheats["god_mode"]:
                    god_mode_initialized = False
                if self.cheats["unlimited_ammo"] and not ammo_initialized:
                    state["ammo"] = 9999
                    ammo_initialized = True
                elif not self.cheats["unlimited_ammo"]:
                    ammo_initialized = False
                if len(state) > 1:
                    await send_upstream(json.dumps(state, separators=(",", ":")))

                if self.cheats["auto_fire"] and now - last_shot >= 0.2:
                    shot: dict[str, float | int | bool | str] = {
                        "type": "shoot_request", "rotation": shot_rotation,
                    }
                    if self.cheats["wall_penetration"]:
                        shot["wall_penetration"] = True
                    if self.cheats["unlimited_ammo"]:
                        shot["ammo"] = 10000
                    await send_upstream(json.dumps(shot, separators=(",", ":")))
                    last_shot = now
            elif kind == "shoot_request":
                self.client_rotation = float(message.get("rotation", self.client_rotation))
                if self.aim_override.get():
                    message["rotation"] = self.rotation
                if self.cheats["wall_penetration"]:
                    message["wall_penetration"] = True
                if self.cheats["unlimited_ammo"]:
                    # Weak server applies supplied ammo before subtracting this shot.
                    message["ammo"] = 10000
                await send_upstream(json.dumps(message, separators=(",", ":")))
            else:
                await send_upstream(raw)

    async def _forward_to_client(self, upstream, client: ServerConnection, send_upstream) -> None:
        async for raw in upstream:
            try:
                message = json.loads(raw)
                kind = message.get("type") if isinstance(message, dict) else None
                if kind == "welcome":
                    self.player_id = int(message.get("id", 0))
                    self.events.put(("log", f"기존 Godot 플레이어 슬롯 {self.player_id} 중계 중"))
                elif kind == "snapshot":
                    players = message.get("players", {})
                    state = players.get(str(self.player_id), players.get(self.player_id, {}))
                    if state:
                        self.player_x = float(state.get("x", self.player_x))
                        self.player_y = float(state.get("y", self.player_y))
                        self.player_position_known = True
                elif kind == "position" and int(message.get("id", 0)) == self.player_id:
                    self.player_x = float(message.get("x", self.player_x))
                    self.player_y = float(message.get("y", self.player_y))
                    self.player_position_known = True
                elif kind == "hp_update" and int(message.get("id", 0)) == self.player_id:
                    hp = int(message.get("hp", 0))
                    if self.cheats["god_mode"] and not self.proxy_secure and hp < 1000:
                        await send_upstream(json.dumps(
                            {"type": "state", "hp": 1000, "alive": True},
                            separators=(",", ":"),
                        ))
                        message["hp"] = 1000
                        raw = json.dumps(message, separators=(",", ":"))
                elif kind in {"request_rejected", "join_rejected", "banned", "full", "match_end"}:
                    self.events.put(("log", f"서버 응답 [{kind}]: {message}"))
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
            await client.send(raw)

    def _drain_events(self) -> None:
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "log":
                self._write_log(value)
            elif kind == "status":
                self.status.set(value)
            elif kind == "button":
                self.proxy_button.configure(text=value, state="normal")
        self.root.after(100, self._drain_events)

    def _write_log(self, message: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", message + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def close(self) -> None:
        if self.proxy_server is not None:
            asyncio.run_coroutine_threadsafe(self._stop_proxy(), self.loop)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    CheatSimulator(root)
    root.mainloop()


if __name__ == "__main__":
    main()
