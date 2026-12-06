"""End to end against a real Godot: break the example project and see it caught.

Skipped unless GODOT names a Godot 4 binary. GUT and gdUnit4 cases also need
example/addons/gut and example/addons/gdUnit4 (CI downloads them).
"""
import os
import shutil
from pathlib import Path

import pytest

from godot_checks.cli import main

EXAMPLE = Path(__file__).parent.parent / "example"
pytestmark = pytest.mark.skipif(not os.environ.get("GODOT"), reason="GODOT not set")


@pytest.fixture
def proj(tmp_path):
    dst = tmp_path / "example"
    shutil.copytree(EXAMPLE, dst, ignore=shutil.ignore_patterns(".godot", "reports"))
    return dst


def run(proj, *args):
    return main(["-C", str(proj), "run", "-j", "2", *args])


def test_clean_example_passes(proj):
    assert run(proj) == 0


def test_runtime_error_fails_even_when_the_check_says_zero(proj, capsys):
    # A method that does not exist, called on a path the check takes: Godot
    # logs SCRIPT ERROR, stops hit(), and would carry on to "failures: 0".
    enemy = proj / "scripts/enemy.gd"
    enemy.write_text(enemy.read_text().replace("hp -= damage", "hp -= damage\n\tself.no_such_method()"))
    assert run(proj, "enemy") == 1
    assert "script error" in capsys.readouterr().out


def test_failed_expectation_fails(proj, capsys):
    p = proj / "data/items.json"
    p.write_text('{"sword": 0}\n')          # player check needs the sword's +2
    assert run(proj, "player") == 1
    assert "FAIL" in capsys.readouterr().out


def test_affected_runs_only_what_reaches_the_change(proj, capsys):
    main(["-C", str(proj), "run", "--affected", "--dry-run", "--files", str(proj / "scripts/weather.gd")])
    out = capsys.readouterr().out
    assert "check_weather.gd" in out and "check_enemy.gd" not in out


def test_strict_catches_a_leak(proj, capsys):
    check = proj / "checks/check_weather.gd"
    check.write_text(check.read_text().replace("add_child(w)", "pass"))   # never freed
    assert run(proj, "weather") == 0
    assert run(proj, "weather", "--strict") == 1


@pytest.mark.skipif(not (EXAMPLE / "addons/gut").is_dir(), reason="no GUT")
def test_gut_failure_is_caught(proj):
    t = proj / "test/test_items.gd"
    t.write_text(t.read_text().replace('bonus("sword"), 2', 'bonus("sword"), 3'))
    assert run(proj, "items") == 1


@pytest.mark.skipif(not (EXAMPLE / "addons/gdUnit4").is_dir(), reason="no gdUnit4")
def test_gdunit_failure_is_caught(proj):
    t = proj / "test/score_test.gd"
    t.write_text(t.read_text().replace("is_equal(7)", "is_equal(8)"))
    assert run(proj, "score") == 1


def test_junit_report(proj):
    out = proj / "reports/junit.xml"
    assert run(proj, "--junit", str(out)) == 0
    text = out.read_text(encoding="utf-8")
    assert "<testsuites" in text and "check_enemy.gd" in text


def scan(proj, *args):
    return main(["-C", str(proj), "scan", "-j", "2", *args])


def test_scan_passes_a_clean_project(proj):
    assert scan(proj) == 0


def test_scan_catches_a_script_no_check_runs(proj, capsys):
    (proj / "scripts/orphan.gd").write_text("extends Node\nfunc f() -> int:\n\treturn missing_call()\n")
    assert scan(proj, "--no-smoke") == 1
    assert "FAIL res://scripts/orphan.gd" in capsys.readouterr().out


def test_scan_smoke_catches_an_error_in_ready(proj, capsys):
    (proj / "scripts/bad_ready.gd").write_text(
        'extends Node\nfunc _ready() -> void:\n\tget_node("Missing").queue_free()\n')
    (proj / "scenes/bad_ready.tscn").write_text(
        '[gd_scene load_steps=2 format=3]\n\n[ext_resource type="Script" path="res://scripts/bad_ready.gd" id="1"]'
        '\n\n[node name="B" type="Node"]\nscript = ExtResource("1")\n')
    assert scan(proj) == 1
    assert "FAIL smoke res://scenes/bad_ready.tscn" in capsys.readouterr().out


def test_scan_warnings_option(proj):
    (proj / "scripts/sloppy.gd").write_text("extends Node\nfunc f() -> int:\n\tvar x: int\n\tx += 1\n\treturn x\n")
    assert scan(proj, "--no-smoke") == 0
    assert scan(proj, "--no-smoke", "--warnings") == 1
    assert not (proj / "override.cfg").exists()


def test_table_row_and_snapshot_mismatch_fail(proj, capsys):
    hits = proj / "checks/enemy_hits.tsv"
    hits.write_text(hits.read_text().replace("3\ttrue", "3\tfalse"))
    assert run(proj, "enemy") == 1
    assert "a hit of 3 kills: false" in capsys.readouterr().out
    hits.write_text(hits.read_text().replace("3\tfalse", "3\ttrue"))
    snap = proj / "checks/snapshots/check_enemy/fresh_enemy.txt"
    snap.write_text(snap.read_text().replace('"hp": 3', '"hp": 4'))
    assert run(proj, "enemy") == 1
    assert run(proj, "enemy", "--update-snapshots") == 0
    assert '"hp": 3' in snap.read_text()
