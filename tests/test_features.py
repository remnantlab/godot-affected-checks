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
