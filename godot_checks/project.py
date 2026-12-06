"""A whole Godot project as a file-level dependency graph.

An edge A -> B means "A uses B": a res:// path A names (preload, load, a scene's
ext_resource), a class_name or autoload A mentions, or the base A extends.
`affected()` walks those edges backwards from what changed.
"""
from __future__ import annotations

import fnmatch
import pickle
import re
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from . import __version__
from .gdscript import Script, parse

CACHE = ".godot/godot-checks-cache.pickle"
_CACHE_KEY = (__version__, 2)   # bump the 2 when gdscript.Script changes shape

TEXT_RESOURCES = (".tscn", ".tres", ".godot")
# Godot's text resources: ext_resource lines carry the path, and uid when known.
_EXT = re.compile(r'^\[ext_resource\b[^\]]*?\bpath="([^"]+)"', re.M)
_EXT_UID = re.compile(r'^\[ext_resource\b[^\]]*?\buid="(uid://[^"]+)"', re.M)
_HEADER_UID = re.compile(r'^\[gd_(?:scene|resource)\b[^\]]*?\buid="(uid://[^"]+)"', re.M)
_CONNECTION = re.compile(r'^\[connection\b([^\]]*)\]', re.M)
_ATTR = re.compile(r'(\w+)="([^"]*)"')
_RES = re.compile(r'"(res://[^"]+)"')
_UIDS = re.compile(r'"(uid://[a-z0-9]+)"')
_IDENT = re.compile(r"\b[A-Za-z_]\w*\b")
_CS_CLASS = re.compile(r"\b(?:class|struct|record|interface|enum)\s+([A-Za-z_]\w*)")
_CS_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_CS_STRING = re.compile(r'@?"(?:[^"\\\n]|\\.)*"')

# Changes to these never reach a running game.
NOT_GAME_FILES = {".md", ".txt", ".yml", ".yaml", ".toml", ".py", ".sh", ".ps1", ".bat", ".gitignore",
                  ".gitattributes", ".editorconfig", ".uid", ".tmp", ".bak"}

DEFAULT_IGNORE = [".godot/*", ".import/*", ".git/*", "addons/gut/*", "addons/gdUnit4/*"]


@dataclass
class Connection:
    signal: str
    source: str      # node path in the scene
    target: str
    method: str
    line: int


@dataclass
class Project:
    root: Path
    autoloads: dict[str, str] = field(default_factory=dict)    # name -> res path of its script
    autoload_files: dict[str, str] = field(default_factory=dict)  # name -> registered file (.gd/.tscn)
    classes: dict[str, str] = field(default_factory=dict)      # class_name -> res path
    scripts: dict[str, Script] = field(default_factory=dict)   # res path -> parse
    uses: dict[str, set[str]] = field(default_factory=dict)    # res path -> res paths it uses
    connections: dict[str, list[Connection]] = field(default_factory=dict)
    scene_scripts: dict[str, str] = field(default_factory=dict)  # scene -> its root script
    uids: dict[str, str] = field(default_factory=dict)         # uid:// -> res path
    main_scene: str | None = None
    ignore: list[str] = field(default_factory=list)
    cs_types: dict[str, set[str]] = field(default_factory=dict)   # C# type -> files declaring it

    def res(self, path: Path | str) -> str:
        """An absolute or project-relative path as the project names it: res://..."""
        p = Path(path)
        if not p.is_absolute():
            p = self.root / p
        try:
            rel = p.resolve().relative_to(self.root.resolve())
        except ValueError:
            return str(path)
        return "res://" + rel.as_posix()

    def file(self, res: str) -> Path:
        return self.root / res[len("res://"):]

    def dependents(self) -> dict[str, set[str]]:
        back: dict[str, set[str]] = {}
        for src, targets in self.uses.items():
            for tgt in targets:
                back.setdefault(tgt, set()).add(src)
        return back

    def loadable(self, res: str) -> bool:
        """Could the game read this file? Resources, data, and anything imported."""
        rel = res[len("res://"):]
        if self.ignore and _ignored(rel, self.ignore):
            return False
        if Path(rel).suffix.lower() in NOT_GAME_FILES or Path(rel).name.startswith("."):
            return False
        return True

    def affected(self, changed: list[str]) -> tuple[set[str], list[str]]:
        """What can see a change to *changed* (res paths), and why the answer is
        "everything" when it is. Returns (affected files, reasons to run all)."""
        reasons: list[str] = []
        # icon.png.import holds icon.png's import settings: a change there is a
        # change to what the game loads as icon.png.
        changed = [c[:-len(".import")] if c.endswith(".import") else c for c in changed]
        # checks/snapshots/check_x/<name>.txt belongs to checks/check_x.gd (expect_snapshot).
        for c in list(changed):
            m = re.match(r"(res://.*)/snapshots/([^/]+)/[^/]+$", c)
            if m and self.file(f"{m.group(1)}/{m.group(2)}.gd").is_file():
                changed.append(f"{m.group(1)}/{m.group(2)}.gd")
        known = set(self.uses) | {t for ts in self.uses.values() for t in ts}
        for res in changed:
            if res == "res://project.godot":
                reasons.append("project.godot changed")
            elif res.endswith(".gd") or res.endswith(".cs"):
                continue
            elif res not in known and self.loadable(res):
                # A data file nothing names by a literal path is read some other
                # way (a built path, a directory scan); the graph cannot say who.
                reasons.append(f"{res} is not named by any file")
        back = self.dependents()
        seen = set(changed)
        queue = deque(changed)
        while queue:
            for src in back.get(queue.popleft(), ()):
                if src not in seen:
                    seen.add(src)
                    queue.append(src)
        return seen, reasons


