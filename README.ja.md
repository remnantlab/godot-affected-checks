# godot-affected-checks

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/remnantlab/godot-affected-checks/main/docs/logo-dark.png"><img src="https://raw.githubusercontent.com/remnantlab/godot-affected-checks/main/docs/logo.png" alt="godot-affected-checks" width="320"></picture></p>

[English](README.md) · [한국어](README.ko.md) · [简体中文](README.zh-CN.md) · **日本語**

壊れたプロジェクトが Godot の CI を通らないようにします。

Godot は、コンパイルできないスクリプト、読み込めないエディタープラグイン、`_ready()` で
エラーになるシーンがあっても終了コード 0 で終わります。`godot-checks` は終了コードではなく
ログを読み、三つの段階で確かめます。

- **`scan`：テストは要りません。** プロジェクトをインポートし、プロジェクトのスクリプトを
  すべてコンパイルし、すべてのシーンを数フレームずつ動かします。
- **`run`：今あるテスト。** 普通のチェックスクリプト、[GUT](https://github.com/bitwes/Gut) のテスト、[gdUnit4](https://github.com/godot-gdunit-labs/gdUnit4) のスイートを
  一緒に実行します。`--affected` を付けると、GDScript、シーン、リソース、自動読み込み、
  `class_name` から作った依存グラフをたどり、変更が届くものだけを実行します。
- **スナップショットと表。** 値を一度保存して変わったら失敗にしたり、期待値をコードでは
  なくスプレッドシートのような表に書いたりできます。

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

## なぜ作ったのか

- **Godot のプロジェクトの多くにはテストがなく、Godot は自分では失敗しません。**
  `godot --import` はコンパイルできないプラグインがあっても 0 で終わり、どこからも読み込まれ
  ないスクリプトはそもそもコンパイルされません。`scan` はすべてを一度読み込んでログを読みます。
- **チェックが多いと遅くなります。** headless のチェックが 100 個ほどあると、変更のたびに
  数分かかります。しかもその大半は変更とまったく関係がありません。
- **Godot はスクリプトエラーを終了コードに出しません。** 実行中にエラーが起きると、エンジンは
  その関数だけを止めて残りを続けます。メソッドが壊れていても、チェックは「すべて成功」と
  出力して 0 で終わることがあります。GUT（4.5 以降）と gdUnit4（要設定）は自分のテストの中
  ではこれを検出します。`godot-checks` は実行するすべてのスクリプトで検出します。止まったり、
  落ちたり、最後まで結果を出さなかったりした実行も失敗として扱います。
- **自動読み込みを使うと `godot --script` が壊れます。** `Score.add(1)` のように自動読み込みの
  名前を使うスクリプトは、`--script` で実行するとコンパイルすら通りません。エンジンがまだ
  自動読み込みを登録していないためです。ここでは小さな実行用シーンからチェックを動かすので、
  ゲームはまず普段どおりに起動します。

## インストール

```
pip install godot-affected-checks        # または: uv tool install godot-affected-checks
```

Python 3.11 以上が必要です。Godot 4 の実行ファイルは、環境変数 `GODOT`、`PATH` 上の
`godot`、設定ファイルの `godot = "..."` のいずれかで指定してください。何が見つかったかは
`godot-checks doctor` で確認できます。組み込みのチェック基底クラスを使うには、プロジェクトで
`godot-checks init` を実行してください。アドオンを `addons/godot_checks/` にコピーし、最初の
チェックファイルを作ります。

## scan：テストなしで

```
godot-checks scan                 # インポート、コンパイル、シーン実行
godot-checks scan --warnings      # バグにつながる GDScript の警告も失敗に
godot-checks scan --frames 30     # シーンごとに長く動かす（既定 10）
godot-checks scan --no-smoke      # インポートとコンパイルだけ
```

- **import** は `godot --import` を実行します。有効なエディタープラグインもこのとき読み込まれる
  ので、ログにスクリプトエラーがあれば失敗にします。インポートが書き換えたファイルは元に戻します。
- **compile** はゲームを起動した状態でプロジェクトの `.gd` をすべて読み込みます（`addons/` と
  `ignore` に入れたものは除きます）。そのため自動読み込みと `class_name` も正しく解決されます。
  `godot --check-only` は自動読み込みなしでコンパイルし、正しいスクリプトまで失敗にするので
  使いません。
- **smoke** はプロジェクトの `.tscn` を一つずつ別のプロセスで数フレーム動かし、スクリプト
  エラー、クラッシュ、停止があれば失敗にします。シーンが自分で別のシーンに切り替えたり終了
  したりするのは問題ありません。
- **--warnings** は一時的な `override.cfg` で一部の警告（代入されていない変数、到達しない
  コード、単独の式、`await` の付け忘れなど）をエラーに上げます。プロジェクトに `override.cfg`
  がすでにある場合は実行しません。

`scan` が見られないのは、入力、タイマー、後のフレームでだけ動くコードと、エラーを出さずに
間違っている結果です。それはチェックで確かめます。

## 「影響を受ける」の意味

「使う」関係を何段たどってでも変更したファイルに届けば、そのテストを選びます。

| 関係（A が B を使う） | 例 |
|---|---|
| res:// パス | `preload("res://enemy.tscn")`、`load(...)`、`"res://data/items.json"` |
| シーン / リソース | `.tscn` / `.tres` の `ext_resource`（パスまたは `uid://`） |
| 自動読み込み | `Score.add(1)` → 自動読み込みのスクリプト（シーンならそのルートスクリプト） |
| class_name | `Enemy.new()`、`var e: Enemy`、`extends Enemy` |
| extends パス | `extends "res://base.gd"` |

たとえば `data/items.json` を変えると、`main.tscn` を読み込むチェックが動きます。`main.tscn`
のルートスクリプトが `items.gd` を preload し、`items.gd` がその JSON を読むからです。逆に、
変更したファイル自身が使っているものは再実行しません。そちらは変わっていないからです。
関係の道筋は `godot-checks why <チェック> <ファイル>` で確認できます。

**全部を実行する場合：** `project.godot` が変わったとき、または変更したスクリプト以外の
ファイルがどこからも文字どおりのパスで参照されていないときです。後者は、実行時に組み立てた
パスのように、グラフが追えない方法で読み込まれているということです。型のない変数や
`call("名前")` を通した呼び出しは追いません。ただし多くの場合はファイル単位の関係がすでに
拾っており、構文解析に失敗したスクリプトは本文の名前をすべて集めて代わりに使います。作業中は
`--affected`、CI では全部を実行することをおすすめします。

`doctor` は、パスを実行時に組み立てる `load()`、`preload()`、`change_scene_to_file()`、
`FileAccess.open()` をすべて表示します。`--affected` が見落とす可能性のある場所です。`why` は
関係が見つからなかったとき、そのチェックが届く範囲にあるこうした呼び出しを表示します。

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
godot-checks run --update-snapshots   # expect_snapshot の値を保存し直す
godot-checks scan                     # テストなしで：インポート、コンパイル、シーン実行
godot-checks untested                 # どのチェックも届かないスクリプト
godot-checks affected                 # 何が動くか、全部なら理由も
godot-checks why checks/check_player.gd data/items.json
godot-checks graph [--json]
godot-checks doctor
```

一つでも失敗すると終了コードは 1 になります。GitHub Actions では、実行結果の表がジョブの
概要ページ（`$GITHUB_STEP_SUMMARY`）に失敗したものから順に残ります。失敗の一覧は
`.godot/godot-checks-last.json` に保存され、`--failed-first` がこれを読みます。

`--timings ファイル` はチェックファイルごとにかかった秒数を記録します。このオプションを付けて
実行するとファイルが更新され、`--shard` は数ではなく所要時間が均等になるように分けます。遅い
チェック一つのせいで一つの分割だけ終わるのが遅れる、ということを防げます。すべての CI ジョブ
が同じファイルを読まないと同じ分割にならないので、ファイルはコミットしておいてください。
ファイルにない新しいチェックは中央値として扱います。

## チェックを書く

```gdscript
extends GodotCheck

func run() -> void:
    var e := Enemy.new()
    expect(not e.hit(1), "一発は耐える")
    expect_eq(e.hp, 2, "HP が 1 減る")
```

ヘルパー：`expect`、`expect_eq`、`expect_near`、`expect_snapshot`、`table`、`frames(n)`、`seconds(t)`、`spawn(path)`。
`failures: N` を自分で出力する旧式の `extends SceneTree` スクリプトも、そのまま `--script`
で動きます。ソースに `user://` を含むチェックは、セーブファイルがぶつからないよう一つずつ
動きます。

### スナップショットと表

```gdscript
expect_snapshot(Stats.for_level(10), "level 10 stats")

for row in table("res://checks/damage.tsv"):
    expect_eq(Combat.damage(row.attack, row.defense), row.expected, "damage %s" % row)
```

`expect_snapshot(値, 名前)` は最初の実行で値をチェックの隣の `snapshots/<チェック>/<名前>.txt`
に保存し、それ以降は保存した値と比べます。意図した変更なら `godot-checks run --update-snapshots`
で新しい値を保存し、差分を確かめてからコミットしてください。環境変数 `CI` があると、
スナップショットがないときは保存せずに失敗にします。スナップショットのファイルが変わると、
`--affected` はそのチェックが変わったものとして扱います。

`table(パス)` は、1 行目に列名があるタブ区切りのファイルを読み、行ごとに辞書を一つ返します。
数値と `true`/`false` は変換されます。Godot は `.csv` をすべて翻訳ファイルとしてインポート
するので、タブ区切りにしています。スプレッドシートからコピーしたセルはタブ区切りで貼り付け
られます。

## その他

- **GUT / gdUnit4：** ファイル名（`test_*.gd`、`*_test.gd`）で見つけてグラフに入れます。
  選ばれたものだけを、フレームワークごとに Godot プロセス一つで実行し、JUnit の結果を読みます。
- **CI：** このリポジトリを GitHub Action（`remnantlab/godot-affected-checks@v0`）として使うと、
  Godot（チェックサム確認済み）とこのツールをインストールし、`scan` とチェックを実行します。
  入力 `scan` は既定で有効です。例は[英語の README](README.md#ci) にあります。
- **設定：** `godot-checks.toml` または `pyproject.toml` の `[tool.godot-checks]` を使います。
  キーの一覧は [英語の README](README.md#configuration) にあります。
- **graphify 拡張：** [graphify](https://github.com/Graphify-Labs/graphify) が GDScript を
  読めるようにします。自動読み込み、class_name、型付きのローカル変数をたどって呼び出しを
  つなぎます。`uv tool install graphifyy --with godot-affected-checks` を実行したあと、
  `uv tool run --from graphifyy godot-checks-graphify install` を実行してください。
- **性能測定：** `bench.gd` はシーンを N 個出して、平均、中央値、99%、最悪のフレーム時間を
  測ります。
- **AI エージェント（MCP）：** `godot-checks-mcp` が run_checks、scan、affected_checks、why、
  untested、doctor のツールを提供します。`pip install "godot-affected-checks[mcp]"` で
  インストールします。
- **C#：** `.cs` ファイルが使う型名と `res://` パスで関係をつなぎます（パーサーではなく
  パターンで読みます）。
- **Claude Code：** `hooks/claude-session-start.sh` がクラウドのセッションに uv、この
  パッケージ、チェックサムを確認した Godot をインストールし、`GODOT` を設定します。

## ライセンス

MIT

ロゴは Andrea Calabró による [Godot のロゴ](https://godotengine.org/press/)（CC BY 4.0）を手で描き直したものです。このプロジェクトは Godot Foundation とは関係がなく、その承認も受けていません。
