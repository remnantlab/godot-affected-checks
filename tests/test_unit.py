"""Tests that need no Godot."""
import filecmp
from pathlib import Path

import pytest

from godot_checks import config, project, runner, select
from godot_checks.gdscript import parse
from godot_checks.graphify import extractor, install

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "example"


# --- parser -----------------------------------------------------------------

def test_parse_declarations_and_references():
    s = parse('class_name Foo\nextends "res://base.gd"\nsignal died\nconst MAX := 3\n'
              'enum State { A }\nconst B = preload("res://b.tscn")\n'
              'func go(t: Enemy) -> void:\n\tt.hit(MAX)\n\tvar e := Enemy.new()\n\te.hit(1)\n\tCombat.start()\n')
    assert s.class_name == "Foo" and s.extends == "res://base.gd"
    kinds = {(x.kind, x.name) for x in s.symbols}
    assert {("signal", "died"), ("const", "MAX"), ("enum", "State"), ("func", "go")} <= kinds
    assert "res://b.tscn" in s.paths
    calls = {(c.receiver, c.name, c.receiver_type) for c in s.calls}
    assert ("t", "hit", "Enemy") in calls          # typed parameter
    assert ("e", "hit", "Enemy") in calls          # := Enemy.new()
    assert ("Combat", "start", None) in calls
    assert not s.errors


def test_inner_class_members_are_scoped():
    s = parse("class Inner extends RefCounted:\n\tfunc f():\n\t\tpass\n")
    assert any(x.kind == "func" and x.name == "f" and x.scope == "Inner" for x in s.symbols)


def test_syntax_error_is_reported():
    assert parse("func (:\n").errors


# --- project graph ----------------------------------------------------------

def test_example_graph():
    p = project.load(EXAMPLE)
    assert p.autoloads == {"Score": "res://scripts/score.gd"}
    assert p.classes["Enemy"] == "res://scripts/enemy.gd"
    assert "res://scripts/score.gd" in p.uses["res://scripts/enemy.gd"]          # by autoload name
    assert "res://scripts/enemy.gd" in p.uses["res://scripts/player.gd"]         # by class_name
    assert "res://data/items.json" in p.uses["res://scripts/items.gd"]           # by literal path
    assert "res://scripts/player.gd" in p.uses["res://scenes/main.tscn"]         # ext_resource
    assert p.scene_scripts["res://scenes/main.tscn"] == "res://scripts/player.gd"


def test_affected_walks_backwards_through_everything():
    p = project.load(EXAMPLE)
    hit, why = p.affected(["res://data/items.json"])
    assert not why
    assert {"res://scripts/items.gd", "res://scripts/player.gd", "res://scenes/main.tscn",
            "res://checks/check_player.gd"} <= hit
    assert "res://checks/check_weather.gd" not in hit


def test_affected_gives_up_safely():
    p = project.load(EXAMPLE)
    assert p.affected(["res://project.godot"])[1]
    assert p.affected(["res://data/unnamed.json"])[1]     # read some way the graph cannot see


def write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        f = root / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return root


def test_uid_autoload_scene_autoload_and_connections(tmp_path):
    root = write(tmp_path, {
        "project.godot": '[autoload]\nBus="*uid://abc123"\nHud="*res://ui/hud.tscn"\n',
        "bus.gd": "extends Node\nfunc ping():\n\tpass\n",
        "bus.gd.uid": "uid://abc123\n",
        "ui/hud.gd": "extends Control\nfunc _on_ok():\n\tBus.ping()\n",
        "ui/hud.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="hud.gd" id="1"]\n'
                       '[node name="Hud" type="Control"]\nscript = ExtResource("1")\n'
                       '[node name="Ok" type="Button" parent="."]\n'
                       '[connection signal="pressed" from="Ok" to="." method="_on_ok"]\n',
    })
    p = project.load(root)
    assert p.autoloads["Bus"] == "res://bus.gd"
    assert p.autoloads["Hud"] == "res://ui/hud.gd"            # the scene's root script
    assert "res://ui/hud.gd" in p.uses["res://ui/hud.tscn"]   # relative ext_resource path
    assert p.connections["res://ui/hud.tscn"][0].method == "_on_ok"
    assert "res://bus.gd" in p.uses["res://ui/hud.gd"]


