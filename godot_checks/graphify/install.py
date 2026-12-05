"""Register the GDScript extractor with an installed graphify.

    godot-checks-graphify install          # patch graphify (idempotent)
    godot-checks-graphify install --check  # exit 1 if the patch is missing

graphify has no plugin hook yet (Graphify-Labs/graphify#3180), so this copies
the extractor into graphify/extractors/gdscript.py and adds ".gd" to the
extension tables in extract.py and detect.py. A graphify upgrade replaces the
package and takes the patch with it: run install again afterwards.

Run it with the Python graphify is installed in. For a uv tool install:
    uv tool install graphifyy --with godot-affected-checks
    uv tool run --from graphifyy godot-checks-graphify install
"""
from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "# godot-checks: .gd"


def find_package() -> Path:
    spec = importlib.util.find_spec("graphify")
    if spec is None or not spec.submodule_search_locations:
        raise SystemExit("graphify is not importable from this Python. "
                         "Run this with the Python graphify is installed in.")
    return Path(list(spec.submodule_search_locations)[0])


def _insert_after_go(text: str, line_re: str, new_line: str) -> str | None:
    """Add *new_line* after the line for Go in a suffix table, keeping its indent."""
    m = re.search(line_re, text, re.M)
    if m is None:
        return None
    indent = re.match(r"\s*", m.group(0)).group(0)
    return text[:m.end()] + "\n" + indent + new_line + text[m.end():]


def patch_extract(text: str) -> str | None:
    if MARK in text:
        return text
    out = text
    imp = re.search(r"^from graphify\.extractors\.go import .*$", out, re.M)
    if imp is None:
        return None
    out = out[:imp.end()] + f"\nfrom graphify.extractors.gdscript import extract_gdscript  {MARK}" + out[imp.end():]
    out2 = _insert_after_go(out, r'^\s*"\.go":\s*"go",\s*$', f'".gd": "gdscript",  {MARK}')
    out3 = _insert_after_go(out2 or out, r'^\s*"\.go":\s*extract_go,\s*$', f'".gd": extract_gdscript,  {MARK}')
    return out3 if out3 and out2 else None


def patch_detect(text: str) -> str | None:
    if "'.gd'" in text or '".gd"' in text:
        return text
    m = re.search(r"""(['"])\.go\1""", text)
    if m is None:
        return None
    q = m.group(1)
    return text[:m.end()] + f", {q}.gd{q}" + text[m.end():]


def apply(pkg: Path, check: bool) -> int:
    # Work out every write first, so an unsupported graphify is left untouched.
    writes: list[tuple[Path, str]] = []
    problems = []
    src = (HERE / "extractor.py").read_text(encoding="utf-8")
    target = pkg / "extractors" / "gdscript.py"
    if not target.is_file() or target.read_text(encoding="utf-8") != src:
        problems.append(f"{target} missing or stale")
        writes.append((target, src))
    for name, fn in (("extract.py", patch_extract), ("detect.py", patch_detect)):
        f = pkg / name
        text = f.read_text(encoding="utf-8")
        new = fn(text)
        if new is None:
            raise SystemExit(f"{f}: the Go entries this patch anchors on were not found; "
                             "this graphify version is not supported yet")
        if new != text:
            problems.append(f"{f} has no .gd entry")
            writes.append((f, new))
    if not check:
        for f, text in writes:
            f.write_text(text, encoding="utf-8")
    for p in problems:
        print(("missing: " if check else "patched: ") + p)
    if check:
        return 1 if problems else 0
    print("graphify reads .gd now" if problems else "already patched")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="godot-checks-graphify")
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("install")
    i.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    return apply(find_package(), args.check)


if __name__ == "__main__":
    sys.exit(main())
