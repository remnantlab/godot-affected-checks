"""MCP server: lets an AI coding agent run checks, see what a change reaches, and why.

    pip install "godot-affected-checks[mcp]"
    claude mcp add godot-checks -- godot-checks-mcp

Each tool takes the Godot project's path (default: the server's working directory)
and returns the same text the CLI prints.
"""
from __future__ import annotations

import contextlib
import io

try:
    from mcp.server import MCPServer            # mcp 2.x
except ImportError:  # pragma: no cover - mcp 1.x
    from mcp.server.fastmcp import FastMCP as MCPServer

from .cli import main as cli_main

server = MCPServer("godot-checks")


def _cli(*argv: str) -> str:
    out = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = cli_main(list(argv))
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            if e.code and not isinstance(e.code, int):
                print(e.code)
    text = out.getvalue().strip()
    return f"{text}\n(exit {code})" if code else text


@server.tool()
def run_checks(project: str = ".", names: list[str] | None = None, affected: bool = False,
               base: str | None = None, files: list[str] | None = None, strict: bool = False,
               failed_first: bool = False) -> str:
    """Run the project's checks headless. affected=True runs only what the current
    git changes (or `files`) reach; `base` adds commits since that ref; failed_first
    starts with what failed last time."""
    argv = ["-C", project, "run", *(names or [])]
    if affected:
        argv.append("--affected")
    if base:
        argv += ["--base", base]
    if files:
        argv += ["--files", *files]
    if strict:
        argv.append("--strict")
    if failed_first:
        argv.append("--failed-first")
    return _cli(*argv)


@server.tool()
def scan(project: str = ".", warnings: bool = False, smoke: bool = True) -> str:
    """Without any tests: import the project, compile every script of its own and run
    every scene for a few frames, failing on what Godot would let exit 0."""
    argv = ["-C", project, "scan"]
    if warnings:
        argv.append("--warnings")
    if not smoke:
        argv.append("--no-smoke")
    return _cli(*argv)


@server.tool()
def affected_checks(project: str = ".", base: str | None = None, files: list[str] | None = None) -> str:
    """List the checks a change reaches, without running them."""
    argv = ["-C", project, "affected"]
    if base:
        argv += ["--base", base]
    if files:
        argv += ["--files", *files]
    return _cli(*argv)


@server.tool()
def why(check: str, changed: str, project: str = ".") -> str:
    """Show the chain of uses from a check to a file."""
    return _cli("-C", project, "why", check, changed)


@server.tool()
def untested(project: str = ".") -> str:
    """List scripts no check or test reaches."""
    return _cli("-C", project, "untested")


@server.tool()
def doctor(project: str = ".") -> str:
    """Show the Godot binary, the project, and what checks were found."""
    return _cli("-C", project, "doctor")


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
