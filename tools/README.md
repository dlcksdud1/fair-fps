# FairFPS Cheat Simulator

The simulator is a local WebSocket proxy. It does not join the match or occupy a player slot. Route one existing Godot client's connection through the proxy; its outgoing messages are modified before they reach the selected game server.

- **God mode:** sets HP to 1000 once and restores it after damage on the weak server.
- **Unlimited ammo:** sets ammo to 9999 once; each shot carries ammo 10000 before the server subtracts one, leaving 9999. It sends no periodic refill packets.
- **3× movement:** multiplies that player's movement input.
- **Wall pass:** replaces movement messages with direct position updates.
- **Wall penetration:** adds the test flag to that player's shots.
- **Auto-fire:** sends shots as the connected player.
- **Aim angle:** uses the Godot cursor direction by default; enable **강제 조준 각도 사용** to replace it with the simulator's angle value.
- **Secure server:** rejects the modified messages and can ban the connected player's session under the existing violation policy.

## Use

1. Start the Python game server you want to compare: weak on `7779` or secure on `7778`.
2. Run the simulator and select that server mode and address.
3. Click **프록시 시작**. The local proxy listens at `127.0.0.1:7781`.
4. In Godot's lobby, connect normally. Godot automatically uses the running proxy; if it is not listening, Godot connects directly to the selected server.
5. Toggle the cheat options while playing. The game remains the same Godot player and uses the same server session.

Use one Godot client through the proxy and one normal Godot client as the opponent. The proxy listens only on this PC, so the tested Godot client must run on the same PC. The server address in the simulator is the upstream game server; Godot connects to the local proxy.

For source execution, from the project root:

```powershell
python -m pip install -r tools\requirements.txt
python tools\cheat_simulator.py
```

## Build a Windows executable

Run in PowerShell. The cursor-fix proxy is written to `tools\dist\FairFPSCheatSimulatorProxyV2-CursorFix.exe`.

```powershell
.\tools\build_cheat_simulator.ps1
```

Use only with FairFPS servers you control. Secure-mode simulation intentionally exercises detection and may end or ban the tested session.
