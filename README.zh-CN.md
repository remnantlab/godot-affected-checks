# godot-affected-checks

[English](README.md) · [한국어](README.ko.md) · **简体中文** · [日本語](README.ja.md)

只运行改动能影响到的 Godot 测试。

`godot-checks` 把项目读成一张依赖图（GDScript、场景、资源、自动加载、`class_name`），
找出能触及改动文件的测试，并以 headless 方式运行：普通检查脚本、
[GUT](https://github.com/bitwes/Gut) 测试和 [gdUnit4](https://github.com/godot-gdunit-labs/gdUnit4)
测试套件可以一起运行。

## 为什么做这个

- **检查多了就慢。** 一个项目有一百个左右的 headless 检查时，每次改动都要等几分钟，
  而其中大部分和改动毫无关系。
- **Godot 不会把脚本错误反映到退出码上。** 运行时出错后，引擎只停下那一个函数，其余照常
  运行。方法坏了，检查仍可能打印"全部通过"并以 0 退出。GUT（4.5+）和 gdUnit4（需开启）
  能在各自的测试里发现这一点；`godot-checks` 则对它运行的每个脚本都能发现。卡住、崩溃、
  或始终没有输出结果的运行也算失败。
- **用了自动加载，`godot --script` 就会出问题。** 像 `Score.add(1)` 这样引用自动加载名字的
  脚本，用 `--script` 运行时连编译都过不了，因为引擎还没注册自动加载。这里通过一个小的
  运行场景来跑检查，所以游戏会先按正常方式启动。

## 安装

```
pip install godot-affected-checks        # 或者：uv tool install godot-affected-checks
```

需要 Python 3.11 以上。Godot 4 可执行文件可以通过环境变量 `GODOT`、`PATH` 中的 `godot`，
或配置文件里的 `godot = "..."` 指定。用 `godot-checks doctor` 查看找到了什么。
想用内置的检查基类，在项目里运行 `godot-checks init`：它会把插件复制到
`addons/godot_checks/`，并生成第一个检查文件。

## "受影响"是什么意思

只要沿着"使用"关系，无论经过多少层能到达改动的文件，这个测试就会被选中。

| 关系（A 使用 B） | 例子 |
|---|---|
| res:// 路径 | `preload("res://enemy.tscn")`、`load(...)`、`"res://data/items.json"` |
| 场景 / 资源 | `.tscn` / `.tres` 里的 `ext_resource`（路径或 `uid://`） |
| 自动加载 | `Score.add(1)` → 自动加载的脚本（若是场景则为其根脚本） |
| class_name | `Enemy.new()`、`var e: Enemy`、`extends Enemy` |
| extends 路径 | `extends "res://base.gd"` |

例如改动 `data/items.json`，会运行加载 `main.tscn` 的检查：`main.tscn` 的根脚本 preload 了
`items.gd`，而 `items.gd` 读取这个 JSON。反过来，改动文件自己用到的东西不会重跑，因为它们
没变。用 `godot-checks why <检查> <文件>` 可以看到这条关系链。

**什么时候会全部运行：** `project.godot` 改了；或者改动的非脚本文件没有在任何地方以字面
路径出现（说明它是以依赖图跟不上的方式读取的，比如运行时拼出的路径）。通过无类型变量或
`call("名字")` 的调用不会被跟踪，不过文件级的关系通常已经覆盖了它们；解析失败的脚本会改为
收集正文里的所有名字。建议开发时用 `--affected`，CI 里跑全部。

`doctor` 会列出所有路径在运行时才拼出来的 `load()`、`preload()`、`change_scene_to_file()`
和 `FileAccess.open()`，这些就是 `--affected` 可能漏掉的地方。`why` 在找不到关系链时，会列出
该检查能触及的这类调用。

## 命令

```
godot-checks run                      # 全部
godot-checks run enemy player         # check_enemy.gd、test_player.gd、player_test.gd ...
godot-checks run --affected           # 只跑未提交改动能触及的
godot-checks run --affected --base origin/main   # 再加上 main 之后的提交
godot-checks run --strict             # 引擎的 ERROR: 行和退出时的泄漏也算失败
godot-checks run --junit report.xml   # 给 CI 用的 JUnit XML
godot-checks run --shard 2/4          # 分成 4 份中的第 2 份（CI 并行）
godot-checks run --shard 2/4 --timings checks/timings.json   # 按耗时均分
godot-checks run --watch              # 每次保存后重跑受影响的检查
godot-checks run --failed-first       # 先跑上次失败的
godot-checks untested                 # 没有任何检查触及的脚本
godot-checks affected                 # 会跑什么；若全部运行，说明原因
godot-checks why checks/check_player.gd data/items.json
godot-checks graph [--json]
godot-checks doctor
```

只要有一个失败，退出码就是 1。在 GitHub Actions 中，运行结果表会写到任务摘要页面
（`$GITHUB_STEP_SUMMARY`），失败的排在前面。失败列表保存在 `.godot/godot-checks-last.json`，
由 `--failed-first` 读取。

`--timings 文件` 记录每个检查文件耗时多少秒。带上这个选项运行时文件会更新，`--shard` 就会
按耗时而不是按数量均分，避免一个慢检查拖住某一份。所有 CI 任务必须读同一个文件才能切出
相同的份，所以请提交这个文件。文件里没有的新检查按中位数计算。

## 编写检查

```gdscript
extends GodotCheck

func run() -> void:
    var e := Enemy.new()
    expect(not e.hit(1), "挨一下还能撑住")
    expect_eq(e.hp, 2, "生命值减 1")
```

辅助方法：`expect`、`expect_eq`、`expect_near`、`frames(n)`、`seconds(t)`、`spawn(path)`。
自己打印 `failures: N` 的旧式 `extends SceneTree` 脚本也照样通过 `--script` 运行。源码里出现
`user://` 的检查会逐个运行，以免存档文件互相冲突。

## 其他

- **GUT / gdUnit4：** 按文件名（`test_*.gd`、`*_test.gd`）找到并放进依赖图。只运行被选中的，
  每个框架用一个 Godot 进程，并读取 JUnit 结果。
- **配置：** `godot-checks.toml` 或 `pyproject.toml` 里的 `[tool.godot-checks]`。各个键见
  [英文 README](README.md#configuration)。
- **graphify 扩展：** 让 [graphify](https://github.com/Graphify-Labs/graphify) 能读 GDScript，
  沿自动加载、class_name 和有类型的局部变量把调用连起来。
  先 `uv tool install graphifyy --with godot-affected-checks`，
  再 `uv tool run --from graphifyy godot-checks-graphify install`。
- **性能测试：** `bench.gd` 生成 N 个场景实例，测量平均、中位数、99% 和最差帧时间。
- **AI 代理（MCP）：** `godot-checks-mcp` 提供 run_checks、affected_checks、why、untested、
  doctor 工具。`pip install "godot-affected-checks[mcp]"`。
- **C#：** 按 `.cs` 文件用到的类型名和 `res://` 路径建立关系（用模式匹配，不是解析器）。
- **Claude Code：** `hooks/claude-session-start.sh` 会在云端会话里装好 uv、本包和校验过
  校验和的 Godot，并设置 `GODOT`。

## 许可证

MIT
