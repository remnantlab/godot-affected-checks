# godot-affected-checks

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/remnantlab/godot-affected-checks/main/docs/logo-dark.png"><img src="https://raw.githubusercontent.com/remnantlab/godot-affected-checks/main/docs/logo.png" alt="godot-affected-checks" width="320"></picture></p>

[English](README.md) · [한국어](README.ko.md) · **简体中文** · [日本語](README.ja.md)

让坏掉的项目过不了 Godot CI。

Godot 遇到编译不过的脚本、加载失败的编辑器插件、在 `_ready()` 里报错的场景，照样以退出码 0
结束。`godot-checks` 不看退出码，而是读日志，分三层检查：

- **`scan`，不需要测试。** 导入项目，编译项目自己的所有脚本，并把每个场景运行几帧。
- **`run`，已有的测试。** 普通检查脚本、[GUT](https://github.com/bitwes/Gut) 测试和 [gdUnit4](https://github.com/godot-gdunit-labs/gdUnit4) 测试套件可以一起运行。加上
  `--affected`，会沿着由 GDScript、场景、资源、自动加载和 `class_name` 构成的依赖图，只运行
  改动能影响到的部分。
- **快照和表格。** 把一个值保存一次，之后变了就失败；或者把期望值写在类似电子表格的表里，
  而不是写在代码里。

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

## 为什么做这个

- **大多数 Godot 项目没有测试，而 Godot 自己不会失败。** 插件编译不过，`godot --import`
  也以 0 结束；没有任何地方加载的脚本根本不会被编译。`scan` 把所有东西都加载一遍，然后读日志。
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

## scan：不需要测试

```
godot-checks scan                 # 导入、编译、运行场景
godot-checks scan --warnings      # 指向 bug 的 GDScript 警告也算失败
godot-checks scan --frames 30     # 每个场景多跑一会儿（默认 10）
godot-checks scan --no-smoke      # 只导入和编译
```

- **import** 运行 `godot --import`，启用的编辑器插件这时也会加载；日志里有脚本错误就算失败。
  导入改写的文件会被还原。
- **compile** 在游戏运行的状态下加载项目自己的所有 `.gd`（不含 `addons/` 和 `ignore` 里的），
  所以自动加载和 `class_name` 都能正确解析。不用 `godot --check-only`：它不带自动加载编译，
  会把正常的脚本也判为失败。
- **smoke** 把项目自己的每个 `.tscn` 各用一个进程运行几帧，遇到脚本错误、崩溃或卡住就算失败。
  场景自己切换或退出没关系。
- **--warnings** 通过临时的 `override.cfg` 把一小部分警告（未赋值的变量、不可达代码、单独的
  表达式、漏掉的 `await` 等）提升为错误。项目里已有 `override.cfg` 时拒绝运行。

`scan` 看不到的：只在输入、计时器或之后的帧里运行的代码，以及没有报错但结果不对的情况。
这些要靠检查。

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
godot-checks run --update-snapshots   # 重新保存 expect_snapshot 的值
godot-checks scan                     # 不需要测试：导入、编译、运行场景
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

辅助方法：`expect`、`expect_eq`、`expect_near`、`expect_snapshot`、`table`、`frames(n)`、`seconds(t)`、`spawn(path)`。
自己打印 `failures: N` 的旧式 `extends SceneTree` 脚本也照样通过 `--script` 运行。源码里出现
`user://` 的检查会逐个运行，以免存档文件互相冲突。

### 快照和表格

```gdscript
expect_snapshot(Stats.for_level(10), "level 10 stats")

for row in table("res://checks/damage.tsv"):
    expect_eq(Combat.damage(row.attack, row.defense), row.expected, "damage %s" % row)
```

`expect_snapshot(值, 名字)` 第一次运行时把值保存到检查旁边的 `snapshots/<检查>/<名字>.txt`，
之后就和保存的值比较。如果是有意的改动，用 `godot-checks run --update-snapshots` 保存新值，
看过差异后再提交。设置了 `CI` 环境变量时，缺少快照会直接失败而不是保存。快照文件变了，
`--affected` 会把它当作对应检查的改动。

`table(路径)` 读取第一行是列名的制表符分隔文件，每行返回一个字典，数字和 `true`/`false`
会自动转换。之所以用制表符，是因为 Godot 会把所有 `.csv` 当作翻译文件导入；从电子表格复制
的单元格粘贴出来正好是制表符分隔。

## 其他

- **GUT / gdUnit4：** 按文件名（`test_*.gd`、`*_test.gd`）找到并放进依赖图。只运行被选中的，
  每个框架用一个 Godot 进程，并读取 JUnit 结果。
- **CI：** 把本仓库当作 GitHub Action（`remnantlab/godot-affected-checks@v0`）使用，会安装
  Godot（已核对校验和）和本工具，并运行 `scan` 和检查。`scan` 输入默认开启。示例见
  [英文 README](README.md#ci)。
- **配置：** `godot-checks.toml` 或 `pyproject.toml` 里的 `[tool.godot-checks]`。各个键见
  [英文 README](README.md#configuration)。
- **graphify 扩展：** 让 [graphify](https://github.com/Graphify-Labs/graphify) 能读 GDScript，
  沿自动加载、class_name 和有类型的局部变量把调用连起来。
  先 `uv tool install graphifyy --with godot-affected-checks`，
  再 `uv tool run --from graphifyy godot-checks-graphify install`。
- **性能测试：** `bench.gd` 生成 N 个场景实例，测量平均、中位数、99% 和最差帧时间。
- **AI 代理（MCP）：** `godot-checks-mcp` 提供 run_checks、scan、affected_checks、why、untested、
  doctor 工具。`pip install "godot-affected-checks[mcp]"`。
- **C#：** 按 `.cs` 文件用到的类型名和 `res://` 路径建立关系（用模式匹配，不是解析器）。
- **Claude Code：** `hooks/claude-session-start.sh` 会在云端会话里装好 uv、本包和校验过
  校验和的 Godot，并设置 `GODOT`。

## 许可证

MIT

标志是对 Andrea Calabró 所作 [Godot 标志](https://godotengine.org/press/)（CC BY 4.0）的手绘再创作。本项目与 Godot Foundation 无关，也未获其认可。
