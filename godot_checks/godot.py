"""Find a Godot 4 binary when none is configured."""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

NAMES = ["godot", "godot4", "Godot", "godot.windows.opt.tools.64.exe"]


def _candidates() -> list[str]:
    home = Path.home()
    found: list[str] = []
    for name in NAMES:
        hit = shutil.which(name)
        if hit:
            found.append(hit)
    pats: list[str] = []
    if sys.platform == "win32":
        for base in filter(None, [os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA"),
                                  str(home / "scoop" / "apps")]):
            pats += [f"{base}/Godot*/Godot_v4*.exe", f"{base}/godot*/**/Godot_v4*.exe"]
        for drive in "CDEFGHIJ":
            pats += [f"{drive}:/SteamLibrary/steamapps/common/Godot Engine/godot.windows.opt.tools.64.exe",
                     f"{drive}:/Program Files (x86)/Steam/steamapps/common/Godot Engine/godot.windows.opt.tools.64.exe"]
    elif sys.platform == "darwin":
        pats += ["/Applications/Godot*.app/Contents/MacOS/Godot",
                 str(home / "Applications/Godot*.app/Contents/MacOS/Godot")]
    else:
        pats += [str(home / ".local/share/godot/*/Godot_v4*"), "/opt/godot*/Godot_v4*",
                 str(home / ".local/share/Steam/steamapps/common/Godot Engine/godot.x11.opt.tools.64")]
    for pat in pats:
        found += [p for p in sorted(glob.glob(pat, recursive=True), reverse=True)
                  if not p.endswith("_console.exe")]
    return found


def version(binary: str) -> str | None:
    try:
        out = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    line = (out.stdout or out.stderr).strip().splitlines()
    return line[-1] if line else None


def find(configured: str | None) -> str:
    if configured:
        if not Path(configured).exists() and not shutil.which(configured):
            raise SystemExit(f"Godot not found at {configured}")
        return configured
    for cand in _candidates():
        v = version(cand)
        if v and v.startswith("4."):
            return cand
    raise SystemExit("no Godot 4 found: set GODOT, or `godot = \"...\"` in godot-checks.toml")
