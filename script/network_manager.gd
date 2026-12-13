extends Node

@export var coin_scene: PackedScene
@export_enum("weak_server WebSocket", "secure_server WebSocket")
var server_mode: int = 1

const HOST := "127.0.0.1"
const WEAK_WS_PORT := 7779
const SECURE_WS_PORT := 7778
const SIMULATOR_PROXY_PORT := 7781
const SEND_INTERVAL := 0.05
const PROXY_CONNECT_TIMEOUT := 1.0

@onready var player1 = $"../Player"
@onready var player2 = $"../Player2"

var websocket := WebSocketPeer.new()
var display_name: String = ""
var session_token: String = ""
var join_sent: bool = false
var connection_started: bool = false
var lobby_status: Label
var lobby_layer: CanvasLayer
var name_input: LineEdit
var server_picker: OptionButton
var join_button: Button
var my_id: int = 0
var send_timer: float = 0.0
var network_coins: Dictionary = {}
var pending_coins: Dictionary = {}
var match_ended: bool = false
var match_started: bool = false
var proxy_connecting: bool = false
var proxy_connect_elapsed: float = 0.0
var using_proxy: bool = false
var direct_host: String = HOST
var direct_port: int = SECURE_WS_PORT

func _ready() -> void:
	player1.is_local_player = false
	player2.is_local_player = false
	player1.get_node("Camera2D").enabled = false
	player2.get_node("Camera2D").enabled = false
	player1.hide()
	player2.hide()
	_load_profile()
	_create_lobby()


func _process(delta: float) -> void:
	if not connection_started:
		return
	websocket.poll()
	receive_websocket_messages()
	if proxy_connecting:
		if websocket.get_ready_state() == WebSocketPeer.STATE_OPEN:
			proxy_connecting = false
			using_proxy = true
		elif websocket.get_ready_state() == WebSocketPeer.STATE_CLOSED:
			_connect_direct_server()
			return
		else:
			proxy_connect_elapsed += delta
			if proxy_connect_elapsed >= PROXY_CONNECT_TIMEOUT:
				_connect_direct_server()
				return
	if websocket.get_ready_state() == WebSocketPeer.STATE_CLOSED:
		if connection_started:
			connection_started = false
			match_started = false
			if not match_ended and is_instance_valid(lobby_layer):
				lobby_layer.show()
				join_button.disabled = false
				lobby_status.text = "연결이 종료되었습니다. 서버 주소와 실행 상태를 확인하고 다시 시도하세요."
		return
	if websocket.get_ready_state() != WebSocketPeer.STATE_OPEN:
		return
	if not join_sent:
		var join_error := send_message({
			"type": "join", "display_name": display_name,
			"session_token": session_token
		})
		if join_error == OK:
			join_sent = true
			lobby_status.text = "시뮬레이터 프록시를 통해 입장 확인 중..." if using_proxy else "서버 입장 확인 중..."

	if my_id == 0 or match_ended or not match_started:
		return
	send_timer += delta
	if send_timer >= SEND_INTERVAL:
		send_timer = 0.0
		send_movement_input()

func _load_profile() -> void:
	const profile_path := "user://fairfps_identity.cfg"
	var config := ConfigFile.new()
	if config.load(profile_path) == OK:
		display_name = str(config.get_value("profile", "display_name", ""))
		session_token = str(config.get_value("session", "token", ""))
	if display_name.is_empty():
		display_name = "Player"

func _save_profile() -> void:
	var config := ConfigFile.new()
	config.set_value("profile", "display_name", display_name)
	config.set_value("session", "token", session_token)
	var save_error := config.save("user://fairfps_identity.cfg")
	if save_error != OK:
		push_warning("이름 또는 보안 세션을 저장하지 못했습니다: " + str(save_error))

