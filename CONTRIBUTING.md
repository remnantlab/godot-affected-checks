# Contributing

Issues and pull requests are welcome, especially:

- GDScript the parser gets wrong (a file where `godot-checks doctor` reports
  parse errors, or a dependency `godot-checks why` misses). A minimal `.gd`
  snippet is the most useful bug report.
- Test frameworks or project layouts that are not found.
- Results from macOS and Linux machines.

## Setup

```
pip install -e ".[dev]"
pytest                      # unit tests; no Godot needed
GODOT=/path/to/godot pytest # plus end-to-end tests against a real Godot
```

The end-to-end tests run GUT and gdUnit4 cases when `example/addons/gut` and
`example/addons/gdUnit4` exist; CI downloads them (see `.github/workflows/ci.yml`).

The addon in `godot_checks/addon/` is copied into `example/addons/godot_checks/`;
a test fails if the two drift apart.
