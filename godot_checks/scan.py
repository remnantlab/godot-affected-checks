"""`godot-checks scan`: catch what breaks a Godot project without any tests.

Three steps, each one Result like a check run:

- import: `godot --import`, which loads the enabled editor plugins; Godot exits
  0 over a plugin that does not compile, so the log is read instead.
- compile: every script of the project's own (not addons/) loaded once with the
  game running, so autoload and class_name references resolve. `--check-only`
  is not used: it compiles without autoloads and fails sound scripts.
- smoke: every scene of the project's own run headless for a few frames, each
  in its own process, so errors in _ready() and the first _process() show up.
  Only what runs in those frames is seen: code behind input or a timer is not.
"""
from __future__ import annotations

import fnmatch
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import Config
from .runner import RUNNER, OK_LINE, FAIL_LINE, Case, Result, _judge, _run, import_project

# --warnings turns these into errors: each points at a likely bug, not style.
WARNINGS = ["unassigned_variable", "unassigned_variable_op_assign", "unreachable_code",
            "unreachable_pattern", "standalone_expression", "standalone_ternary",
            "incompatible_ternary", "unsafe_void_return", "assert_always_true",
            "assert_always_false", "missing_await", "confusable_local_usage",
            "confusable_capture_reassignment", "confusable_temporary_modification",
            "property_used_as_function", "constant_used_as_function",
            "function_used_as_property", "int_as_enum_without_cast"]


def own_files(cfg: Config, suffix: str) -> list[str]:
    """res:// paths of the project's own files: not addons/, not ignored."""
    found = []
    for p in sorted(cfg.root.rglob(f"*{suffix}")):
        rel = p.relative_to(cfg.root).as_posix()
        if rel.startswith("addons/") or any(fnmatch.fnmatch(rel, pat) for pat in cfg.ignore):
            continue
        found.append("res://" + rel)
    return found


def run_import(godot: str, cfg: Config) -> Result:
    start = time.time()
    out, code = import_project(godot, cfg)
    res = Result("import", "plain", took=time.time() - start)
    _judge(res, out, code, cfg, need_tally=False)
    return res


def run_compile(godot: str, cfg: Config, scripts: list[str]) -> Result:
    with tempfile.TemporaryDirectory() as tmp:
        listing = Path(tmp) / "scripts.txt"
        listing.write_text("\n".join(scripts), encoding="utf-8", newline="\n")
        cmd = [godot, "--headless", "--path", str(cfg.root), RUNNER, "--quit-after", str(cfg.quit_after),
               "--", "--compile", str(listing)]
        start = time.time()
        out, code = _run(cmd, cfg.root, cfg.timeout)
    res = Result(f"compile ({len(scripts)} scripts)", "plain", took=time.time() - start)
    res.cases = [Case(n.strip()) for n in OK_LINE.findall(out)] + \
                [Case(n.strip(), "FAIL") for n in FAIL_LINE.findall(out)]
    _judge(res, out, code, cfg, need_tally=True)
    return res


def run_smoke(godot: str, cfg: Config, scene: str, frames: int) -> Result:
    cmd = [godot, "--headless", "--path", str(cfg.root), RUNNER, "--quit-after", str(frames + 300),
           "--", "--smoke", scene, str(frames)]
    start = time.time()
    out, code = _run(cmd, cfg.root, cfg.timeout)
    res = Result(f"smoke {scene}", "plain", took=time.time() - start)
    _judge(res, out, code, cfg, need_tally=False)
    return res


class _Warnings:
    """A temporary override.cfg raising WARNINGS to errors for one scan."""

    def __init__(self, root: Path, on: bool):
        self.file, self.on = root / "override.cfg", on

    def __enter__(self):
        if self.on:
            if self.file.exists():
                raise SystemExit("--warnings writes a temporary override.cfg, and this project has one")
            self.file.write_text("[debug]\n\n" + "".join(f"gdscript/warnings/{w}=2\n" for w in WARNINGS),
                                 encoding="utf-8")
        return self

    def __exit__(self, *exc):
        if self.on:
            self.file.unlink(missing_ok=True)


def scan(godot: str, cfg: Config, frames: int = 10, warnings: bool = False,
         smoke: bool = True, on_result=None) -> list[Result]:
    results: list[Result] = []

    def done(r: Result) -> None:
        results.append(r)
        if on_result:
            on_result(r)

    with _Warnings(cfg.root, warnings):
        done(run_import(godot, cfg))
        scripts = own_files(cfg, ".gd")
        scenes = own_files(cfg, ".tscn") if smoke else []
        jobs = cfg.jobs or os.cpu_count() or 1
        with ThreadPoolExecutor(jobs) as pool:
            futures = []
            if scripts:
                futures.append(pool.submit(run_compile, godot, cfg, scripts))
            futures += [pool.submit(run_smoke, godot, cfg, s, frames) for s in scenes]
            for f in futures:
                done(f.result())
    return results