func _create_lobby() -> void:
	lobby_layer = CanvasLayer.new()
	lobby_layer.name = "Lobby"
	add_child(lobby_layer)
	var backdrop := ColorRect.new()
	backdrop.color = Color(0.025, 0.035, 0.055, 0.94)
	backdrop.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	lobby_layer.add_child(backdrop)
	var center := CenterContainer.new()
	center.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	backdrop.add_child(center)
	var panel := PanelContainer.new()
	panel.custom_minimum_size = Vector2(460, 330)
	center.add_child(panel)
	var content := VBoxContainer.new()
	content.add_theme_constant_override("separation", 14)
	panel.add_child(content)
	var title := Label.new()
	title.text = "FAIR FPS"
	title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	title.add_theme_font_size_override("font_size", 30)
	content.add_child(title)
	var prompt := Label.new()
	prompt.text = "게임에서 사용할 이름을 입력하세요"
	prompt.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	content.add_child(prompt)
	name_input = LineEdit.new()
	name_input.placeholder_text = "플레이어 이름"
	name_input.max_length = 24
	name_input.text = display_name
	content.add_child(name_input)
	server_picker = OptionButton.new()
	server_picker.add_item("보안 서버", 1)
	server_picker.add_item("취약 서버 (실험용)", 0)
	server_picker.select(0 if server_mode == 1 else 1)
	server_picker.item_selected.connect(_on_server_selected)
	content.add_child(server_picker)
	lobby_status = Label.new()
	lobby_status.text = "시뮬레이터 프록시가 실행 중이면 자동으로 경유합니다."
	lobby_status.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	content.add_child(lobby_status)
	join_button = Button.new()
	join_button.text = "서버 접속"
	join_button.pressed.connect(_join_server)
	content.add_child(join_button)

func _on_server_selected(index: int) -> void:
	server_mode = server_picker.get_item_id(index)

func _join_server() -> void:
	display_name = name_input.text.strip_edges()
	if display_name.is_empty():
		lobby_status.text = "이름을 입력하세요."
		return
	_save_profile()
	websocket = WebSocketPeer.new()
	join_sent = false
	match_ended = false
	match_started = false
	my_id = 0
	player1.hide()
	player2.hide()
	player1.get_node("Camera2D").enabled = false
	player2.get_node("Camera2D").enabled = false
	for coin in network_coins.values():
		if is_instance_valid(coin):
			coin.queue_free()
	network_coins.clear()
	pending_coins.clear()
	var host := HOST
	# For another PC on the same LAN, uncomment this and use the server PC's LAN IPv4 address.
	# host = "192.168.0.10"
	var port := WEAK_WS_PORT if server_mode == 0 else SECURE_WS_PORT
	direct_host = host
	direct_port = port
	proxy_connecting = true
	proxy_connect_elapsed = 0.0
	using_proxy = false
	var error := websocket.connect_to_url("ws://127.0.0.1:%d/ws" % SIMULATOR_PROXY_PORT)
	if error != OK:
		_connect_direct_server()
		return
	connection_started = true
	join_button.disabled = true
	lobby_status.text = "시뮬레이터 프록시 확인 중..."

func _connect_direct_server() -> void:
	proxy_connecting = false
	using_proxy = false
	websocket = WebSocketPeer.new()
	join_sent = false
	var error := websocket.connect_to_url("ws://%s:%d/ws" % [direct_host, direct_port])
	if error != OK:
		connection_started = false
		lobby_layer.show()
		join_button.disabled = false
		lobby_status.text = "서버 연결을 시작하지 못했습니다: %s" % error
		return
	connection_started = true
	join_button.disabled = true
	lobby_status.text = "시뮬레이터 프록시가 없어 선택한 서버에 직접 연결 중..."


func receive_websocket_messages() -> void:
	while websocket.get_available_packet_count() > 0:
		_handle_message_text(websocket.get_packet().get_string_from_utf8())

func _handle_message_text(text: String) -> void:
	var message = JSON.parse_string(text)
	if typeof(message) == TYPE_DICTIONARY:
		handle_message(message)

func is_connected_to_server() -> bool:
	return websocket.get_ready_state() == WebSocketPeer.STATE_OPEN

