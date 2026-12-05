class_name GodotCheck
extends Node
## Base for headless checks. Extend it and put the checks in run():
##
##   extends GodotCheck          # or: extends "res://addons/godot_checks/check.gd"
##   func run() -> void:
##       expect(Enemy.new().hp == 3, "enemies start at 3 hp")
##
## Run one by hand with
##
##   godot --headless --path . res://addons/godot_checks/runner.tscn -- res://checks/check_enemy.gd
##
## or let `godot-checks run` do it. The runner scene starts the game the normal
## way first, so autoloads and class_names resolve inside the check -- under
## `godot --script` a script that names an autoload does not even compile.
##
## A check prints one line per expectation ("  ok   ..." / "  FAIL ...") and the
## runner ends with "failures: N". If run() dies on a script error, that line is
## never printed, which is how godot-checks tells a crash from a pass.

var failures := 0
var passes := 0


func run() -> void:
	push_error("override run() in %s" % get_script().resource_path)


## Record one expectation.
func expect(condition: bool, what: String) -> bool:
	if condition:
		passes += 1
		print("  ok   %s" % what)
	else:
		failures += 1
		print("  FAIL %s" % what)
	return condition


## expect(), showing both values when they differ.
func expect_eq(got: Variant, want: Variant, what: String) -> bool:
	var same: bool = typeof(got) == typeof(want) and got == want
	return expect(same, what if same else "%s (got %s, want %s)" % [what, var_to_str(got), var_to_str(want)])


## expect() for floats, within a tolerance.
func expect_near(got: float, want: float, what: String, tolerance := 0.0001) -> bool:
	var close := absf(got - want) <= tolerance
	return expect(close, what if close else "%s (got %s, want %s)" % [what, got, want])


## Wait this many process frames.
func frames(count := 1) -> void:
	for i in count:
		await get_tree().process_frame


## Wait this many seconds of game time.
func seconds(time: float) -> void:
	await get_tree().create_timer(time).timeout


## Add a scene under the check, wait for its _ready, and hand it back.
func spawn(path: String) -> Node:
	var node: Node = load(path).instantiate()
	add_child(node)
	await get_tree().process_frame
	return node
