extends SceneTree
## How many of a thing can this machine draw? Spawns N copies of a scene on
## rings round a camera, plays their animation, and measures frame times.
## Run it windowed (a headless run draws nothing):
##
##   godot --path . --script res://addons/godot_checks/bench.gd -- --scene res://npc.tscn --count 60
##
## Options after `--`:
##   --scene PATH      the scene to copy (required)
##   --count N         copies (default 30)
##   --anim NAME       animation to play on each copy's AnimationPlayer (default: its first)
##   --every K         advance each copy's animation every Kth frame, in turn (animation LOD)
##   --frozen          no animation at all, to weigh animation alone
##   --warmup S        seconds before measuring (default 3)
##   --seconds S       seconds to measure (default 20)
##   --target-fps F    frames slower than this count as misses (default 60)
##   --csv PATH        append one result row here
##   --vsync           keep vsync on (off by default, so the monitor does not cap the result)
##
## Prints average, median, 99th percentile and worst frame time, and the share of
## frames that missed the target.

var _opt := {}
var _players: Array[AnimationPlayer] = []
var _times := PackedFloat32Array()
var _clock := 0.0
var _frame := 0
var _every := 1


func _initialize() -> void:
	var args := OS.get_cmdline_user_args()
	var i := 0
	while i < args.size():
		var a := args[i]
		if a.begins_with("--"):
			var value := args[i + 1] if i + 1 < args.size() and not args[i + 1].begins_with("--") else "true"
			_opt[a.substr(2)] = value
			i += 2 if value != "true" else 1
		else:
			i += 1
	if not _opt.has("scene"):
		printerr("bench: --scene res://... is required")
		quit(2)
		return
	var packed := load(_opt.scene) as PackedScene
	if packed == null:
		printerr("bench: cannot load %s" % _opt.scene)
		quit(2)
		return
	_every = maxi(1, int(_opt.get("every", "1")))
	if not _opt.has("vsync"):
		# Measure what the machine can do, not the monitor's refresh rate.
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
		Engine.max_fps = 0
	var count := int(_opt.get("count", "30"))
	var world := Node3D.new()
	root.add_child(world)
	var cam := Camera3D.new()
	world.add_child(cam)
	cam.look_at_from_position(Vector3(0, 18, 30), Vector3.ZERO)
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-50, 30, 0)
	sun.shadow_enabled = true
	world.add_child(sun)
	for n in count:
		var thing: Node = packed.instantiate()
		world.add_child(thing)
		if thing is Node3D:
			var ring := 3.0 + 2.0 * floorf(sqrt(n))
			var angle := n * 2.39996   # golden angle: even spread, no lines
			(thing as Node3D).position = Vector3(cos(angle) * ring, 0, sin(angle) * ring)
		var player := thing.find_child("AnimationPlayer", true, false) as AnimationPlayer
		if player and not _opt.has("frozen"):
			var anim: String = _opt.get("anim", "")
			if anim == "" and player.get_animation_list().size() > 0:
				anim = player.get_animation_list()[0]
			if anim != "":
				player.play(anim)
				player.seek(fmod(n * 0.37, maxf(player.current_animation_length, 0.01)), true)
				if _every > 1:
					player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
					_players.append(player)
	process_frame.connect(_tick)


func _tick() -> void:
	var dt := root.get_process_delta_time()
	_frame += 1
	for k in _players.size():
		if (_frame + k) % _every == 0:
			_players[k].advance(dt * _every)
	_clock += dt
	var warm := float(_opt.get("warmup", "3"))
	if _clock < warm:
		return
	_times.append(dt * 1000.0)
	if _clock >= warm + float(_opt.get("seconds", "20")):
		_report()


func _report() -> void:
	process_frame.disconnect(_tick)
	var sorted := _times.duplicate()
	sorted.sort()
	var n := sorted.size()
	var total := 0.0
	for t in sorted:
		total += t
	var target_ms := 1000.0 / float(_opt.get("target-fps", "60"))
	var misses := 0
	for t in sorted:
		if t > target_ms:
			misses += 1
	var row := {
		"scene": _opt.scene, "count": int(_opt.get("count", "30")), "every": _every,
		"frozen": _opt.has("frozen"), "frames": n, "avg_ms": total / n, "p50_ms": sorted[n / 2],
		"p99_ms": sorted[mini(n - 1, int(n * 0.99))], "worst_ms": sorted[n - 1],
		"fps": 1000.0 / (total / n), "missed": float(misses) / n,
		"renderer": RenderingServer.get_current_rendering_method(),
		"gpu": RenderingServer.get_video_adapter_name(),
	}
	print("bench %s x%d: avg %.2f ms (%.0f fps), p50 %.2f, p99 %.2f, worst %.2f, %.1f%% over %.1f ms"
		% [row.scene, row.count, row.avg_ms, row.fps, row.p50_ms, row.p99_ms, row.worst_ms,
		   row.missed * 100.0, target_ms])
	if _opt.has("csv"):
		var path: String = _opt.csv
		var fresh := not FileAccess.file_exists(path)
		var f := FileAccess.open(path, FileAccess.READ_WRITE if not fresh else FileAccess.WRITE)
		if f:
			f.seek_end()
			if fresh:
				f.store_line(",".join(row.keys()))
			f.store_line(",".join(row.values().map(func(v): return str(v))))
	quit(0)
