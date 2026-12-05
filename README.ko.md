# godot-affected-checks

[English](README.md) · **한국어** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)

바꾼 코드가 닿는 Godot 테스트만 골라서 돌립니다.

`godot-checks`는 프로젝트를 의존 그래프로 읽습니다(GDScript, 장면, 리소스, 자동 로드,
`class_name`). 그리고 바꾼 파일에 닿는 테스트를 골라 headless로 돌립니다. 일반 검사
스크립트, [GUT](https://github.com/bitwes/Gut) 테스트, [gdUnit4](https://github.com/godot-gdunit-labs/gdUnit4)
스위트를 함께 돌릴 수 있습니다.

## 왜 만들었나요

- **검사가 많으면 느립니다.** headless 검사가 100개쯤 되면 고칠 때마다 몇 분씩 걸립니다.
  그중 대부분은 바꾼 곳과 아무 관계가 없습니다.
- **Godot은 스크립트 오류를 종료 코드에 드러내지 않습니다.** 실행 중 오류가 나면 그
  함수만 멈추고 나머지는 계속 돕니다. 메서드가 망가져도 검사는 "모두 통과"를 찍고 0으로
  끝날 수 있습니다. GUT(4.5+)와 gdUnit4(설정 필요)는 자기 테스트 안에서는 이를 잡아냅니다.
  `godot-checks`는 자기가 돌리는 모든 스크립트에서 잡아냅니다. 멈추거나, 죽거나, 결과를
  끝내 출력하지 않은 실행도 실패로 처리합니다.
- **자동 로드를 쓰면 `godot --script`가 깨집니다.** `Score.add(1)`처럼 자동 로드 이름을
  쓰는 스크립트는 `--script`로 돌리면 컴파일부터 되지 않습니다. 엔진이 아직 자동 로드를
  등록하지 않았기 때문입니다. 여기서는 작은 실행 장면으로 검사를 돌리기 때문에 게임이
  평소처럼 먼저 시작됩니다.

## 설치

```
pip install godot-affected-checks        # 또는: uv tool install godot-affected-checks
```

Python 3.11 이상이 필요합니다. Godot 4 실행 파일은 `GODOT` 환경 변수, `PATH`의 `godot`,
설정 파일의 `godot = "..."` 중 하나로 알려 주면 됩니다. 무엇을 찾았는지는
`godot-checks doctor`로 확인할 수 있습니다. 검사 기본 클래스를 쓰려면 프로젝트에서
`godot-checks init`을 실행하세요. 애드온을 `addons/godot_checks/`에 복사하고 첫 검사
파일을 만들어 줍니다.

## "영향받는다"의 뜻

바꾼 파일까지 "쓴다" 연결이 몇 단계든 이어지면 그 테스트를 고릅니다.

| 연결 (A가 B를 씀) | 예 |
|---|---|
| res:// 경로 | `preload("res://enemy.tscn")`, `load(...)`, `"res://data/items.json"` |
| 장면 / 리소스 | `.tscn` / `.tres`의 `ext_resource` (경로 또는 `uid://`) |
| 자동 로드 | `Score.add(1)` → 자동 로드 스크립트 (장면이면 루트 스크립트) |
| class_name | `Enemy.new()`, `var e: Enemy`, `extends Enemy` |
| extends 경로 | `extends "res://base.gd"` |

예를 들어 `data/items.json`을 바꾸면 `main.tscn`을 띄우는 검사가 돕니다. `main.tscn`의
루트 스크립트가 `items.gd`를 preload하고, `items.gd`가 그 JSON을 읽기 때문입니다.
반대로 바꾼 파일이 가져다 쓰는 쪽은 다시 돌리지 않습니다. 그쪽은 바뀌지 않았으니까요.
연결 경로는 `godot-checks why <검사> <파일>`로 볼 수 있습니다.

**전체를 돌리는 경우:** `project.godot`이 바뀌었을 때, 또는 바뀐 비스크립트 파일을
어떤 파일도 글자 그대로의 경로로 부르지 않을 때입니다. 후자는 실행 중에 만든 경로처럼
그래프가 따라갈 수 없는 방식으로 읽는다는 뜻입니다. 타입 없는 변수나 `call("이름")`으로
부르는 호출은 따라가지 않습니다. 다만 대개는 파일 단위 연결이 이미 잡고 있고, 문법 분석에
실패한 파일은 본문의 이름을 전부 모아서 대신 씁니다. 작업 중에는 `--affected`를 쓰고,
CI에서는 전체를 돌리는 것을 권합니다.

`doctor`는 경로를 실행 중에 만드는 `load()`, `preload()`, `change_scene_to_file()`,
`FileAccess.open()`을 모두 보여 줍니다. `--affected`가 놓칠 수 있는 곳입니다. `why`는
연결을 찾지 못했을 때, 그 검사가 닿는 곳 중 이런 호출을 보여 줍니다.

## 명령

```
godot-checks run                      # 전부
godot-checks run enemy player         # check_enemy.gd, test_player.gd, player_test.gd ...
godot-checks run --affected           # 커밋하지 않은 변경이 닿는 것만
godot-checks run --affected --base origin/main   # + main 이후 커밋까지
godot-checks run --strict             # 엔진 ERROR: 줄과 종료 시 누수도 실패로
godot-checks run --junit report.xml   # CI용 JUnit XML
godot-checks run --shard 2/4          # 4조각 중 2번째 (CI 병렬)
godot-checks run --shard 2/4 --timings checks/timings.json   # 걸리는 시간이 고르게
godot-checks run --watch              # 저장할 때마다 영향받는 것을 다시 돌림
godot-checks run --failed-first       # 지난번에 실패한 것부터
godot-checks untested                 # 어떤 검사도 닿지 않는 스크립트
godot-checks affected                 # 무엇이 돌지, 전체라면 왜인지
godot-checks why checks/check_player.gd data/items.json
godot-checks graph [--json]
godot-checks doctor
```

하나라도 실패하면 종료 코드는 1입니다. GitHub Actions에서는 실행 결과 표가 작업 요약
페이지(`$GITHUB_STEP_SUMMARY`)에 실패한 것부터 남습니다. 실패한 목록은
`.godot/godot-checks-last.json`에 저장되고, `--failed-first`가 이 파일을 읽습니다.

`--timings 파일`은 검사 파일마다 걸린 시간(초)을 저장합니다. 이 옵션을 주고 돌리면 파일이
갱신되고, `--shard`는 개수가 아니라 걸리는 시간이 고르게 나눕니다. 느린 검사 하나 때문에
한 조각만 늦게 끝나는 일을 막아 줍니다. 모든 CI 작업이 같은 파일을 읽어야 같은 조각이
나오므로 이 파일은 커밋해 두세요. 파일에 없는 새 검사는 중간값으로 계산합니다.

## 검사 쓰기

```gdscript
extends GodotCheck

func run() -> void:
    var e := Enemy.new()
    expect(not e.hit(1), "한 대는 버틴다")
    expect_eq(e.hp, 2, "체력이 1 준다")
```

도우미: `expect`, `expect_eq`, `expect_near`, `frames(n)`, `seconds(t)`, `spawn(path)`.
`failures: N`을 직접 찍는 예전 방식의 `extends SceneTree` 스크립트도 `--script`로 그대로
돌아갑니다. 소스에 `user://`가 들어 있는 검사는 저장 파일이 겹치지 않도록 하나씩 돕니다.

## 그 밖에

- **GUT / gdUnit4:** 파일 이름(`test_*.gd`, `*_test.gd`)으로 찾아서 그래프에 넣습니다.
  골라진 것만 프레임워크마다 Godot 프로세스 하나로 돌리고, JUnit 결과를 읽습니다.
- **설정:** `godot-checks.toml` 또는 `pyproject.toml`의 `[tool.godot-checks]`를 씁니다.
  키 목록은 [영어 README](README.md#configuration)에 있습니다.
- **graphify 확장:** [graphify](https://github.com/Graphify-Labs/graphify)가 GDScript를
  읽게 해 줍니다. 자동 로드, class_name, 타입 있는 지역 변수를 따라 호출을 잇습니다.
  `uv tool install graphifyy --with godot-affected-checks`를 실행한 다음
  `uv tool run --from graphifyy godot-checks-graphify install`을 실행하세요.
- **성능 측정:** `bench.gd`는 장면을 N개 띄워서 평균, 중앙값, 99%, 최악 프레임 시간을
  잽니다.
- **AI 에이전트 (MCP):** `godot-checks-mcp`가 run_checks, affected_checks, why, untested,
  doctor 도구를 제공합니다. `pip install "godot-affected-checks[mcp]"`로 설치합니다.
- **C#:** `.cs` 파일이 쓰는 타입 이름과 `res://` 경로로 연결합니다(파서가 아니라 패턴으로
  읽습니다).
- **Claude Code:** `hooks/claude-session-start.sh`가 클라우드 세션에 uv, 이 패키지,
  체크섬을 확인한 Godot을 설치하고 `GODOT`을 설정해 줍니다.

## 라이선스

MIT
