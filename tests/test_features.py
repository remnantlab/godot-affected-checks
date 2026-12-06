"""untested, shard, cache, C#, MCP tools."""
import shutil
from pathlib import Path

from godot_checks import config, project, select

EXAMPLE = Path(__file__).parent.parent / "example"


def write(root, files):
    for name, text in files.items():
        f = root / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return root


def test_untested_lists_unreached_scripts(tmp_path):
    root = write(tmp_path, {"project.godot": "", "used.gd": "extends Node\n", "lonely.gd": "extends Node\n",
                            "checks/check_a.gd": 'extends Node\nconst U = preload("res://used.gd")\n'})
    cfg = config.load(root)
    p = project.load(root, cfg.ignore)
    assert select.untested(p, select.discover(cfg, p)) == ["res://lonely.gd"]


def test_shards_split_everything_once():
    cfg = config.load(EXAMPLE)
    p = project.load(EXAMPLE, cfg.ignore)
    suite = select.discover(cfg, p)
    parts = [select.shard(suite, i, 3).all() for i in (1, 2, 3)]
    assert sorted(x for part in parts for x in part) == sorted(suite.all())
    assert sum(len(x) for x in parts) == len(suite.all())


def test_cache_is_used_and_refreshed(tmp_path):
    root = write(tmp_path, {"project.godot": "", "a.gd": "class_name A\nextends Node\n"})
    (root / ".godot").mkdir()
    project.load(root)
    assert (root / project.CACHE).is_file()
    assert project.load(root).classes == {"A": "res://a.gd"}
    write(root, {"a.gd": "class_name B\nextends Node\n"})
    import os
    os.utime(root / "a.gd", ns=(1, 1))                  # a different stamp
    assert project.load(root).classes == {"B": "res://a.gd"}


def test_no_cache_without_godot_folder(tmp_path):
    root = write(tmp_path, {"project.godot": "", "a.gd": "extends Node\n"})
    project.load(root)
    assert not (root / ".godot").exists()


def test_csharp_edges(tmp_path):
    root = write(tmp_path, {
        "project.godot": "",
        "Enemy.cs": "public partial class Enemy : Node { public int Hp = 3; }\n",
        "Player.cs": '// uses Ghost in a comment only\npublic partial class Player : Node {\n'
                     '  Enemy target; PackedScene s = GD.Load<PackedScene>("res://hud.tscn"); }\n',
        "hud.tscn": "[gd_scene format=3]\n",
        "checks/check_player.gd": 'extends Node\nconst P = preload("res://Player.cs")\n',
    })
    p = project.load(root)
    assert {"res://Enemy.cs", "res://hud.tscn"} <= p.uses["res://Player.cs"]
    hit, why = p.affected(["res://Enemy.cs"])
    assert not why and "res://checks/check_player.gd" in hit


def test_mcp_tools_return_cli_text():
    from godot_checks import mcp_server
    assert "uses res://data/items.json" in mcp_server.why("checks/check_player.gd", "data/items.json",
                                                         project=str(EXAMPLE))
    assert "(exit 1)" in mcp_server.why("checks/check_weather.gd", "data/items.json", project=str(EXAMPLE))
    assert "scripts are reached" in mcp_server.untested(project=str(EXAMPLE))


def test_blind_spots_name_computed_loads(tmp_path):
    from godot_checks import gdscript
    s = gdscript.parse('const P = "res://a.tscn"\nfunc f(n):\n\tload("res://x/%s.tscn" % n)\n'
                       '\tload(P)\n\tload("res://ok.tscn")\n\tget_tree().change_scene_to_file(n)\n'
                       '\tFileAccess.open(n, FileAccess.READ)\n\tload(Paths.ENEMY)\n')
    assert [line for line, _ in s.dynamic] == [3, 6, 7]
    root = write(tmp_path, {"project.godot": "", "spawner.gd": "func f(n):\n\tload(n)\n",
                            "calm.gd": "extends Node\n",
                            "checks/check_a.gd": 'extends Node\nconst S = preload("res://spawner.gd")\n',
                            "checks/check_b.gd": 'extends Node\nconst C = preload("res://calm.gd")\n'})
    p = project.load(root)
    assert select.blind_spots(p) == [("res://spawner.gd", 2, "load(n)")]
    assert select.blind_spots(p, "res://checks/check_a.gd") == [("res://spawner.gd", 2, "load(n)")]
    assert select.blind_spots(p, "res://checks/check_b.gd") == []