def _ignored(rel: str, ignore: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in ignore)


def _norm(path: str, base: str) -> str | None:
    """res://a/b.tscn::Resource_1 -> res://a/b.tscn; relative paths against *base*."""
    path = path.split("::", 1)[0]
    if path.startswith("res://"):
        return path
    if path.startswith("uid://") or ":" in path:
        return None
    joined = PurePosixPath(base[len("res://"):]).parent / path
    parts: list[str] = []
    for part in joined.parts:
        if part == "..":
            if parts:
                parts.pop()
        elif part != ".":
            parts.append(part)
    return "res://" + "/".join(parts)


def _read_cache(root: Path) -> dict:
    try:
        with open(root / CACHE, "rb") as f:
            data = pickle.load(f)
        return data["scripts"] if data.get("version") == _CACHE_KEY else {}
    except Exception:          # missing, stale or unreadable: parse afresh
        return {}


def _write_cache(root: Path, scripts: dict) -> None:
    if not (root / ".godot").is_dir():
        return                 # never create .godot/ ourselves: its absence means "not imported"
    try:
        tmp = root / (CACHE + ".tmp")
        with open(tmp, "wb") as f:
            pickle.dump({"version": _CACHE_KEY, "scripts": scripts}, f)
        tmp.replace(root / CACHE)
    except OSError:
        pass


