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


## expect() against a saved copy of *value*: the first run saves it to
## snapshots/<check>/<name>.txt beside the check, later runs compare. A run with
## `godot-checks run --update-snapshots` saves over it. Under CI (the CI
## environment variable set) a missing snapshot fails instead of being saved.
func expect_snapshot(value: Variant, name: String) -> bool:
	var own: String = get_script().resource_path
	var dir := "%s/snapshots/%s" % [own.get_base_dir(), own.get_file().get_basename()]
	var file := "%s/%s.txt" % [dir, name.validate_filename()]
	var text := var_to_str(value)
	var update := OS.get_environment("GODOT_CHECKS_UPDATE_SNAPSHOTS") == "1"
	if update or not FileAccess.file_exists(file):
		if not update and OS.get_environment("CI") != "":
			return expect(false, "%s (no snapshot: run godot-checks run --update-snapshots, then commit it)" % name)
		DirAccess.make_dir_recursive_absolute(dir)
		var out := FileAccess.open(file, FileAccess.WRITE)
		if out == null:
			return expect(false, "%s (could not write %s)" % [name, file])
		out.store_string(text + "\n")
		out.close()
		return expect(true, "%s (snapshot saved: %s)" % [name, _line(text)])
	# git may check the snapshot out with CRLF line ends
	var want := FileAccess.get_file_as_string(file).replace("\r\n", "\n").trim_suffix("\n")
	if text == want:
		return expect(true, name)
	return expect(false, "%s (differs from its snapshot: got %s, want %s)" % [name, _line(text), _line(want)])


## Rows of a tab-separated file whose first line names the columns, as
## dictionaries. Cells that read as numbers or true/false come back as such.
## TSV rather than CSV: Godot imports every .csv as a translation. A range of
## cells copied from a spreadsheet pastes in as TSV.
func table(path: String) -> Array[Dictionary]:
	var rows: Array[Dictionary] = []
	var f := FileAccess.open(path, FileAccess.READ)
	if f == null:
		expect(false, "could not open table %s" % path)
		return rows
	var head := f.get_csv_line("\t")
	while not f.eof_reached():
		var cells := f.get_csv_line("\t")
		if cells.size() == 1 and cells[0].strip_edges() == "":
			continue
		var row := {}
		for i in head.size():
			row[head[i].strip_edges()] = _cell(cells[i] if i < cells.size() else "")
		rows.append(row)
	return rows


## A value on one short line, for ok/FAIL messages.
func _line(text: String) -> String:
	return " ".join(text.split("\n", false)).left(120)


func _cell(text: String) -> Variant:
	var t := text.strip_edges()
	if t.is_valid_int():
		return t.to_int()
	if t.is_valid_float():
		return t.to_float()
	if t == "true" or t == "false":
		return t == "true"
	return t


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