func handle_message(message: Dictionary) -> void:
	match message.get("type", ""):
		"banned":
			match_started = false
			lobby_status.text = "접속 제한: " + str(message.get("reason", "차단된 세션 또는 IP"))
			join_button.disabled = false
			connection_started = false
		"join_rejected":
			match_started = false
			lobby_status.text = "접속 요청 거절: " + str(message.get("reason", "요청 형식 확인 필요"))
			join_button.disabled = false
			connection_started = false
		"welcome":
			my_id = int(message.get("id", 0))
			if message.has("session_token"):
				session_token = str(message["session_token"])
				_save_profile()
			
			player1.is_local_player = (my_id == 1)
			player2.is_local_player = (my_id == 2)
			_set_player_name(my_id, str(message.get("name", display_name)))
			get_player(my_id).show()
			
			player1.get_node("Camera2D").enabled = (my_id == 1)
			player2.get_node("Camera2D").enabled = (my_id == 2)
			
			print("서버 접속 완료! 내 번호: ", my_id)
			lobby_layer.hide()
			
			get_local_player().update_hud()
		"player_joined":
			_set_player_name(int(message.get("id", 0)), str(message.get("name", "Player")))
			
		"snapshot":
			var players: Dictionary = message.get("players", {})
			for key in players:
				var player_id := int(key)
				var target = get_player(player_id)
				if target != null:
					var state: Dictionary = players[key]
					target.show()
					_set_player_name(player_id, str(state.get("name", "Player %d" % player_id)))
					target.global_position = Vector2(float(state.get("x", 0)), float(state.get("y", 0)))
					target.global_rotation = float(state.get("rotation", 0))
					target.hp = int(state.get("hp", target.hp))
					target.ammo = int(state.get("ammo", target.ammo))
					target.silver = int(state.get("silver", target.silver))
					target.diamond = int(state.get("diamond", target.diamond))
					target.update_hud()
		"position_rejected":
			var player = get_local_player()
			if player != null:
				player.global_position = Vector2(float(message.get("x", 0)), float(message.get("y", 0)))
				player.global_rotation = float(message.get("rotation", 0))
		"position":
			var other_id := int(message.get("id", 0))
			var target = get_player(other_id)
			if target != null:
				var server_position := Vector2(float(message.get("x", 0)), float(message.get("y", 0)))
				if other_id == my_id:
					target.global_position = target.global_position.lerp(server_position, 0.5)
				else:
					target.global_position = server_position
					target.global_rotation = float(message.get("rotation", 0))
		"leave":
			var leaving = get_player(int(message.get("id", 0)))
			if leaving != null:
				leaving.hide()
			print("상대 플레이어 연결 종료: ", message.get("id"))
			
		"coin_spawn":
			spawn_network_coin(message)
			
		"coin_remove":
			var coin_id := int(message.get("coin_id", -1))
			
			pending_coins.erase(coin_id)
			
			if network_coins.has(coin_id):
				var coin = network_coins[coin_id]
				
				if is_instance_valid(coin):
					coin.queue_free()
					
				network_coins.erase(coin_id)
				
		"currency_update":
			var player = get_local_player()
			
			if player != null:
				player.silver = int(message.get("silver", 0))
				player.diamond = int(message.get("diamond", 0))
				
				player.update_hud()
				
				print("서버 재화 갱신: 은화=", player.silver, ", 다이아=", player.diamond)
		
		"coin_rejected":
			var coin_id := int(message.get("coin_id", -1))
			pending_coins.erase(coin_id)
			
			print("코인 획득 거절! ID=", coin_id, " 이유=", message.get("reason", "unknown"))
		
		"match_timer":
			match_started = bool(message.get("started", true))
			var remaining := int(message.get("remaining", 0))

			var hud = get_tree().current_scene.get_node_or_null(
				"CanvasLayer/HUD"
			)
			if hud != null:
				hud.update_timer(remaining)
				hud.set_match_waiting(not match_started)
				
		"bullet_spawn":
			spawn_server_bullet(message)
			
		"ammo_update":
			var player = get_local_player()
			
			if player != null:
				player.ammo = int(message.get("ammo", 0))
				player.is_reloading = bool(message.get("reloading", false))
				player.update_hud()
				
			if player != null:
				print("[AMMO UPDATE] ammo=", player.ammo, " reloading=", player.is_reloading)
				
		"hp_update":
			var target = get_player(int(message.get("id", 0)))
			if target != null:
				target.hp = int(message.get("hp", target.hp))
				target.update_hud()
				if target.hp <= 0:
					target.server_die()
		"player_respawn":
			var target = get_player(int(message.get("id", 0)))
			if target != null:
				target.server_respawn(
					Vector2(float(message.get("x", 0)), float(message.get("y", 0))),
					int(message.get("hp", target.max_hp))
				)
		"shoot_rejected":
			print("서버에서 발사 거절")
		"request_rejected":
			print("서버 검증에서 요청 거절: ", message.get("reason", "unknown"))
				
		"match_end":
			match_started = false
			match_ended = true
			print("경기 종료!")
			var winner := int(message.get("winner", 0))
			var p1_diamond := int(message.get("p1_diamond", 0))
			var p1_silver := int(message.get("p1_silver", 0))
			var p2_diamond := int(message.get("p2_diamond", 0))
			var p2_silver := int(message.get("p2_silver", 0))
			var result_text := "DRAW!"
			var result_color := Color.YELLOW
			if winner == my_id:
				result_text = "VICTORY!"
				result_color = Color.LIME_GREEN
			elif winner != 0:
				result_text = "DEFEAT!"
				result_color = Color.TOMATO

			var hud = get_tree().current_scene.get_node_or_null("CanvasLayer/HUD")
			if hud != null:
				hud.update_timer(0)
				hud.set_match_waiting(false)
				var game_over = hud.get_node_or_null("GameOver")
				if game_over != null:
					var result_label = game_over.get_node_or_null("GameOverLabel")
					if result_label != null:
						result_label.add_theme_font_size_override("font_size", 32)
						result_label.modulate = result_color
						result_label.text = "\n".join([
							result_text,
							"",
							"PLAYER 1",
							"Diamond: %d | Silver: %d" % [p1_diamond, p1_silver],
							"",
							"PLAYER 2",
							"Diamond: %d | Silver: %d" % [p2_diamond, p2_silver]
						])
					game_over.show()