def load(root: Path | str, ignore: list[str] | None = None, cache: bool = True) -> Project:
    root = Path(root)
    if not (root / "project.godot").is_file():
        raise FileNotFoundError(f"no project.godot in {root}")
    ignore = DEFAULT_IGNORE if ignore is None else ignore
    proj = Project(root=root, ignore=ignore)

    files: list[Path] = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith(".") or _ignored(rel, ignore):
            continue
        files.append(p)

    # uids first: autoloads and ext_resources may name a file by uid alone.
    texts: dict[str, str] = {}
    stamps: dict[str, tuple[int, int]] = {}
    for p in files:
        res = proj.res(p)
        if p.suffix == ".uid":
            uid = p.read_text(encoding="utf-8", errors="replace").strip()
            proj.uids[uid] = res[:-len(".uid")]
        elif p.suffix in TEXT_RESOURCES or p.suffix in (".gd", ".cs"):
            texts[res] = p.read_text(encoding="utf-8", errors="replace")
            st = p.stat()
            stamps[res] = (st.st_mtime_ns, st.st_size)
            m = _HEADER_UID.search(texts[res]) if p.suffix in (".tscn", ".tres") else None
            if m:
                proj.uids[m.group(1)] = res
        elif p.suffix == ".import":
            m = re.search(r'^uid="(uid://[^"]+)"', p.read_text(encoding="utf-8", errors="replace"), re.M)
            if m:
                proj.uids[m.group(1)] = res[:-len(".import")]

    def resolve(path: str, base: str) -> str | None:
        if path.startswith("uid://"):
            return proj.uids.get(path)
        return _norm(path, base)

    # Scenes and resources: their ext_resources, connections, and root script.
    for res, text in texts.items():
        if not res.endswith((".tscn", ".tres")):
            continue
        used: set[str] = set()
        paths = _EXT.findall(text)
        for path in paths:
            tgt = resolve(path, res)
            if tgt:
                used.add(tgt)
        if not paths:
            for uid in _EXT_UID.findall(text):
                if uid in proj.uids:
                    used.add(proj.uids[uid])
        proj.uses[res] = used
        script = _root_script(text, res, resolve)
        if script:
            proj.scene_scripts[res] = script
        conns = []
        for m in _CONNECTION.finditer(text):
            a = dict(_ATTR.findall(m.group(1)))
            if "method" in a:
                conns.append(Connection(a.get("signal", ""), a.get("from", ""), a.get("to", ""),
                                        a["method"], text.count("\n", 0, m.start()) + 1))
        if conns:
            proj.connections[res] = conns

    # project.godot: autoloads and the main scene.
    pg = texts.get("res://project.godot", "")
    section = ""
    for line in pg.splitlines():
        s = line.strip()
        if s.startswith("["):
            section = s
            continue
        if "=" not in s:
            continue
        key, _, value = s.partition("=")
        key = key.strip()
        value = value.strip().strip('"').lstrip("*")
        if section == "[autoload]":
            target = resolve(value, "res://project.godot")
            if target is None:
                continue
            proj.autoload_files[key] = target
            script = proj.scene_scripts.get(target, target)
            proj.autoloads[key] = script
        elif section == "[application]" and key == "run/main_scene":
            proj.main_scene = resolve(value, "res://project.godot")
    proj.uses["res://project.godot"] = set(proj.autoload_files.values()) | (
        {proj.main_scene} if proj.main_scene else set())

    # Scripts: parse each, then index class_names before resolving names.
    old = _read_cache(root) if cache else {}
    fresh: dict[str, tuple[tuple[int, int], Script]] = {}
    for res, text in texts.items():
        if res.endswith(".gd"):
            hit = old.get(res)
            script = hit[1] if hit and hit[0] == stamps[res] else parse(text)
            fresh[res] = (stamps[res], script)
            proj.scripts[res] = script
            if proj.scripts[res].class_name:
                proj.classes[proj.scripts[res].class_name] = res
    for res, script in proj.scripts.items():
        used: set[str] = set()
        names = set(script.names)
        paths = set(script.paths)
        if script.errors:
            # Where the parse broke, fall back to every name and path in the
            # text: a graph that over-reaches only runs a check too many.
            text = texts[res]
            names |= set(_IDENT.findall(text))
            paths |= set(_RES.findall(text)) | set(_UIDS.findall(text))
        for path in paths:
            tgt = resolve(path, res)
            if tgt:
                used.add(tgt)
        if script.extends and (script.extends.startswith("res://") or script.extends.endswith(".gd")):
            tgt = resolve(script.extends, res)
            if tgt:
                used.add(tgt)
        for name in names:
            if name in proj.classes:
                used.add(proj.classes[name])
            if name in proj.autoload_files:
                used.add(proj.autoload_files[name])
                used.add(proj.autoloads[name])
        used.discard(res)
        proj.uses[res] = used

    # C#: every type a .cs file declares, then edges to the files declaring the
    # types it names, and to res:// paths it mentions (GD.Load<T>("res://...")).
    cs_types: dict[str, set[str]] = {}
    # Strings out first, so a "res://..." is not read as the start of a // comment.
    cs_text = {res: _CS_COMMENT.sub(" ", _CS_STRING.sub('""', t))
               for res, t in texts.items() if res.endswith(".cs")}
    for res, text in cs_text.items():
        for name in _CS_CLASS.findall(text):
            cs_types.setdefault(name, set()).add(res)
    for res, text in cs_text.items():
        used = set()
        for name in set(_IDENT.findall(text)):
            used |= cs_types.get(name, set())
            if name in proj.classes:
                used.add(proj.classes[name])
            if name in proj.autoload_files:
                used.add(proj.autoload_files[name])
        raw = texts[res]       # paths from the raw text: comment stripping eats the // in res://
        for path in set(_RES.findall(raw)) | set(_UIDS.findall(raw)):
            tgt = resolve(path, res)
            if tgt:
                used.add(tgt)
        used.discard(res)
        proj.uses[res] = used
    proj.cs_types = cs_types

    if cache and fresh != old:
        _write_cache(root, fresh)

    # Text resources with no ext_resource still exist as nodes.
    for res in texts:
        proj.uses.setdefault(res, set())
    return proj


def _root_script(text: str, res: str, resolve) -> str | None:
    """The script on a scene's root node: the first [node] without a parent."""
    ids: dict[str, str] = {}
    for m in re.finditer(r'^\[ext_resource\b([^\]]*)\]', text, re.M):
        a = dict(_ATTR.findall(m.group(1)))
        target = a.get("path") or a.get("uid")
        if "id" in a and target:
            ids[a["id"]] = target
    for m in re.finditer(r'^\[node\b([^\]]*)\]((?:\n(?!\[).*)*)', text, re.M):
        if "parent=" in m.group(1):
            return None
        s = re.search(r'^script = ExtResource\("([^"]+)"\)', m.group(2), re.M)
        if s and s.group(1) in ids:
            return resolve(ids[s.group(1)], res)
        return None
    return None