def test_failed_first_remembers_and_forgets(tmp_path):
    from godot_checks import cli, runner
    cfg = config.load(write(tmp_path, {"project.godot": ""}))
    a, b = runner.Result("res://a.gd", "plain", why=["exit 1"]), runner.Result("res://b.gd", "plain")
    gut = runner.Result("GUT (2 scripts)", "gut", why=["1 failed"])
    cli._save_failed(cfg, [a, b, gut])
    assert cli._last_failed(cfg) == {"res://a.gd", "gut"}
    cli._save_failed(cfg, [runner.Result("res://a.gd", "plain")])   # a passes; gut did not run
    assert cli._last_failed(cfg) == {"gut"}


def test_step_summary_puts_failures_first():
    from godot_checks import cli, runner
    ok = runner.Result("res://ok.gd", "plain", took=0.5)
    bad = runner.Result("res://a|b.gd", "plain", why=["exit 1"], took=1.0)
    md = cli._summary([ok, bad], ["res://x.gd"], [])
    rows = [l for l in md.splitlines() if l.startswith("| ✅") or l.startswith("| ❌")]
    assert rows[0].startswith("| ❌") and r"a\|b.gd" in rows[0]
    assert "1 of 2 runs passed" in md and "1 changed file(s); ran only what they reach" in md


def test_shards_balance_by_time():
    c = lambda x: f"res://checks/check_{x}.gd"
    suite = select.Suite(plain=[c(x) for x in "abcdef"])
    # a and c are slow; by count they would share a slice (a+c+e = 120 s against 30 s).
    times = {c("a"): 60, c("c"): 50, c("b"): 10, c("d"): 10, c("e"): 10}   # f is new: the median
    parts = [select.shard(suite, i, 2, times).all() for i in (1, 2)]
    assert sorted(parts[0] + parts[1]) == sorted(suite.all())
    assert [sum(times.get(p, 10) for p in part) for part in parts] == [80, 70]
    assert c("a") in parts[0] and c("c") in parts[1]
    one_long = {c("a"): 100, **{c(x): 1 for x in "bcdef"}}
    assert select.shard(suite, 1, 2, one_long).all() == [c("a")]


def test_timings_file_round_trip(tmp_path):
    from godot_checks import cli, runner
    f = tmp_path / "timings.json"
    f.write_text('{"res://old.gd": 3}', encoding="utf-8")
    suite = select.Suite(plain=["res://a.gd"], gut=["res://test/t1.gd", "res://test/t2.gd"])
    cli._save_times(f, [runner.Result("res://a.gd", "plain", took=1.5),
                        runner.Result("GUT (2 scripts)", "gut", took=4.0)], suite)
    assert cli._read_times(str(f)) == {"res://old.gd": 3, "res://a.gd": 1.5,
                                       "res://test/t1.gd": 2.0, "res://test/t2.gd": 2.0}
    f.write_text("not json", encoding="utf-8")
    assert cli._read_times(str(f)) == {}


def test_scan_looks_at_own_files_only(tmp_path):
    from godot_checks import scan
    root = write(tmp_path, {"project.godot": "", "a.gd": "", "sub/b.gd": "", "addons/x/c.gd": "",
                            "skip/d.gd": "", "s.tscn": ""})
    cfg = config.Config(root=root, ignore=["skip/*"])
    assert scan.own_files(cfg, ".gd") == ["res://a.gd", "res://sub/b.gd"]
    assert scan.own_files(cfg, ".tscn") == ["res://s.tscn"]


def test_warnings_override_is_temporary_and_never_clobbers(tmp_path):
    import pytest
    from godot_checks import scan
    with scan._Warnings(tmp_path, True):
        assert "unassigned_variable=2" in (tmp_path / "override.cfg").read_text()
    assert not (tmp_path / "override.cfg").exists()
    (tmp_path / "override.cfg").write_text("mine")
    with pytest.raises(SystemExit):
        with scan._Warnings(tmp_path, True):
            pass
    assert (tmp_path / "override.cfg").read_text() == "mine"


def test_a_changed_snapshot_reaches_its_check(tmp_path):
    root = write(tmp_path, {"project.godot": "", "checks/check_a.gd": "extends Node\n",
                            "checks/snapshots/check_a/x.txt": "1\n"})
    reached, reasons = project.load(root, cache=False).affected(["res://checks/snapshots/check_a/x.txt"])
    assert "res://checks/check_a.gd" in reached and not reasons


def test_mcp_scan_tool_exists():
    from godot_checks import mcp_server
    assert callable(mcp_server.scan)
