"""Run checks headless and judge them by more than their exit code.

Godot keeps going after a GDScript runtime error: the function it happened in
stops, the rest of the run carries on, and a check can print `failures: 0` and
exit 0 over a broken method. So a run fails here when it exits non-zero, when
its output holds a script error, or when it never reports a result at all (it
hung, crashed, or was cut off by --quit-after).
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config

ERRORS = re.compile(r"SCRIPT ERROR|Parse Error|Failed to load script|Compile Error")
LEAKS = r"ObjectDB instances leaked|resources still in use at exit|Leaked instance"
STRICT = re.compile(r"^ERROR:|" + LEAKS, re.M)
# GUT and gdUnit4 track errors themselves and let tests expect them (assert_push_error);
# strict mode adds only leaks to their runs.
STRICT_FRAMEWORK = re.compile(LEAKS, re.M)
OK_LINE = re.compile(r"^\s+ok\s+(.*)$", re.M)
FAIL_LINE = re.compile(r"^\s+FAIL\s+(.*)$", re.M)
TALLY = re.compile(r"(?m)^\s*failures: (\d+)")
QUIT_AFTER = re.compile(r"--quit-after (\d+)")
LEGACY = re.compile(r"^extends\s+SceneTree\b", re.M)
RUNNER = "res://addons/godot_checks/runner.tscn"


@dataclass
class Case:
    name: str
    failure: str | None = None


@dataclass
class Result:
    name: str
    kind: str                       # plain, gut, gdunit
    why: list[str] = field(default_factory=list)
    cases: list[Case] = field(default_factory=list)
    took: float = 0.0
    output: str = ""

    @property
    def ok(self) -> bool:
        return not self.why


def _run(cmd: list[str], cwd: Path, timeout: int) -> tuple[str, int | None]:
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
        return p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        out = "".join(x.decode("utf-8", "replace") if isinstance(x, bytes) else x
                      for x in (e.stdout, e.stderr) if x)
        return out, None


def script_errors(out: str, strict: bool, framework: bool = False) -> list[str]:
    lines = [l.strip() for l in out.splitlines() if ERRORS.search(l)]
    if strict:
        extra = STRICT_FRAMEWORK if framework else STRICT
        lines += [l.strip() for l in out.splitlines() if extra.search(l) and l.strip() not in lines]
    return lines


def _judge(res: Result, out: str, code: int | None, cfg: Config, need_tally: bool) -> None:
    res.output = out
    if code is None:
        res.why.append(f"timed out after {cfg.timeout}s")
    elif code != 0:
        res.why.append(f"exit {code}")
    errors = script_errors(out, cfg.strict, framework=res.kind != "plain")
    if errors:
        res.why.append(f"{len(errors)} script error(s): {errors[0][:100]}")
    if need_tally:
        tallies = TALLY.findall(out)
        if not tallies:
            res.why.append("never printed its failures line")
        elif tallies[-1] != "0":
            res.why.append(f"{tallies[-1]} failed")


def run_plain(godot: str, cfg: Config, res_path: str) -> Result:
    file = cfg.root / res_path[len("res://"):]
    head = file.read_text(encoding="utf-8", errors="replace")[:4000]
    m = QUIT_AFTER.search(head)
    quit = ["--quit-after", m.group(1) if m else str(cfg.quit_after)]
    if LEGACY.search(head):
        # A SceneTree script reporting through its own "failures: N" line.
        cmd = [godot, "--headless", "--path", str(cfg.root), "--script", res_path, *quit]
    else:
        cmd = [godot, "--headless", "--path", str(cfg.root), RUNNER, *quit, "--", res_path]
    start = time.time()
    out, code = _run(cmd, cfg.root, cfg.timeout)
    res = Result(res_path, "plain", took=time.time() - start)
    res.cases = [Case(n.strip()) for n in OK_LINE.findall(out)] + \
                [Case(n.strip(), "FAIL") for n in FAIL_LINE.findall(out)]
    _judge(res, out, code, cfg, need_tally=True)
    return res


def _junit_cases(path: Path) -> list[Case]:
    cases = []
    root = ET.parse(path).getroot()
    for tc in root.iter("testcase"):
        bad = tc.find("failure")
        if bad is None:
            bad = tc.find("error")
        name = f"{tc.get('classname', '')}::{tc.get('name', '')}".strip(":")
        msg = None
        if bad is not None:
            msg = (bad.get("message") or bad.text or "failed").strip()[:300]
        cases.append(Case(name, msg))
    return cases


def run_gut(godot: str, cfg: Config, tests: list[str]) -> Result:
    with tempfile.TemporaryDirectory() as tmp:
        xml = Path(tmp) / "gut.xml"
        cmd = [godot, "--headless", "--path", str(cfg.root), "-s", "res://addons/gut/gut_cmdln.gd",
               "-gtest=" + ",".join(tests), "-gexit", f"-gjunit_xml_file={xml}"]
        start = time.time()
        out, code = _run(cmd, cfg.root, cfg.timeout)
        res = Result(f"GUT ({len(tests)} scripts)", "gut", took=time.time() - start)
        if xml.is_file():
            res.cases = _junit_cases(xml)
        _judge(res, out, code, cfg, need_tally=False)
        if not xml.is_file():
            res.why.append("GUT wrote no results")
        bad = [c for c in res.cases if c.failure]
        if bad and not any("failed" in w for w in res.why):
            res.why.append(f"{len(bad)} failed")
    return res


def run_gdunit(godot: str, cfg: Config, tests: list[str]) -> Result:
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [godot, "--headless", "--path", str(cfg.root), "-s", "-d",
               "--remote-debug", "tcp://127.0.0.1:0",   # no interactive debugger on a parse error
               "res://addons/gdUnit4/bin/GdUnitCmdTool.gd", "--ignoreHeadlessMode", "-c",
               "-rd", tmp]
        for t in tests:
            cmd += ["-a", t]
        start = time.time()
        out, code = _run(cmd, cfg.root, cfg.timeout)
        res = Result(f"gdUnit4 ({len(tests)} suites)", "gdunit", took=time.time() - start)
        xmls = sorted(Path(tmp).rglob("results.xml"))
        if xmls:
            res.cases = _junit_cases(xmls[-1])
        # gdUnit4 exits 100 on failed tests and 101 on warnings only.
        if code == 101:
            code = 0
        _judge(res, out, code, cfg, need_tally=False)
        if not xmls:
            res.why.append("gdUnit4 wrote no results")
    return res


def ensure_imported(godot: str, cfg: Config) -> None:
    """Import once when .godot/ is missing: without it no class_name resolves.

    An import can rewrite project.godot (editor plugins save it) and every
    .import file; those are put back unless restore_after_import is off.
    """
    if (cfg.root / ".godot").is_dir():
        return
    print("no .godot/ -- importing the project first", flush=True)
    out, code = import_project(godot, cfg)
    if code != 0 or not (cfg.root / ".godot").is_dir():
        print(out[-2000:])
        raise SystemExit(f"import failed (exit {code})")


def import_project(godot: str, cfg: Config) -> tuple[str, int | None]:
    """`godot --import`, putting back the files it rewrote (see ensure_imported)."""
    keep: dict[Path, bytes] = {}
    if cfg.restore_after_import:
        for p in [cfg.root / "project.godot", *cfg.root.rglob("*.import")]:
            if ".godot" not in p.parts:
                keep[p] = p.read_bytes()
    out, code = _run([godot, "--headless", "--path", str(cfg.root), "--import"], cfg.root, cfg.timeout)
    for p, data in keep.items():
        if p.read_bytes() != data:
            p.write_bytes(data)
    return out, code


def run_all(godot: str, cfg: Config, plain: list[str], gut: list[str], gdunit: list[str],
            on_result=None, first: set[str] = frozenset()) -> list[Result]:
    """*first*: check paths, or "gut"/"gdunit", to start (and report) ahead of the rest."""
    if plain or gut or gdunit:
        ensure_imported(godot, cfg)
    jobs = cfg.jobs or os.cpu_count() or 1
    serial_res = [re.compile(s) for s in cfg.serial]

    def is_serial(res_path: str) -> bool:
        text = (cfg.root / res_path[len("res://"):]).read_text(encoding="utf-8", errors="replace")
        return any(r.search(text) for r in serial_res)

    lane = ThreadPoolExecutor(1)       # checks that share user:// run one at a time
    pool = ThreadPoolExecutor(max(1, jobs - 1)) if jobs > 1 else lane
    runs = [(p, lambda p=p: (lane if is_serial(p) else pool).submit(run_plain, godot, cfg, p))
            for p in plain]
    if gut:
        runs.append(("gut", lambda: lane.submit(run_gut, godot, cfg, gut)))
    if gdunit:
        runs.append(("gdunit", lambda: lane.submit(run_gdunit, godot, cfg, gdunit)))
    runs.sort(key=lambda r: r[0] not in first)     # stable: the rest keep their order
    futures = [submit() for _, submit in runs]
    results = []
    for f in futures:
        r = f.result()
        results.append(r)
        if on_result:
            on_result(r)
    lane.shutdown()
    pool.shutdown()
    return results


def write_junit(results: list[Result], path: Path) -> None:
    suites = ET.Element("testsuites")
    for r in results:
        cases = r.cases or [Case(r.name)]
        failures = sum(1 for c in cases if c.failure)
        suite = ET.SubElement(suites, "testsuite", name=r.name, tests=str(len(cases)),
                              failures=str(failures), errors="0" if r.ok or failures else "1",
                              time=f"{r.took:.2f}")
        for c in cases:
            tc = ET.SubElement(suite, "testcase", classname=r.name, name=c.name)
            if c.failure:
                ET.SubElement(tc, "failure", message=c.failure)
        if not r.ok and not failures:
            # The run itself went wrong (a script error, a hang): say so on the suite.
            err = ET.SubElement(ET.SubElement(suite, "testcase", classname=r.name, name="(run)"),
                                "error", message="; ".join(r.why))
            err.text = "\n".join(script_errors(r.output, True)[:20]) or r.output[-2000:]
        suite.set("tests", str(len(suite.findall("testcase"))))
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suites).write(path, encoding="utf-8", xml_declaration=True)
