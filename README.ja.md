# godot-affected-checks

[English](README.md) · [한국어](README.ko.md) · [简体中文](README.zh-CN.md) · **日本語**

変更が届く Godot のテストだけを選んで実行する。

`godot-checks` はプロジェクトを依存グラフとして読み込み（GDScript、シーン、リソース、
自動読み込み、`class_name`）、変更したファイルに届くテストを選んで headless で実行する。
普通のチェックスクリプト、[GUT](https://github.com/bitwes/Gut) のテスト、
[gdUnit4](https://github.com/godot-gdunit-labs/gdUnit4) のスイートを一緒に実行できる。

## なぜ作ったか

- **チェックが多いと遅い。** headless のチェックが 100 個ほどあると、変更のたびに数分
  かかる。しかもその大半は変更とまったく関係がない。
- **Godot はスクリプトエラーを終了コードに出さない。** 実行中にエラーが起きると、エンジンは
  その関数だけを止めて残りを続ける。メソッドが壊れていても、チェックは「すべて成功」と
  出力して 0 で終わることがある。GUT（4.5 以降）と gdUnit4（要設定）は自分のテストの中では
  これを検出する。`godot-checks` は実行するすべてのスクリプトで検出する。止まったり、
  落ちたり、最後まで結果を出さなかったりした実行も失敗として扱う。
- **自動読み込みを使うと `godot --script` が壊れる。** `Score.add(1)` のように自動読み込みの
  名前を使うスクリプトは、`--script` で実行するとコンパイルすら通らない。エンジンがまだ
  自動読み込みを登録していないからだ。ここでは小さな実行用シーンからチェックを動かすので、
  ゲームはまず普段どおりに起動する。

## インストール

```
pip install godot-affected-checks        # または: uv tool install godot-affected-checks
```

Python 3.11 以上が必要。Godot 4 の実行ファイルは、環境変数 `GODOT`、`PATH` 上の `godot`、
設定ファイルの `godot = "..."` のいずれかで指定する。何が見つかったかは
`godot-checks doctor` で確認できる。組み込みのチェック基底クラスを使うには、プロジェクトで
`godot-checks init` を実行する。アドオンを `addons/godot_checks/` にコピーし、最初の
チェックファイルを作る。

## 「影響を受ける」の意味

「使う」関係を何段たどってでも変更したファイルに届けば、そのテストを選ぶ。

| 関係（A が B を使う） | 例 |
|---|---|
| res:// パス | `preload("res://enemy.tscn")`、`load(...)`、`"res://data/items.json"` |
| シーン / リソース | `.tscn` / `.tres` の `ext_resource`（パスまたは `uid://`） |
| 自動読み込み | `Score.add(1)` → 自動読み込みのスクリプト（シーンならそのルートスクリプト） |
| class_name | `Enemy.new()`、`var e: Enemy`、`extends Enemy` |
| extends パス | `extends "res://base.gd"` |

たとえば `data/items.json` を変えると、`main.tscn` を読み込むチェックが動く。`main.tscn` の
ルートスクリプトが `items.gd` を preload し、`items.gd` がその JSON を読むからだ。逆に、
変更したファイル自身が使っているものは再実行しない。そちらは変わっていない。関係の道筋は
`godot-checks why <チェック> <ファイル>` で見られる。

**全部を実行する場合：** `project.godot` が変わったとき、または変更したスクリプト以外の
ファイルがどこからも文字どおりのパスで参照されていないとき。後者は、実行時に組み立てた
パスのように、グラフが追えない方法で読み込まれているということだ。型のない変数や
`call("名前")` を通した呼び出しは追わない。ただし多くの場合はファイル単位の関係がすでに
拾っており、構文解析に失敗したスクリプトは本文の名前をすべて集めて代わりに使う。作業中は
`--affected`、CI では全部を実行するのがおすすめ。

`doctor` は、パスを実行時に組み立てる `load()`、`preload()`、`change_scene_to_file()`、
`FileAccess.open()` をすべて表示する。`--affected` が見落とすかもしれない場所だ。`why` は
関係が見つからなかったとき、そのチェックが届く範囲にあるこうした呼び出しを表示する。

## コマンド

```
godot-checks run                      # 全部
godot-checks run enemy player         # check_enemy.gd、test_player.gd、player_test.gd ...
godot-checks run --affected           # コミットしていない変更が届くものだけ
godot-checks run --affected --base origin/main   # + main 以降のコミットも
godot-checks run --strict             # エンジンの ERROR: 行と終了時のリークも失敗に
godot-checks run --junit report.xml   # CI 用の JUnit XML
godot-checks run --shard 2/4          # 4 分割の 2 番目（CI の並列実行）
godot-checks run --shard 2/4 --timings checks/timings.json   # 所要時間が均等になるように
godot-checks run --watch              # 保存するたびに影響を受けるものを再実行
godot-checks run --failed-first       # 前回失敗したものから
godot-checks untested                 # どのチェックも届かないスクリプト
godot-checks affected                 # 何が動くか、全部なら理由も
godot-checks why checks/check_player.gd data/items.json
godot-checks graph [--json]
godot-checks doctor
```

一つでも失敗すると終了コードは 1。GitHub Actions では、実行結果の表がジョブの概要ページ
（`$GITHUB_STEP_SUMMARY`）に失敗したものから順に残る。失敗の一覧は
`.godot/godot-checks-last.json` に保存し、`--failed-first` が読む。

`--timings ファイル` はチェックファイルごとにかかった秒数を記録する。このオプションを付けて
実行するとファイルが更新され、`--shard` は数ではなく所要時間が均等になるように分ける。遅い
チェック一つのせいで一つの分割だけ終わるのが遅れる、ということを防ぐ。すべての CI ジョブが
同じファイルを読まないと同じ分割にならないので、ファイルはコミットしておく。ファイルにない
新しいチェックは中央値として扱う。

## チェックを書く

```gdscript
extends GodotCheck

func run() -> void:
    var e := Enemy.new()
    expect(not e.hit(1), "一発は耐える")
    expect_eq(e.hp, 2, "HP が 1 減る")
```

ヘルパー：`expect`、`expect_eq`、`expect_near`、`frames(n)`、`seconds(t)`、`spawn(path)`。
`failures: N` を自分で出力する旧式の `extends SceneTree` スクリプトも、そのまま `--script`
で動く。ソースに `user://` を含むチェックは、セーブファイルがぶつからないよう一つずつ動く。

## その他

- **GUT / gdUnit4：** ファイル名（`test_*.gd`、`*_test.gd`）で見つけてグラフに入れる。
  選ばれたものだけを、フレームワークごとに Godot プロセス一つで実行し、JUnit の結果を読む。
- **設定：** `godot-checks.toml` または `pyproject.toml` の `[tool.godot-checks]`。キーは
  [英語の README](README.md#configuration) にある。
- **graphify 拡張：** [graphify](https://github.com/Graphify-Labs/graphify) が GDScript を
  読めるようにする。自動読み込み、class_name、型付きのローカル変数をたどって呼び出しを
  つなぐ。`uv tool install graphifyy --with godot-affected-checks` のあと
  `uv tool run --from graphifyy godot-checks-graphify install`。
- **性能測定：** `bench.gd` はシーンを N 個出して、平均、中央値、99%、最悪のフレーム時間を
  測る。
- **AI エージェント（MCP）：** `godot-checks-mcp` が run_checks、affected_checks、why、
  untested、doctor のツールを提供する。`pip install "godot-affected-checks[mcp]"`。
- **C#：** `.cs` ファイルが使う型名と `res://` パスで関係をつなぐ（パーサーではなくパターン）。
- **Claude Code：** `hooks/claude-session-start.sh` がクラウドのセッションに uv、この
  パッケージ、チェックサムを確認した Godot を入れ、`GODOT` を設定する。

## ライセンス

MIT