def test_parse_error_falls_back_to_every_name(tmp_path):
    root = write(tmp_path, {
        "project.godot": "",
        "a.gd": "class_name Thing\nextends Node\n",
        "b.gd": "extends Node\nfunc f():\n\tvar x = Thing.new( if\n",
    })
    p = project.load(root)
    assert p.scripts["res://b.gd"].errors
    assert "res://a.gd" in p.uses["res://b.gd"]


# --- selection --------------------------------------------------------------

def test_discover_and_by_name():
    cfg = config.load(EXAMPLE)
    p = project.load(EXAMPLE, cfg.ignore)
    suite = select.discover(cfg, p)
    assert "res://checks/check_enemy.gd" in suite.plain
    for name in ("enemy", "check_enemy", "check_enemy.gd", "res://checks/check_enemy.gd"):
        assert select.by_name(suite, [name]).all() == ["res://checks/check_enemy.gd"]
    with pytest.raises(SystemExit):
        select.by_name(suite, ["nope"])


def test_why_chain():
    p = project.load(EXAMPLE)
    chain = select.why(p, "res://checks/check_player.gd", "res://data/items.json")
    assert chain[0] == "res://checks/check_player.gd" and chain[-1] == "res://data/items.json"
    assert select.why(p, "res://checks/check_weather.gd", "res://data/items.json") is None


def test_unknown_setting_is_an_error(tmp_path):
    write(tmp_path, {"project.godot": "", "godot-checks.toml": "jobz = 3\n"})
    with pytest.raises(SystemExit):
        config.load(tmp_path)


def test_pyproject_settings(tmp_path):
    write(tmp_path, {"project.godot": "", "pyproject.toml": '[tool.godot-checks]\ntimeout = 9\n'})
    assert config.load(tmp_path).timeout == 9


# --- judging output -----------------------------------------------------------

def judge(out, code=0, strict=False, tally=True):
    res = runner.Result("x", "plain")
    runner._judge(res, out, code, config.Config(root=Path("."), strict=strict), tally)
    return res


def test_zero_failures_with_a_script_error_is_a_failure():
    assert not judge("  ok   a\nSCRIPT ERROR: Invalid call\nfailures: 0\n").ok


def test_missing_tally_is_a_failure():
    assert "never printed its failures line" in judge("  ok   a\n").why


def test_timeout_and_exit_code():
    assert not judge("failures: 0\n", code=None).ok
    assert not judge("failures: 0\n", code=1).ok
    assert judge("failures: 0\n").ok


def test_strict_adds_engine_errors_and_leaks():
    out = "failures: 0\nWARNING: ObjectDB instances leaked at exit\n"
    assert judge(out).ok and not judge(out, strict=True).ok


def test_junit_written(tmp_path):
    ok = runner.Result("a", "plain", cases=[runner.Case("one")])
    bad = runner.Result("b", "plain", why=["1 script error(s)"], output="SCRIPT ERROR: boom")
    runner.write_junit([ok, bad], tmp_path / "r.xml")
    text = (tmp_path / "r.xml").read_text(encoding="utf-8")
    assert 'name="one"' in text and "<error" in text and "boom" in text


# --- graphify -----------------------------------------------------------------

def test_graphify_extractor_resolves_calls():
    g = extractor.extract_gdscript(EXAMPLE / "scripts/player.gd")
    labels = {n["id"]: n["label"] for n in g["nodes"]}
    calls = [(labels.get(e["source"]), e["target"]) for e in g["edges"] if e["relation"] == "calls"]
    assert any(src == "attack()" and tgt.endswith("enemy_hit") for src, tgt in calls)
    assert any(e["relation"] == "imports" for e in g["edges"])


