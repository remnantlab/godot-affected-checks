"""Read one .gd file into what it declares and what it reaches.

Built on tree-sitter-gdscript. The parse is per file and knows nothing about
the rest of the project; `project.py` resolves the names it collects.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

import tree_sitter as ts
import tree_sitter_gdscript as tsg


@lru_cache(maxsize=1)
def _parser() -> ts.Parser:
    return ts.Parser(ts.Language(tsg.language()))


@dataclass
class Symbol:
    kind: str           # func, signal, const, enum, class, var
    name: str
    line: int
    scope: str = ""     # inner class name, "" for the script itself
    static: bool = False


@dataclass
class Call:
    receiver: str | None   # `Combat` in Combat.hit(); None for a bare hit()
    name: str
    line: int
    caller: str | None     # enclosing func, None at script level
    scope: str = ""
    receiver_type: str | None = None   # a typed local's declared type


@dataclass
class Script:
    class_name: str | None = None
    extends: str | None = None          # a type name, or a res:// path
    symbols: list[Symbol] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    names: dict[str, int] = field(default_factory=dict)   # identifier -> first line
    paths: dict[str, int] = field(default_factory=dict)   # res:// string -> first line
    uses: list[tuple[str | None, str, int]] = field(default_factory=list)  # (func, name, line)
    errors: bool = False                 # tree-sitter found a syntax error
    dynamic: list[tuple[int, str]] = field(default_factory=list)  # (line, call) loads by computed path


# Calls that take a resource path. A first argument that is not a plain string is a
# path built at run time, so the graph cannot follow it.
_LOADERS = {"load", "preload", "load_threaded_request", "change_scene_to_file"}
_CONST = re.compile(r"(?:^|\.)[A-Z][A-Z0-9_]*$")


def _note_dynamic(name: str, receiver: str | None, args: ts.Node | None, out: Script) -> None:
    if not (name in _LOADERS or (name == "open" and receiver == "FileAccess")):
        return
    first = args.named_children[0] if args is not None and args.named_children else None
    if first is None or first.type == "string":
        return
    text = _text(first)
    # shortcut: an ALL_CAPS name is taken for a const whose string is already in the graph;
    # a const built from a variable slips through. Resolve consts if that ever bites.
    if first.type in ("identifier", "attribute") and _CONST.search(text):
        return
    call = f"{receiver}.{name}" if receiver else name
    out.dynamic.append((_line(first), f"{call}({text[:60]})"))


def _text(node: ts.Node) -> str:
    return node.text.decode("utf-8", "replace")


def _string_value(node: ts.Node) -> str:
    raw = _text(node)
    if raw[:3] in ('"""', "'''"):
        return raw[3:-3]
    if raw[:1] in "\"'":
        return raw[1:-1]
    if raw[:2] in ('&"', '^"'):        # StringName and NodePath literals
        return raw[2:-1]
    return raw


def _type_name(node: ts.Node | None) -> str | None:
    """`Array[Enemy]` and `Enemy` both give the outermost useful name."""
    if node is None:
        return None
    ident = node if node.type == "identifier" else None
    if ident is None:
        for child in node.named_children:
            if child.type in ("identifier", "type"):
                return _type_name(child)
            if child.type == "subscript":       # Array[Enemy] -> Enemy
                inner = [c for c in child.named_children if c.type in ("identifier", "type")]
                return _type_name(inner[-1]) if inner else None
        return None
    return _text(ident)


def parse(source: str | bytes) -> Script:
    data = source.encode("utf-8") if isinstance(source, str) else source
    tree = _parser().parse(data)
    out = Script(errors=tree.root_node.has_error)
    _walk(tree.root_node, out, scope="", func=None, locals_={})
    return out


def _line(node: ts.Node) -> int:
    return node.start_point[0] + 1


