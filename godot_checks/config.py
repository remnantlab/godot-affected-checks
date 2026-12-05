"""Settings: godot-checks.toml, or [tool.godot-checks] in pyproject.toml.

Looked for in the project root. Every key is optional.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .project import DEFAULT_IGNORE


@dataclass
class Config:
    root: Path
    godot: str | None = None
    ignore: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE))
    timeout: int = 600                   # seconds per check run
    jobs: int = 0                        # 0: one per CPU
    quit_after: int = 3000               # frames, for plain checks with no header
    strict: bool = False                 # also fail on engine ERROR: lines and leaks
    serial: list[str] = field(default_factory=lambda: ["user://"])  # regexes: run alone
    plain: list[str] = field(default_factory=lambda: ["checks/**/check_*.gd", "tools/check_*.gd"])
    gut: list[str] = field(default_factory=lambda: ["test/**/test_*.gd", "tests/**/test_*.gd"])
    gdunit: list[str] = field(default_factory=lambda: ["test/**/*_test.gd", "tests/**/*_test.gd",
                                                        "test/**/*Test.gd", "tests/**/*Test.gd"])
    restore_after_import: bool = True    # put back files a first --import rewrites


KEYS = {f for f in Config.__dataclass_fields__ if f != "root"}


def find_root(start: Path) -> Path:
    for folder in [start.resolve(), *start.resolve().parents]:
        if (folder / "project.godot").is_file():
            return folder
    raise SystemExit(f"no project.godot in {start} or above it")


def load(root: Path) -> Config:
    data: dict = {}
    own = root / "godot-checks.toml"
    pyproject = root / "pyproject.toml"
    if own.is_file():
        data = tomllib.loads(own.read_text(encoding="utf-8"))
    elif pyproject.is_file():
        data = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}).get("godot-checks", {})
    unknown = set(data) - KEYS
    if unknown:
        raise SystemExit(f"unknown godot-checks setting(s): {', '.join(sorted(unknown))}")
    cfg = Config(root=root, **data)
    if os.environ.get("GODOT"):
        cfg.godot = os.environ["GODOT"]
    return cfg
