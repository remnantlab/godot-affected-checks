extends Node
## Runs one GodotCheck, named after `--` on the command line:
##
##   godot --headless --path . res://addons/godot_checks/runner.tscn -- res://checks/check_x.gd
##
## `godot-checks scan` uses two more modes, so the game's autoloads are up
## while it looks (under `godot --script` a script naming one fails to compile):
##
##   -- --compile <file listing res:// scripts>   load each, one ok/FAIL line apiece
##   -- --smoke res://scene.tscn <frames>          run a scene for a few frames

func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if args.is_empty():
		printerr("runner: name a check after --")
		get_tree().quit(2)
		return
	if args[0] == "--compile":
		_compile(args[1])
		return
	if args[0] == "--smoke":
		await _smoke(args[1], int(args[2]) if args.size() > 2 else 10)
		return
	var path := args[0]
	var script := load(path) as GDScript
	if script == null or not script.can_instantiate():
		printerr("runner: could not load %s" % path)
		get_tree().quit(2)
		return
	var check = script.new()
	if not check is GodotCheck:
		printerr("runner: %s does not extend GodotCheck" % path)
		get_tree().quit(2)
		return
	add_child(check)
	await check.run()
	print("failures: %d" % check.failures)
	get_tree().quit(1 if check.failures else 0)


func _compile(list_file: String) -> void:
	var failures := 0
	for line in FileAccess.get_file_as_string(list_file).split("\n", false):
		var path := line.strip_edges()
		var script := load(path) as GDScript
		if script != null and script.can_instantiate():
			print("  ok   %s" % path)
		else:
			failures += 1
			print("  FAIL %s" % path)
	print("failures: %d" % failures)
	get_tree().quit(1 if failures else 0)


func _smoke(path: String, count: int) -> void:
	var packed := load(path) as PackedScene
	if packed == null:
		printerr("runner: could not load %s" % path)
		get_tree().quit(2)
		return
	add_child(packed.instantiate())
	for i in count:
		await get_tree().process_frame
	# A scene may change or quit the tree itself; then this line never comes,
	# and only errors, a crash or a hang count against it.
	print("smoke: ran %d frames" % count)
	get_tree().quit(0)
