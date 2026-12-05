extends Node
## Runs one GodotCheck, named after `--` on the command line:
##
##   godot --headless --path . res://addons/godot_checks/runner.tscn -- res://checks/check_x.gd

func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if args.is_empty():
		printerr("runner: name a check after --")
		get_tree().quit(2)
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
