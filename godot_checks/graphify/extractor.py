"""GDScript for graphify, built on godot_checks' parser.

graphify (https://github.com/Graphify-Labs/graphify) ships no .gd extractor.
`godot-checks-graphify install` copies this module into the installed graphify
package as graphify/extractors/gdscript.py and registers ".gd" with it.

Per file it emits the script, its class_name, every func/signal/const/enum/
inner class, and edges: contains, method, extends, calls (resolved through
autoloads, class_names and typed locals), uses (reads of consts and enums),
imports (preload/load and other res:// paths).
"""
from __future__ import annotations

from pathlib import Path

try:  # inside graphify
    from graphify.extractors.base import _file_stem, _make_id
except ImportError:  # standalone, for tests
    import re

    def _make_id(*parts: str) -> str:
        return re.sub(r"[^A-Za-z0-9]+", "_", "_".join(p for p in parts if p)).strip("_").lower()

    def _file_stem(path: Path) -> str:
        return str(path.with_suffix(""))

from godot_checks import project as project_mod

_PROJECTS: dict[str, tuple[float, project_mod.Project]] = {}


def _stamp(folder: Path) -> float:
    """Newest mtime of the files the index is built from (scripts, scenes, project.godot)."""
    newest = 0.0
    for pat in ("*.gd", "*.tscn", "*.tres", "project.godot"):
        for p in folder.rglob(pat):
            if ".godot" not in p.parts:
                newest = max(newest, p.stat().st_mtime)
    return newest


def _project_for(path: Path) -> project_mod.Project | None:
    # Cached per root for a one-shot `graphify update`; rebuilt when a file is
    # newer, so `graphify watch` sees new class_names and autoloads.
    for folder in path.resolve().parents:
        if (folder / "project.godot").is_file():
            key, stamp = str(folder), _stamp(folder)
            cached = _PROJECTS.get(key)
            if cached is None or cached[0] < stamp:
                _PROJECTS[key] = (stamp, project_mod.load(folder))
            return _PROJECTS[key][1]
    return None


def _sym_id(stem: str, name: str, scope: str = "") -> str:
    # make_id folds separators away, so `_ready` and `ready` would merge; privates
    # get their own part. Inner-class members carry the class name.
    parts = [stem] + ([scope] if scope else []) + (["private"] if name.startswith("_") else []) + [name]
    return _make_id(*parts)


def extract_gdscript(path: Path) -> dict:
    path = Path(path)
    proj = _project_for(path)
    if proj is None:
        return {"nodes": [], "edges": []}
    res = proj.res(path)
    from godot_checks.gdscript import parse
    try:   # this file from disk, never the cached parse: it is the one that changed
        script = parse(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {"nodes": [], "edges": []}

    str_path = str(path)
    stem = _file_stem(path)
    file_id = _make_id(str_path)
    nodes: list[dict] = []
    edges: list[dict] = []
    seen: set[str] = set()
    seen_e: set[tuple[str, str, str]] = set()

    def node(nid: str, label: str, line: int) -> None:
        if nid not in seen:
            seen.add(nid)
            nodes.append({"id": nid, "label": label, "file_type": "code",
                          "source_file": str_path, "source_location": f"L{line}"})

    def edge(src: str, tgt: str, rel: str, line: int, conf: str = "EXTRACTED") -> None:
        if (src, tgt, rel) not in seen_e:
            seen_e.add((src, tgt, rel))
            edges.append({"source": src, "target": tgt, "relation": rel, "confidence": conf,
                          "source_file": str_path, "source_location": f"L{line}", "weight": 1.0})

    def file_id_of(other_res: str) -> str:
        return _make_id(str(proj.file(other_res)))

    def stem_of(other_res: str) -> str:
        return _file_stem(proj.file(other_res))

    node(file_id, path.name, 1)
    owner = file_id
    if script.class_name:
        owner = _sym_id(stem, script.class_name)
        node(owner, script.class_name, 1)
        edge(file_id, owner, "contains", 1)

    if script.extends:
        ext = script.extends
        if ext.startswith("res://") or ext.endswith(".gd"):
            target = project_mod._norm(ext, res)
            if target:
                edge(owner, file_id_of(target), "extends", 1)
        elif ext in proj.classes:
            edge(owner, _sym_id(stem_of(proj.classes[ext]), ext), "extends", 1)
        else:
            edge(owner, _make_id(ext), "extends", 1, "INFERRED")   # an engine class

    own: dict[tuple[str, str], str] = {}
    for s in script.symbols:
        nid = _sym_id(stem, s.name, s.scope)
        label = f"{s.name}()" if s.kind == "func" else s.name
        node(nid, label, s.line)
        parent = _sym_id(stem, s.scope) if s.scope else owner
        edge(parent, nid, "method" if s.kind == "func" and parent != file_id else "contains", s.line)
        own[(s.scope, s.name)] = nid

    def func_id(scope: str, name: str | None) -> str:
        if name is None:
            return owner
        return own.get((scope, name), owner)

    def member_in(other_res: str, name: str) -> str | None:
        other = proj.scripts.get(other_res)
        if other is None:
            return None
        for s in other.symbols:
            if s.name == name and not s.scope:
                return _sym_id(stem_of(other_res), name)
        return None

    for c in script.calls:
        src = func_id(c.scope, c.caller)
        target = None
        if c.receiver is None:
            target = own.get((c.scope, c.name)) or own.get(("", c.name))
        else:
            rec_res = (proj.autoloads.get(c.receiver) or proj.classes.get(c.receiver)
                       or (proj.classes.get(c.receiver_type) if c.receiver_type else None))
            if rec_res:
                target = member_in(rec_res, c.name)
            elif c.receiver == "self":
                target = own.get((c.scope, c.name)) or own.get(("", c.name))
        if target and target != src:
            edge(src, target, "calls", c.line, "EXTRACTED" if c.receiver_type is None else "INFERRED")

    for func, name, line in script.uses:
        src = func_id("", func)
        if "." in name:
            head, member = name.split(".", 1)
            rec_res = proj.autoloads.get(head) or proj.classes.get(head)
            target = member_in(rec_res, member) if rec_res else None
        else:
            target = own.get(("", name))
            if target and not any(s.name == name and s.kind in ("const", "enum", "signal")
                                  for s in script.symbols):
                target = None
        if target and target != src:
            edge(src, target, "uses", line)

    for p, line in script.paths.items():
        target = project_mod._norm(p, res)
        if target and proj.file(target).exists():
            edge(file_id, file_id_of(target), "imports", line)

    return {"nodes": nodes, "edges": edges}