def test_graphify_patch_text():
    extract = ('from graphify.extractors.go import _X, extract_go  # noqa\n'
               'LANG = {\n    ".go": "go",\n}\nDISPATCH = {\n    ".go": extract_go,\n}\n')
    out = install.patch_extract(extract)
    assert '".gd": "gdscript"' in out and '".gd": extract_gdscript' in out
    assert install.patch_extract(out) == out                       # idempotent
    assert install.patch_detect("X = {'.py', '.go'}") == "X = {'.py', '.go', '.gd'}"
    assert install.patch_extract("nothing here") is None


# --- packaging ----------------------------------------------------------------

def test_example_addon_is_the_shipped_addon():
    def files(d):   # Godot writes .uid files next to scripts it imports; those may differ
        return sorted(p.name for p in d.iterdir() if p.suffix != ".uid")
    a, b = ROOT / "godot_checks/addon", EXAMPLE / "addons/godot_checks"
    assert files(a) == files(b)
    assert all(filecmp.cmp(a / n, b / n, shallow=False) for n in files(a))


# --- review fixes ---------------------------------------------------------------

def test_docs_and_ignored_files_do_not_force_a_full_run():
    p = project.load(EXAMPLE)
    assert not p.affected(["res://README.md"])[1]
    assert not p.affected(["res://addons/gut/gut.gd"])[1]
    assert p.affected(["res://data/new.json"])[1]


def test_strict_leaves_framework_error_lines_to_the_framework():
    out = "ERROR: expected by assert_push_error\n"
    res = runner.Result("GUT", "gut")
    runner._judge(res, out, 0, config.Config(root=Path("."), strict=True), False)
    assert res.ok
    assert not judge("failures: 0\n" + out, strict=True).ok


def test_changed_files_in_a_subfolder_repo(tmp_path):
    import subprocess
    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)
    game = write(tmp_path / "game", {"project.godot": "", "a.gd": "extends Node\n"})
    git("init", "-q"); git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    write(game, {"new.gd": "extends Node\n"})                     # untracked
    git("mv", "game/a.gd", "game/b.gd")                           # renamed
    got = {p.name for p in select.changed_files(game, None)}
    assert {"new.gd", "a.gd", "b.gd"} <= got


def test_changed_files_with_names_that_are_not_ascii(tmp_path):
    import subprocess
    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp_path, check=True,
                       capture_output=True)
    names = ["몬스터.gd", "café.gd", "a b.gd"]
    root = write(tmp_path, {"project.godot": "", **{n: "extends Node\n" for n in names},
                            "checks/check_m.gd": 'extends GodotCheck\nconst M = preload("res://몬스터.gd")\n'})
    git("init", "-q"); git("add", "-A"); git("commit", "-qm", "x")
    write(root, {n: "extends Node2D\n" for n in names} | {"새것.gd": "extends Node\n"})
    assert {p.name for p in select.changed_files(root, None)} == {*names, "새것.gd"}            # uncommitted
    hit, why = project.load(root).affected(["res://몬스터.gd"])
    assert not why and "res://checks/check_m.gd" in hit
    git("add", "-A"); git("commit", "-qm", "y")
    assert {p.name for p in select.changed_files(root, "HEAD~1")} == {*names, "새것.gd"}        # since a commit


def test_a_changed_name_that_is_not_utf8(tmp_path, monkeypatch):
    import subprocess
    import sys
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda a, **k: real(
        [sys.executable, "-c", "import sys; sys.stdout.buffer.write(bytes([99, 233, 46, 103, 100, 0]))"], **k))
    assert select._git(tmp_path, "diff") == ["c\udce9.gd"]      # os.fsdecode's spelling, as the file scan has it


def test_import_settings_count_as_a_change_to_the_asset(tmp_path):
    root = write(tmp_path, {
        "project.godot": "",
        "icon.png": "x",
        "hud.gd": 'extends Control\nconst ICON = preload("res://icon.png")\n',
        "checks/check_hud.gd": 'extends GodotCheck\nconst H = preload("res://hud.gd")\n',
    })
    hit, why = project.load(root).affected(["res://icon.png.import"])
    assert not why and "res://checks/check_hud.gd" in hit