func send_message(message: Dictionary) -> Error:
	if websocket.get_ready_state() != WebSocketPeer.STATE_OPEN:
		return ERR_UNAVAILABLE
	return websocket.send_text(JSON.stringify(message))

func send_movement_input() -> void:
	var player = get_local_player()
	if player == null or match_ended or not match_started:
		return
	var direction := Input.get_vector("move_left", "move_right", "move_up", "move_down")
	send_message({
		"type": "move_input",
		"dx": direction.x,
		"dy": direction.y,
		"rotation": player.global_rotation
	})

func spawn_network_coin(message: Dictionary) -> void:
	var coin_id := int(message.get("coin_id", -1))
	if coin_id < 0:
		return
	
	# 같은 ID의 코인이 이미 존재하면 중복 생성하지 않음
	if network_coins.has(coin_id):
		return
	
	if coin_scene == null:
		push_error("NetworkManager: Coin Scene이 없습니다.")
		return
	
	var coin = coin_scene.instantiate()
	
	coin.coin_type = str(message.get("coin_type", "silver"))
	coin.amount = int(message.get("amount", 1))
	
	# 서버 코인 식별자 저장
	coin.set_meta("coin_id", coin_id)

	get_tree().current_scene.add_child(coin)
	
	coin.global_position = Vector2(
		float(message.get("x", 0)),
		float(message.get("y", 0))
	)
	network_coins[coin_id] = coin
	
	print( "서버 코인 생성: ID=", coin_id," 종류=", coin.coin_type," 위치=", coin.global_position)
func get_player(id: int):
	match id:
		1:
			return player1
		2:
			return player2
			
	return null

func _set_player_name(id: int, value: String) -> void:
	var target = get_player(id)
	if target != null and target.has_method("set_display_name"):
		target.set_display_name(value)
	
func get_local_player():
	return get_player(my_id)
	
func request_collect_coin(coin_id: int) -> void:
	if match_ended or not match_started or not is_connected_to_server():
		return
	if my_id == 0:
		return
	if pending_coins.has(coin_id):
		return
		
	pending_coins[coin_id] = true
	send_movement_input()
	
	var error := send_message({
		"type": "collect_coin",
		"coin_id": coin_id
	})
	
	if error != OK:
		pending_coins.erase(coin_id)
		
func request_shoot(rotation_value: float) -> void:
	if not is_connected_to_server():
		return
	
	if my_id == 0 or match_ended or not match_started:
		return
	
	send_message({
		"type": "shoot_request",
		"rotation": rotation_value
	})

func request_reload() -> void:
	if not is_connected_to_server():
		return
		
	if my_id == 0 or match_ended or not match_started:
		return
		
	send_message({"type": "reload_request"})
	
func spawn_server_bullet(message: Dictionary) -> void:
	var shooter_id := int(message.get("shooter_id", 0))
	var shooter = get_player(shooter_id)
	
	if shooter == null or shooter.bullet_scene == null:
		return
	
	var bullet = shooter.bullet_scene.instantiate()
	bullet.shooter = shooter
	bullet.visual_only = true
	
	get_tree().current_scene.add_child(bullet)
	
	var rotation_value := float(message.get("rotation", 0))
	
	bullet.global_position = Vector2(
		float(message.get("x", 0)),
		float(message.get("y", 0))
	)
	
	bullet.direction = Vector2.RIGHT.rotated(rotation_value)
	bullet.global_rotation = rotation_value
	
