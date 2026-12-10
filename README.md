# godot-affected-checks

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/remnantlab/godot-affected-checks/main/docs/logo-dark.png"><img src="https://raw.githubusercontent.com/remnantlab/godot-affected-checks/main/docs/logo.png" alt="godot-affected-checks" width="320"></picture></p>

**English** · [한국어](https://github.com/remnantlab/godot-affected-checks/blob/main/README.ko.md) · [简体中文](https://github.com/remnantlab/godot-affected-checks/blob/main/README.zh-CN.md) · [日本語](https://github.com/remnantlab/godot-affected-checks/blob/main/README.ja.md)

Keep Godot CI from passing a broken project.

Godot exits 0 over a script that does not compile, an editor plugin that fails
to load, and a scene that errors in `_ready()`. `godot-checks` reads the log
instead of trusting the exit code, and works at three levels:

- **`scan`, no tests needed.** Imports the project, compiles every script of
  its own and runs every scene for a few frames.
- **`run`, your tests.** Plain check scripts, [GUT](https://github.com/bitwes/Gut)
  tests and [gdUnit4](https://github.com/godot-gdunit-labs/gdUnit4) suites, side by
  side. `--affected` runs only the ones a change can reach, through a dependency
  graph of GDScript, scenes, resources, autoloads and `class_name`s.
- **Snapshots and tables.** Save a value once and fail when it changes, or keep
  expected values in a spreadsheet-style table instead of in code.

```
$ godot-checks scan
ok   import                                      0 ok     4.3s
ok   compile (10 scripts)                       10 ok     1.4s
ok   smoke res://scenes/main.tscn                0 ok     0.3s
ok   smoke res://scenes/npc.tscn                 0 ok     0.3s

4 of 4 runs passed

$ godot-checks run --affected
2 changed file(s)
ok   res://checks/check_enemy.gd                 8 ok     0.3s
ok   res://checks/check_player.gd                1 ok     0.3s
ok   gdUnit4 (1 suites)                          1 ok     2.9s

3 of 3 runs passed
```

## Why

- **Most Godot projects have no tests, and Godot does not fail on its own.**
  `godot --import` exits 0 over a plugin that does not compile; a script nothing
  loads is never compiled at all. `scan` loads everything once and reads the log.
- **Big suites are slow.** A project with a hundred headless checks spends minutes
  on every change. Most of them cannot see the change at all.
- **Godot hides script errors from exit codes.** After a GDScript runtime error the
  engine stops that one function and carries on; a check can print "all passed"
  and exit 0 over a broken method. GUT (4.5+) and gdUnit4 (opt-in) catch this
  inside their own tests. `godot-checks` catches it for any script it runs, and
  also fails a run that hangs, crashes, or never reports a result.
- **Autoloads break `godot --script`.** A script that names an autoload
  (`Score.add(1)`) does not compile under `--script`, because the engine has not
  registered autoloads yet. Checks here run from a small runner scene, so the game
  starts the normal way first.

## Install

```
pip install godot-affected-checks        # or: uv tool install godot-affected-checks
```

Python 3.11+. It needs a Godot 4 binary: set `GODOT`, put `godot` on `PATH`, or set
`godot = "..."` in the config; `godot-checks doctor` shows what it found.

To write checks with the built-in base class, run `godot-checks init` in the
project: it copies the addon to `addons/godot_checks/` and adds a first check.

## Scan: no tests needed

```
godot-checks scan                 # import, compile, smoke
godot-checks scan --warnings      # also fail on GDScript warnings that point at bugs
godot-checks scan --frames 30     # run each scene longer (default 10)
godot-checks scan --no-smoke      # import and compile only
```

- **import** runs `godot --import`, which loads the enabled editor plugins, and
  fails on script errors in its log. Files the import rewrites are put back.
- **compile** loads every `.gd` of the project's own (not `addons/`, not
  `ignore`d) with the game running, so autoload and `class_name` references
  resolve. `godot --check-only` is not used: it compiles without autoloads and
  fails sound scripts.
- **smoke** runs every `.tscn` of the project's own for a few frames, each in
  its own process, and fails on script errors, a crash or a hang. A scene that
  changes or quits the tree itself is fine.
- **--warnings** raises a short list of warnings to errors for the scan
  (unassigned variables, unreachable code, standalone expressions, missing
  `await`, ...), through a temporary `override.cfg`. It refuses to run if the
  project has its own `override.cfg`.

What `scan` cannot see: code that only runs on input, a timer or a later frame,
and results that are wrong without an error. That is what checks are for.

## What "affected" means

A test is picked when it reaches a changed file through any chain of uses, however
long:

| Edge (A uses B) | Example |
|---|---|
| res:// path | `preload("res://enemy.tscn")`, `load(...)`, `"res://data/items.json"` |
| scene / resource | an `ext_resource` in a `.tscn` / `.tres` (path or `uid://`) |
| autoload | `Score.add(1)` uses the autoload's script (or its scene's root script) |
| class_name | `Enemy.new()`, `var e: Enemy`, `extends Enemy` |
| extends path | `extends "res://base.gd"` |

So a change to `data/items.json` runs the check that spawns `main.tscn`, whose
root script preloads `items.gd`, which reads the JSON. What the changed file
itself uses is not re-run: it did not change.

`godot-checks why <check> <file>` prints the chain.

**When it runs everything instead:** `project.godot` changed, or a changed
non-script file is not named anywhere by a literal path (it is read some way the
graph cannot follow, such as a path built at runtime). Calls through untyped
variables or `call("name")` are not followed; file-level edges usually cover them
anyway, and where a script fails to parse its names are collected from the raw
text instead. Use `--affected` while working and the full suite in CI.

`doctor` lists every `load()`, `preload()`, `change_scene_to_file()` and
`FileAccess.open()` whose path is built at runtime: those are where `--affected` is
blind. `why` lists the ones a check reaches when it finds no chain.

## Commands

```
godot-checks run                      # everything
godot-checks run enemy player         # check_enemy.gd, test_player.gd, player_test.gd ...
godot-checks run --affected           # what uncommitted changes reach
godot-checks run --affected --base origin/main   # ... plus commits since main
godot-checks run --affected --files scripts/enemy.gd
godot-checks run --strict             # also fail on engine ERROR: lines and leaks at exit
godot-checks run --junit report.xml   # JUnit XML for CI
godot-checks run --dry-run            # list, do not run
godot-checks run --shard 2/4          # slice 2 of 4, for parallel CI jobs
godot-checks run --shard 2/4 --timings checks/timings.json   # slices of even run time
godot-checks run --watch              # re-run what each save reaches, until Ctrl+C
godot-checks run --failed-first       # start with what failed last time
godot-checks run --update-snapshots   # save expect_snapshot values over the old
godot-checks scan                     # no tests needed: import, compile, smoke
godot-checks untested                 # scripts no check or test reaches
godot-checks affected                 # what would run, and why everything if so
godot-checks why checks/check_player.gd data/items.json
godot-checks graph [--json]           # the whole dependency graph
godot-checks init                     # copy the addon, write a first check
godot-checks doctor                   # Godot, project, what was found
```

Exit code 1 when anything failed. In GitHub Actions a table of the runs goes to
the job's summary page (`$GITHUB_STEP_SUMMARY`), failures first. What failed is
kept in `.godot/godot-checks-last.json` for `--failed-first`.

`--timings FILE` keeps seconds per check file; any run with it updates the file,
and `--shard` then splits by run time instead of by count, so one slow check does
not hold up a slice. Commit the file: every CI job must read the same one to cut
the same slices. A check missing from it counts as the median.

## Writing checks

```gdscript
# checks/check_enemy.gd
extends GodotCheck

func run() -> void:
    var e := Enemy.new()
    expect(not e.hit(1), "survives one hit")
    expect_eq(e.hp, 2, "loses one hp")
    var player: Node = await spawn("res://scenes/main.tscn")
    await frames(2)
    expect(player.attack(e), "the player can finish it")
```

Helpers: `expect`, `expect_eq`, `expect_near`, `expect_snapshot`, `table`,
`frames(n)`, `seconds(t)`, `spawn(path)`. Run one by hand:

```
godot --headless --path . res://addons/godot_checks/runner.tscn -- res://checks/check_enemy.gd
```

Older `extends SceneTree` scripts that print `failures: N` themselves still run,
through `--script`. A comment `--quit-after N` in a check's first lines sets its
frame limit.

### Snapshots and tables

```gdscript
expect_snapshot(Stats.for_level(10), "level 10 stats")

for row in table("res://checks/damage.tsv"):
    expect_eq(Combat.damage(row.attack, row.defense), row.expected, "damage %s" % row)
```

`expect_snapshot(value, name)` saves `value` to
`snapshots/<check>/<name>.txt` beside the check on the first run and compares
against it after that. When a change is meant, `godot-checks run
--update-snapshots` saves the new values; review the diff and commit them. With
the `CI` environment variable set, a missing snapshot fails instead of being
saved. A changed snapshot file counts as a change to its check for `--affected`.

`table(path)` reads a tab-separated file whose first line names the columns and
returns one dictionary per row, with numbers and `true`/`false` converted.
Tab-separated because Godot imports every `.csv` as a translation; cells copied
from a spreadsheet paste in as tabs.

Checks whose source mentions `user://` run one at a time, so they do not share
save files mid-run (`serial` in the config).

## GUT and gdUnit4

Install them as usual (`addons/gut`, `addons/gdUnit4`). `godot-checks` finds their
tests by file name (`test_*.gd` for GUT, `*_test.gd` / `*Test.gd` for gdUnit4),
puts them in the graph like any other script, and runs the picked ones in one
Godot process per framework, reading their JUnit output.

## Configuration

`godot-checks.toml` in the project root, or `[tool.godot-checks]` in
`pyproject.toml`. All keys are optional:

```toml
godot = "/path/to/godot"
ignore = [".godot/*", ".import/*", ".git/*", "addons/gut/*", "addons/gdUnit4/*"]
plain = ["checks/**/check_*.gd", "tools/check_*.gd"]
gut = ["test/**/test_*.gd", "tests/**/test_*.gd"]
gdunit = ["test/**/*_test.gd", "tests/**/*_test.gd", "test/**/*Test.gd", "tests/**/*Test.gd"]
timeout = 600              # seconds per run
jobs = 0                   # parallel runs; 0 = one per CPU
quit_after = 3000          # frame limit for checks without a header
strict = false
serial = ["user://"]       # regexes; matching checks run one at a time
restore_after_import = true  # undo what a first --import rewrites
```

A fresh checkout has no `.godot/` and no `class_name` resolves without it, so the
first run imports the project, then puts back `project.godot` and the `.import`
files the import rewrote.

## CI

```yaml
- uses: actions/setup-python@v5
  with: { python-version: "3.12" }
- run: pip install godot-affected-checks
- run: |
    curl -fsSLO https://github.com/godotengine/godot/releases/download/4.7.2-stable/Godot_v4.7.2-stable_linux.x86_64.zip
    unzip -q Godot_v4.7.2-stable_linux.x86_64.zip
    echo "GODOT=$PWD/Godot_v4.7.2-stable_linux.x86_64" >> "$GITHUB_ENV"
- run: godot-checks scan
- run: godot-checks run --junit report.xml
```

On pull requests, `godot-checks run --affected --base origin/${{ github.base_ref }}`
runs the part a branch can reach (fetch with `fetch-depth: 0`).

Or use this repository as an action, which installs Godot (checksum-verified) and
the tool on Linux, macOS or Windows runners:

```yaml
- uses: actions/checkout@v4
  with: { fetch-depth: 0 }
- uses: remnantlab/godot-affected-checks@v0
  with:
    affected: ${{ github.event_name == 'pull_request' }}
```

Inputs: `project`, `godot-version`, `affected`, `scan` (default `true`), `args`, `junit`.

### pre-commit

```yaml
- repo: https://github.com/remnantlab/godot-affected-checks
  rev: v0.2.1
  hooks:
    - id: godot-affected-checks
```

## graphify

[graphify](https://github.com/Graphify-Labs/graphify) turns a codebase into a
knowledge graph for AI assistants but reads no GDScript. This package carries an
extractor for it, built on the same parser: classes, functions, signals, consts,
enums, and calls resolved through autoloads, `class_name`s and typed locals.

```
uv tool install graphifyy --with godot-affected-checks
uv tool run --from graphifyy godot-checks-graphify install    # again after each graphify upgrade
graphify update .
graphify explain "hit"
```

graphify has no plugin hook yet ([#3180](https://github.com/Graphify-Labs/graphify/issues/3180)),
so the installer patches the installed package; `install --check` exits 1 when the
patch is gone. Tested with graphify 0.9.126.

## Benchmark

How many copies of a scene does this machine draw at your target frame rate?

```
godot --path . --script res://addons/godot_checks/bench.gd -- --scene res://npc.tscn --count 60 --csv bench.csv
```

Spawns the copies on rings, plays their animation (`--every K` advances each one
every Kth frame, `--frozen` stops it), and prints average, median, 99th percentile
and worst frame time. Vsync is off unless `--vsync`. Run it windowed.

## AI agents (MCP)

`godot-checks-mcp` is an MCP server with six tools: `run_checks` (all, by name,
or affected), `scan`, `affected_checks`, `why`, `untested` and `doctor`. An agent can run
what its edit reaches and read why a check was picked.

```
pip install "godot-affected-checks[mcp]"
claude mcp add godot-checks -- godot-checks-mcp
```

## Claude Code

`hooks/claude-session-start.sh` is a SessionStart hook for cloud sessions: it
installs uv, this package and a checksum-verified Godot Linux build, and exports
`GODOT`, so an agent can run `godot-checks run --affected` after each edit.

## Limits

- `scan` sees what loads and what runs in a scene's first frames. Code behind
  input or timers, and wrong results that raise no error, need checks.
- `smoke` runs each scene on its own, so a scene meant only as a child (one
  that reaches for its parent in `_ready()`) fails there; use `--no-smoke`.
- `import` and `smoke` let Godot write `.uid` files for scripts that lack them,
  as opening the editor would.

- The grammar ([tree-sitter-gdscript](https://pypi.org/project/tree-sitter-gdscript/))
  lags the newest syntax in places (one-line lambdas with `if`, non-ASCII
  identifiers); such files fall back to collecting every name in their text.
- C# is read with patterns, not a parser: a `.cs` file uses the types it names
  (declared in other `.cs` files, or GDScript `class_name`s) and the `res://` paths
  it mentions. Good enough to pick tests, not a C# call graph.
- Blind spots are found by call name: an ALL_CAPS argument is taken for a const
  whose string the graph already has, so `load(SCENE)` is not reported.
- Parsed scripts are cached in `.godot/godot-checks-cache.pickle` by file time and
  size (only when `.godot/` exists); delete it to start fresh.
- tree-sitter-gdscript publishes wheels for Linux x86_64, macOS arm64 and
  Windows x64; elsewhere pip builds it from source (a C compiler is needed).

## License

MIT

The logo is a hand-drawn take on the [Godot logo](https://godotengine.org/press/) by Andrea Calabró (CC BY 4.0). This project is not affiliated with or endorsed by the Godot Foundation.
