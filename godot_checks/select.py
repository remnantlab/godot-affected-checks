"""Which files changed, which checks exist, and which of those a change reaches."""
from __future__ import annotations

import re
import subprocess
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config
from .project import Project


def _git(root: Path, *args: str) -> list[str]:
    p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8",
                       errors="surrogateescape")   # with -z a name that is not UTF-8 comes through raw
    if p.returncode != 0:
        raise SystemExit(f"git {' '.join(args)}: {p.stderr.strip()}")
    return [l for l in re.split(r"[\0\n]", p.stdout) if l.strip()]


def changed_files(root: Path, base: str | None) -> list[Path]:
    """Committed since *base* (if given), staged, unstaged and untracked."""
    top = Path(_git(root, "rev-parse", "--show-toplevel")[0])
    names: set[str] = set()
    # -z: without it git quotes a name that is not ASCII, and the quoted name matches no file.
    if base:
        names |= set(_git(root, "diff", "-z", "--name-only", "--no-renames", f"{base}...HEAD"))
    # --no-renames: a move lists the old path too, so what still points there runs.
    names |= set(_git(root, "diff", "-z", "--name-only", "--no-renames", "HEAD"))
    names |= set(_git(root, "ls-files", "-z", "--others", "--exclude-standard", "--full-name"))
    out = []
    for n in sorted(names):
        p = (top / n).resolve()
        try:
            p.relative_to(root.resolve())
        except ValueError:
            continue            # outside the Godot project
        out.append(p)
    return out


@dataclass
class Suite:
    plain: list[str] = field(default_factory=list)
    gut: list[str] = field(default_factory=list)
    gdunit: list[str] = field(default_factory=list)

    def all(self) -> list[str]:
        return self.plain + self.gut + self.gdunit

    def keep(self, wanted: set[str]) -> "Suite":
        return Suite([p for p in self.plain if p in wanted], [p for p in self.gut if p in wanted],
                     [p for p in self.gdunit if p in wanted])


def discover(cfg: Config, proj: Project) -> Suite:
    def match(patterns: list[str]) -> list[str]:
        hits: set[str] = set()
        for pat in patterns:
            hits |= {proj.res(p) for p in cfg.root.glob(pat) if p.is_file()}
        return sorted(hits)

    suite = Suite(plain=match(cfg.plain))
    if (cfg.root / "addons/gut").is_dir():
        suite.gut = [p for p in match(cfg.gut) if p not in suite.plain]
    if (cfg.root / "addons/gdUnit4").is_dir():
        taken = set(suite.plain) | set(suite.gut)
        suite.gdunit = [p for p in match(cfg.gdunit) if p not in taken]
    return suite


def by_name(suite: Suite, names: list[str]) -> Suite:
    """`combat` picks check_combat.gd, test_combat.gd and combat_test.gd; a file name picks itself."""
    def stem(res: str) -> str:
        s = res.rsplit("/", 1)[-1][:-3]
        for cut in ("check_", "test_"):
            if s.startswith(cut):
                s = s[len(cut):]
        for cut in ("_test", "Test"):
            if s.endswith(cut):
                s = s[:-len(cut)]
        return s

    def hits(p: str, n: str) -> bool:      # combat, check_combat, check_combat.gd or res://...
        file = p.rsplit("/", 1)[-1]
        return n in (stem(p), file, file[:-3], p)

    wanted = {p for p in suite.all() if any(hits(p, n) for n in names)}
    missing = [n for n in names if not any(hits(p, n) for p in wanted)]
    if missing:
        raise SystemExit(f"no checks named {', '.join(missing)}")
    return suite.keep(wanted)


def reach(proj: Project, start: str) -> set[str]:
    """Everything *start* uses, directly or through others."""
    seen = {start}
    queue = deque([start])
    while queue:
        for nxt in proj.uses.get(queue.popleft(), ()):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def untested(proj: Project, suite: Suite) -> list[str]:
    """Scripts no check or test reaches."""
    covered: set[str] = set()
    for t in suite.all():
        covered |= reach(proj, t)
    tests = set(suite.all())
    return sorted(s for s in proj.scripts if s not in covered and s not in tests
                  and not s.startswith("res://addons/godot_checks/"))


def shard(suite: Suite, index: int, total: int, times: dict[str, float] | None = None) -> Suite:
    """The index-th of total slices (1-based), the same on every machine given the same
    *times* (seconds per check file): even counts without them, even run time with them."""
    if not 1 <= index <= total:
        raise SystemExit(f"--shard {index}/{total}: want 1 <= N <= M")
    ordered = sorted(suite.all())
    if not times:
        return suite.keep({p for i, p in enumerate(ordered) if i % total == index - 1})
    known = sorted(times[p] for p in ordered if p in times)
    guess = known[len(known) // 2] if known else 1.0      # a new check costs the median
    loads, mine = [0.0] * total, set()
    # Longest first, each to the lightest slice so far.
    for p in sorted(ordered, key=lambda p: (-times.get(p, guess), p)):
        k = min(range(total), key=lambda k: (loads[k], k))
        loads[k] += times.get(p, guess)
        if k == index - 1:
            mine.add(p)
    return suite.keep(mine)


def why(proj: Project, start: str, target: str) -> list[str] | None:
    """The shortest chain of "uses" from *start* to *target*, or None."""
    prev: dict[str, str | None] = {start: None}
    queue = deque([start])
    while queue:
        cur = queue.popleft()
        if cur == target:
            chain = []
            node: str | None = cur
            while node is not None:
                chain.append(node)
                node = prev[node]
            return chain[::-1]
        for nxt in sorted(proj.uses.get(cur, ())):
            if nxt not in prev:
                prev[nxt] = cur
                queue.append(nxt)
    return None


def blind_spots(proj: Project, start: str | None = None) -> list[tuple[str, int, str]]:
    """(script, line, call) for loads by a computed path: what *start* reaches, or every script."""
    names = sorted(reach(proj, start) if start else proj.scripts)
    return [(s, line, call) for s in names if s in proj.scripts and not s.startswith(OWN_ADDON)
            for line, call in proj.scripts[s].dynamic]


OWN_ADDON = "res://addons/godot_checks/"   # the runner loads checks by path on purpose
