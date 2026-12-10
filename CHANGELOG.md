# Changelog

## 0.2.1

- Fixed: a changed file whose name is not ASCII (`몬스터.gd`, `café.gd`) was
  ignored when the project is in a subfolder of the repository, so the checks it
  reaches did not run. With the project at the top, every check ran instead.
- Fixed: the GitHub Action stopped with "unzip: command not found" on Windows
  runners that have no `unzip`.

## 0.2.0

Keep Godot CI from passing a broken project, with or without tests.

- `scan`: imports the project (fails on editor plugins that do not compile),
  compiles every script of the project's own with autoloads registered, and runs
  every scene for a few frames. `--warnings` raises bug-shaped GDScript warnings
  to errors; `--frames`, `--no-smoke`.
- `expect_snapshot(value, name)` and `run --update-snapshots`; a missing snapshot
  fails under `CI`. A changed snapshot counts as a change to its check.
- `table(path)` reads expected values from a tab-separated file.
- MCP server: `scan` tool.
- GitHub Action: `scan` input, on by default. A project that passed 0.1.0 can
  fail here; set `scan: false` to keep the old behaviour.

## 0.1.0

First release: dependency graph for GDScript, scenes, resources, autoloads and
class_names; `run`, `affected`, `why`, `graph`, `doctor`; plain checks through a
runner scene, GUT and gdUnit4; strict mode; JUnit output; graphify extractor;
benchmark scene; Claude Code session hook; `init`, `untested`, `--shard`,
`--watch`; parse cache; C# files in the graph; MCP server; GitHub Action and
pre-commit hook; blind-spot report in `doctor` and `why`; `--failed-first`;
GitHub Actions job summary; `--timings` for shards of even run time.
