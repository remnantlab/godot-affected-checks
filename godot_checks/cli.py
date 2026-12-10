"""godot-checks: run a Godot project's checks, or only the ones a change reaches."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import config as config_mod
from . import godot as godot_mod
from . import project as project_mod
from . import runner, select


def _setup(args) -> tuple[config_mod.Config, project_mod.Project]:
    root = config_mod.find_root(Path(args.project))
    cfg = config_mod.load(root)
    if getattr(args, "strict", False):
        cfg.strict = True
    if getattr(args, "jobs", None):
        cfg.jobs = args.jobs
    return cfg, project_mod.load(root, cfg.ignore)


def _arg_path(arg: str, root: Path) -> Path:
    """A path argument: as given if it exists from here, else inside the project."""
    p = Path(arg)
    return p.resolve() if p.exists() or p.is_absolute() else (root / p).resolve()


def _res(arg: str, proj) -> str:
    return arg if arg.startswith("res://") else proj.res(_arg_path(arg, proj.root))


def _changed(args, cfg, proj) -> list[str]:
    if args.files:
        return [_res(f, proj) for f in args.files]
    return [proj.res(p) for p in select.changed_files(cfg.root, args.base)]


def _affected(args, cfg, proj, suite: select.Suite) -> tuple[select.Suite, list[str], list[str]]:
    changed = _changed(args, cfg, proj)
    reached, reasons = proj.affected(changed)
    if reasons:
        return suite, changed, reasons
    return suite.keep(reached), changed, []


def cmd_run(args) -> int:
    if args.watch:
        return watch(args)
    cfg, proj = _setup(args)
    suite = select.discover(cfg, proj)
    if args.names:
        suite = select.by_name(suite, args.names)
    changed, reasons = [], []
    if args.affected:
        suite, changed, reasons = _affected(args, cfg, proj, suite)
        print(f"{len(changed)} changed file(s)")
        for r in reasons:
            print(f"  running everything: {r}")
    if args.shard:
        try:
            i, n = (int(x) for x in args.shard.split("/"))
        except ValueError:
            raise SystemExit(f"--shard wants N/M, got {args.shard}")
        suite = select.shard(suite, i, n, _read_times(args.timings) if args.timings else None)
    if not suite.all():
        print("nothing to run")
        return 0
    if args.dry_run:
        for p in suite.all():
            print(p)
        return 0
    godot = godot_mod.find(cfg.godot)
    if args.update_snapshots:
        os.environ["GODOT_CHECKS_UPDATE_SNAPSHOTS"] = "1"     # read by GodotCheck.expect_snapshot
    first = _last_failed(cfg) if args.failed_first else set()
    results = runner.run_all(godot, cfg, suite.plain, suite.gut, suite.gdunit,
                             on_result=lambda r: _show(r, cfg), first=first)
    if args.junit:
        runner.write_junit(results, Path(args.junit))
    _save_failed(cfg, results)
    if args.timings:
        _save_times(Path(args.timings), results, suite)
    return _finish(results, changed if args.affected else None, reasons if args.affected else [])


def _show(r: runner.Result, cfg) -> None:
    passed = sum(1 for c in r.cases if not c.failure)
    print(f"{'ok  ' if r.ok else 'FAIL'} {r.name:<40} {passed:4d} ok  {r.took:6.1f}s  {'; '.join(r.why)}",
          flush=True)
    if not r.ok:
        shown = [l for l in r.output.splitlines()
                 if runner.ERRORS.search(l) or runner.FAIL_LINE.search(l)
                 or (cfg.strict and runner.STRICT.search(l))]
        shown += [f"{c.name}: {c.failure}" for c in r.cases if c.failure and c.failure != "FAIL"]
        for line in (shown or r.output.splitlines()[-8:])[:30]:
            print(f"       {line.strip()[:160]}")


def _finish(results: list[runner.Result], changed: list[str] | None, reasons: list[str]) -> int:
    bad = sum(1 for r in results if not r.ok)
    print(f"\n{len(results) - bad} of {len(results)} runs passed")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8", errors="replace") as f:
            f.write(_summary(results, changed, reasons))
    return 1 if bad else 0


def cmd_scan(args) -> int:
    from . import scan
    cfg, _ = _setup(args)
    godot = godot_mod.find(cfg.godot)
    results = scan.scan(godot, cfg, frames=args.frames, warnings=args.warnings, smoke=not args.no_smoke,
                        on_result=lambda r: _show(r, cfg))
    if args.junit:
        runner.write_junit(results, Path(args.junit))
    return _finish(results, None, [])


LAST = ".godot/godot-checks-last.json"


def _key(r: runner.Result) -> str:
    return r.name if r.kind == "plain" else r.kind


def _last_failed(cfg) -> set[str]:
    try:
        return set(json.loads((cfg.root / LAST).read_text(encoding="utf-8"))["failed"])
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def _save_failed(cfg, results: list[runner.Result]) -> None:
    """Keep what failed; what passed now drops out, what did not run stays as it was."""
    ran = {_key(r) for r in results}
    failed = (_last_failed(cfg) - ran) | {_key(r) for r in results if not r.ok}
    try:
        (cfg.root / LAST).parent.mkdir(exist_ok=True)
        (cfg.root / LAST).write_text(json.dumps({"failed": sorted(failed)}, indent=1), encoding="utf-8")
    except OSError:
        pass


def _read_times(path: str) -> dict[str, float]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: float(v) for k, v in data.items() if isinstance(v, (int, float))} if isinstance(data, dict) else {}


def _save_times(path: Path, results: list[runner.Result], suite: select.Suite) -> None:
    """Seconds per check file, merged into *path*. A GUT or gdUnit4 run is one process
    for many files, so its time is shared out evenly among them."""
    times = _read_times(str(path))
    for r in results:
        files = [r.name] if r.kind == "plain" else getattr(suite, r.kind)
        for f in files:
            times[f] = round(r.took / len(files), 2)
    path.write_text(json.dumps(dict(sorted(times.items())), indent=1) + "\n", encoding="utf-8")


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _summary(results: list[runner.Result], changed: list[str] | None, reasons: list[str]) -> str:
    """Markdown for the GitHub Actions run page."""
    bad = sum(1 for r in results if not r.ok)
    out = [f"### godot-checks: {len(results) - bad} of {len(results)} runs passed\n"]
    if changed is not None:
        out.append(f"{len(changed)} changed file(s)" +
                   (f"; ran everything because {_cell('; '.join(reasons))}" if reasons else
                    "; ran only what they reach") + "\n")
    out += ["| | run | passed | time | why |", "|---|---|---:|---:|---|"]
    for r in sorted(results, key=lambda r: r.ok):
        passed = sum(1 for c in r.cases if not c.failure)
        out.append(f"| {'✅' if r.ok else '❌'} | `{_cell(r.name)}` | {passed} | {r.took:.1f}s "
                   f"| {_cell('; '.join(r.why))} |")
    return "\n".join(out) + "\n\n"


def _snapshot(cfg) -> dict[str, int]:
    out = {}
    for p in cfg.root.rglob("*"):
        rel = p.relative_to(cfg.root).as_posix()
        if rel.startswith(".") or "/." in rel or project_mod._ignored(rel, cfg.ignore) or not p.is_file():
            continue
        try:
            out[rel] = p.stat().st_mtime_ns
        except OSError:
            pass
    return out


def watch(args) -> int:
    """Re-run what each save reaches, until Ctrl+C."""
    import time
    root = config_mod.find_root(Path(args.project))
    cfg = config_mod.load(root)
    before = _snapshot(cfg)
    print(f"watching {root} (Ctrl+C stops)", flush=True)
    try:
        while True:
            time.sleep(args.interval)
            now = _snapshot(cfg)
            changed = sorted(k for k in now.keys() | before.keys() if now.get(k) != before.get(k))
            before = now
            if not changed:
                continue
            time.sleep(0.3)          # let an editor finish writing
            before = _snapshot(cfg)
            print(f"\n-- {', '.join(changed[:5])}{' ...' if len(changed) > 5 else ''}", flush=True)
            sub = argparse.Namespace(**{**vars(args), "watch": False, "affected": True,
                                        "files": [str(root / c) for c in changed], "base": None})
            try:
                cmd_run(sub)
            except SystemExit as e:  # a bad edit (no checks named, import failed) keeps watching
                print(e, flush=True)
    except KeyboardInterrupt:
        return 0


def cmd_untested(args) -> int:
    cfg, proj = _setup(args)
    suite = select.discover(cfg, proj)
    left = select.untested(proj, suite)
    for s in left:
        print(s)
    print(f"{len(left)} of {len(proj.scripts)} scripts are reached by no check or test")
    return 0


def cmd_affected(args) -> int:
    cfg, proj = _setup(args)
    suite = select.discover(cfg, proj)
    picked, changed, reasons = _affected(args, cfg, proj, suite)
    for c in changed:
        print(f"changed  {c}")
    for r in reasons:
        print(f"ALL      {r}")
    for p in picked.all():
        print(f"run      {p}")
    print(f"{len(picked.all())} of {len(suite.all())} checks")
    return 0


def cmd_why(args) -> int:
    cfg, proj = _setup(args)
    check, target = _res(args.check, proj), _res(args.changed, proj)
    chain = select.why(proj, check, target)
    if chain is None:
        print(f"{check} does not reach {target}")
        blind = select.blind_spots(proj, check)
        if blind:
            print("  but it loads by computed paths the graph cannot follow; one may lead there:")
            _print_blind(blind)
        return 1
    print("\n  uses ".join(chain))
    return 0


def _print_blind(blind: list[tuple[str, int, str]], limit: int = 20) -> None:
    for script, line, call in blind[:limit]:
        print(f"    {script}:{line}  {call}")
    if len(blind) > limit:
        print(f"    ... {len(blind) - limit} more")


def cmd_graph(args) -> int:
    cfg, proj = _setup(args)
    if args.json:
        json.dump({k: sorted(v) for k, v in sorted(proj.uses.items())}, sys.stdout, indent=1)
        print()
    else:
        for k, v in sorted(proj.uses.items()):
            print(k)
            for t in sorted(v):
                print(f"    {t}")
    return 0


def cmd_init(args) -> int:
    """Copy the GodotCheck addon into the project (addons/godot_checks)."""
    import shutil
    root = config_mod.find_root(Path(args.project))
    src = Path(__file__).parent / "addon"
    dst = root / "addons" / "godot_checks"
    files = sorted(p for p in src.iterdir() if p.suffix in (".gd", ".tscn"))
    stale = [p.name for p in files if (dst / p.name).exists()
             and (dst / p.name).read_bytes() != p.read_bytes()]
    if stale and not args.force:
        print(f"{dst} has local changes in {', '.join(stale)}; --force overwrites them")
        return 1
    dst.mkdir(parents=True, exist_ok=True)
    for p in files:
        shutil.copyfile(p, dst / p.name)
    print(f"copied {len(files)} files to {dst}")
    if not (root / "checks").exists():
        (root / "checks").mkdir()
        (root / "checks" / "check_example.gd").write_text(
            'extends GodotCheck\n\n\nfunc run() -> void:\n\texpect(1 + 1 == 2, "arithmetic works")\n',
            encoding="utf-8")
        print("wrote checks/check_example.gd")
    return 0


def cmd_doctor(args) -> int:
    cfg, proj = _setup(args)
    suite = select.discover(cfg, proj)
    try:
        g = godot_mod.find(cfg.godot)
        print(f"godot     {g}  ({godot_mod.version(g)})")
    except SystemExit as e:
        print(f"godot     {e}")
    print(f"project   {cfg.root}")
    print(f"scripts   {len(proj.scripts)}  (parse errors in {sum(s.errors for s in proj.scripts.values())})")
    print(f"autoloads {', '.join(proj.autoloads) or '-'}")
    print(f"checks    {len(suite.plain)} plain, {len(suite.gut)} GUT, {len(suite.gdunit)} gdUnit4")
    blind = select.blind_spots(proj)
    print(f"blind     {len(blind)} load(s) by computed path; --affected cannot follow these")
    _print_blind(blind, 10)
    shipped = Path(__file__).parent / "addon"
    local = cfg.root / "addons" / "godot_checks"
    if not local.is_dir():
        print("addon     not installed (godot-checks init)")
    elif any((local / p.name).exists() and (local / p.name).read_bytes() != p.read_bytes()
             for p in shipped.iterdir() if p.suffix in (".gd", ".tscn")):
        print("addon     differs from this version (godot-checks init --force to update)")
    else:
        print("addon     up to date")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):     # not when captured (the MCP server)
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="godot-checks", description=__doc__)
    ap.add_argument("-C", "--project", default=".", help="the Godot project (default: here)")
    from . import __version__
    ap.add_argument("--version", action="version", version=f"godot-checks {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def change_opts(p):
        p.add_argument("--base", help="also count commits since this ref (e.g. origin/main)")
        p.add_argument("--files", nargs="+", help="treat these files as the change instead of git")

    r = sub.add_parser("run", help="run checks")
    r.add_argument("names", nargs="*", help="only these (combat -> check_combat.gd, test_combat.gd)")
    r.add_argument("--affected", action="store_true", help="only what the change reaches")
    change_opts(r)
    r.add_argument("-j", "--jobs", type=int)
    r.add_argument("--strict", action="store_true", help="also fail on engine ERROR: lines and leaks")
    r.add_argument("--junit", help="write a JUnit XML report here")
    r.add_argument("--dry-run", action="store_true", help="list what would run")
    r.add_argument("--shard", help="run slice N of M (e.g. 2/4) for parallel CI jobs")
    r.add_argument("--watch", action="store_true", help="re-run what each save reaches")
    r.add_argument("--interval", type=float, default=1.0, help="seconds between --watch scans")
    r.add_argument("--failed-first", action="store_true", help="start with what failed last time")
    r.add_argument("--timings", help="JSON of seconds per check: --shard balances by it, runs update it")
    r.add_argument("--update-snapshots", action="store_true", help="save expect_snapshot values over the old")
    r.set_defaults(func=cmd_run)

    s = sub.add_parser("scan", help="no tests needed: import, compile every script, run every scene")
    s.add_argument("--frames", type=int, default=10, help="frames each scene runs (default 10)")
    s.add_argument("--no-smoke", action="store_true", help="skip running the scenes")
    s.add_argument("--warnings", action="store_true", help="also fail on GDScript warnings that point at bugs")
    s.add_argument("-j", "--jobs", type=int)
    s.add_argument("--strict", action="store_true", help="also fail on engine ERROR: lines and leaks")
    s.add_argument("--junit", help="write a JUnit XML report here")
    s.set_defaults(func=cmd_scan)

    a = sub.add_parser("affected", help="list the checks a change reaches")
    change_opts(a)
    a.set_defaults(func=cmd_affected)

    u = sub.add_parser("untested", help="list scripts no check or test reaches")
    u.set_defaults(func=cmd_untested)

    w = sub.add_parser("why", help="show how a check reaches a file")
    w.add_argument("check")
    w.add_argument("changed")
    w.set_defaults(func=cmd_why)

    g = sub.add_parser("graph", help="print the dependency graph")
    g.add_argument("--json", action="store_true")
    g.set_defaults(func=cmd_graph)

    i = sub.add_parser("init", help="copy the GodotCheck addon into the project")
    i.add_argument("--force", action="store_true", help="overwrite local changes to the addon")
    i.set_defaults(func=cmd_init)

    d = sub.add_parser("doctor", help="show what was found")
    d.set_defaults(func=cmd_doctor)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