def _walk(node: ts.Node, out: Script, scope: str, func: str | None,
          locals_: dict[str, str]) -> None:
    t = node.type

    if t == "class_name_statement":
        name = node.child_by_field_name("name")
        if name is not None and not scope:
            out.class_name = _text(name)
        return

    if t == "extends_statement":
        for child in node.named_children:
            if child.type == "string":
                path = _string_value(child)
                if not scope:
                    out.extends = path
                out.paths.setdefault(path, _line(node))
            elif child.type == "type":
                name = _type_name(child)
                if name and not scope:
                    out.extends = name
                if name:
                    out.names.setdefault(name, _line(node))
        return

    if t == "class_definition":
        name = node.child_by_field_name("name")
        inner = _text(name) if name is not None else "?"
        out.symbols.append(Symbol("class", inner, _line(node), scope))
        ext = node.child_by_field_name("extends")
        if ext is not None:
            base = _type_name(ext)
            if base:
                out.names.setdefault(base, _line(ext))
        body = node.child_by_field_name("body")
        if body is not None:
            for child in body.children:
                _walk(child, out, inner, None, {})
        return

    if t in ("function_definition", "constructor_definition"):
        name = node.child_by_field_name("name")
        fname = _text(name) if name is not None else "_init"
        static = any(c.type == "static_keyword" for c in node.children)
        out.symbols.append(Symbol("func", fname, _line(node), scope, static))
        own: dict[str, str] = {}
        params = node.child_by_field_name("parameters")
        if params is not None:
            for p in params.named_children:
                if p.type in ("typed_parameter", "typed_default_parameter"):
                    ident = next((c for c in p.named_children if c.type == "identifier"), None)
                    typ = _type_name(p.child_by_field_name("type") or
                                     next((c for c in p.named_children if c.type == "type"), None))
                    if ident is not None and typ:
                        own[_text(ident)] = typ
                        out.names.setdefault(typ, _line(p))
        ret = node.child_by_field_name("return_type")
        if ret is not None:
            typ = _type_name(ret)
            if typ:
                out.names.setdefault(typ, _line(ret))
        body = node.child_by_field_name("body")
        if body is not None:
            for child in body.children:
                _walk(child, out, scope, fname, own)
        return

    if t == "signal_statement":
        name = node.child_by_field_name("name")
        if name is not None:
            out.symbols.append(Symbol("signal", _text(name), _line(node), scope))
        return

    if t == "enum_definition":
        name = node.child_by_field_name("name")
        if name is not None:
            out.symbols.append(Symbol("enum", _text(name), _line(node), scope))
        return

    if t in ("const_statement", "variable_statement"):
        name = node.child_by_field_name("name")
        typ = _type_name(node.child_by_field_name("type"))
        value = node.child_by_field_name("value")
        if typ is None and value is not None:
            typ = _constructed_type(value)
        if name is not None:
            vname = _text(name)
            if func is not None and t == "variable_statement":
                if typ:
                    locals_[vname] = typ
            else:
                kind = "const" if t == "const_statement" else "var"
                out.symbols.append(Symbol(kind, vname, _line(node), scope,
                                          static=any(c.type == "static_keyword" for c in node.children)))
        if typ:
            out.names.setdefault(typ, _line(node))
        for child in node.children:
            if child is not name:
                _walk(child, out, scope, func, locals_)
        return

    if t == "string":
        value = _string_value(node)
        if value.startswith("res://"):
            out.paths.setdefault(value, _line(node))
        return

    if t == "attribute":
        _attribute(node, out, scope, func, locals_)
        return

    if t == "call":
        callee = node.named_children[0] if node.named_children else None
        if callee is not None and callee.type == "identifier":
            out.calls.append(Call(None, _text(callee), _line(node), func, scope))
            _note_dynamic(_text(callee), None, node.named_children[1] if len(node.named_children) > 1 else None, out)
        for child in node.named_children[1:]:
            _walk(child, out, scope, func, locals_)
        return

    if t == "identifier":
        name = _text(node)
        out.names.setdefault(name, _line(node))
        out.uses.append((func, name, _line(node)))
        return

    for child in node.children:
        _walk(child, out, scope, func, locals_)


def _constructed_type(value: ts.Node) -> str | None:
    """`Enemy.new()` -> Enemy; `preload(...).new()` and the rest -> None."""
    if value.type == "attribute" and value.named_children:
        head = value.named_children[0]
        last = value.named_children[-1]
        if (head.type == "identifier" and last.type == "attribute_call"
                and last.named_children and _text(last.named_children[0]) == "new"):
            return _text(head)
    return None


def _attribute(node: ts.Node, out: Script, scope: str, func: str | None,
               locals_: dict[str, str]) -> None:
    """`a.b.c(x)`: the head is a name, each `attribute_call` a call on the part before it."""
    parts = node.named_children
    if not parts:
        return
    head = parts[0]
    receiver: str | None = None
    if head.type == "identifier":
        receiver = _text(head)
        out.names.setdefault(receiver, _line(head))
        out.uses.append((func, receiver, _line(head)))
    else:
        _walk(head, out, scope, func, locals_)
    for i, part in enumerate(parts[1:], start=1):
        if part.type == "attribute_call":
            ident = part.named_children[0] if part.named_children else None
            if ident is not None and ident.type == "identifier":
                # Only the first link names a known receiver: a.b().c() calls c on
                # whatever b returned, which a parse cannot know.
                rec = receiver if i == 1 else None
                out.calls.append(Call(rec, _text(ident), _line(part), func, scope,
                                      locals_.get(rec) if rec else None))
                _note_dynamic(_text(ident), rec,
                              part.named_children[1] if len(part.named_children) > 1 else None, out)
            for arg in part.named_children[1:]:
                _walk(arg, out, scope, func, locals_)
        elif part.type == "identifier" and i == 1 and receiver is not None:
            # Enum.VALUE or Autoload.CONST: a read, kept as a use of the member.
            out.uses.append((func, f"{receiver}.{_text(part)}", _line(part)))
        else:
            _walk(part, out, scope, func, locals_)
