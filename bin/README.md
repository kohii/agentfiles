# bin

`$PATH` に載せて、人やエージェントが実行するコマンド。

## skill の同期

`agent-skills sync` は、skill を `~/.claude/skills`・`~/.codex/skills` に 1 つずつ symlink する。`agent-skills list` は、配る skill と、その配布先・置き場所を一覧する。

検証: `python3 -m unittest discover -s tests -p test_agent_skills.py`

## 常時指示の生成

`agent-instructions` は、生成元の `instructions/source.md` から、ハーネスごとの `instructions/<harness>.md` を作る。ハーネスは `claude`・`codex`・`cursor`・`claude-cloud`（Claude Code on the web）。

- 生成元は H1 行で節を切り替える。`# <harness> [<harness>...]` から下は挙げたハーネスだけに入り、`# common` から下と最初の H1 より前は全ハーネスに入る
- H1 行そのものは生成物に入らない

```
agent-instructions edit [<harness>]   # 生成元を $EDITOR で開く。ハーネス名を渡すとその節に飛ぶ。閉じたら render して diff --stat を出す
agent-instructions render             # 生成物を作る。install.sh が呼ぶ
agent-instructions check              # 生成物が生成元と一致するか検査する
agent-instructions path               # 生成元のパスを出力する
```

生成物も git で追跡する。各ハーネスの置き場所（`~/.claude/CLAUDE.md` など）は生成物への symlink なので、そこを直接書き換えても差分で気づける。

## フィードバックの受信箱

`agent-feedback` は、`agent-feedback` skill が記録を書き込む受信箱を読み書きする。使い方は `agent-feedback -h`。

`agent-feedback pull` は、クラウドのセッションなど別の環境が GitHub のリポジトリに送った記録を取り込む。取り込み元は設定（README の「設定」）の `feedback_inbox`。

検証: `python3 -m unittest discover -s tests -p test_agent_feedback.py`

## 今のセッション

`agent-session` は、今動いているエージェントのセッションを出す。引数なしで pr-rule skill の作業記録に貼る行を、`--id` でハーネスとセッション ID を出す。`agent-feedback` の見出しも同じ判定を使う。子のハーネスは親の環境変数を継ぐので、Claude Code と Codex の両方の ID があれば、transcript の始まりが新しいほうを今のセッション、古いほうを起動元とする。作業記録の行には起動元も添える。

検証: `python3 -m unittest discover -s tests -p test_agent_feedback.py`

## 図解の HTML

visualize・review-map skill が書く HTML のためのコマンド。雛形を作る `viz-new`、検査する `viz-check`、1 ファイルにまとめる `viz-bundle` がある。HTML は共通のアセット `assets/viz/`（`viz.css`・`viz.js`・見本帳の `demo.html`）を使う。

`viz-new [--kind visualize|review-map] [--title <title>] <slug>` は雛形を作る。

- `agent-workdir <kind>` の場所にアセットをコピーし、それを相対パスで参照する雛形を書く。相対パスなら、`file://` で開いても静的に配信しても同じように動く
- アセットは毎回上書きするので、同じ場所にある過去の図解も最新のアセットで表示される
- 使える部品の索引を標準出力に出す（`viz-new --parts` は索引だけを出す）。skill に書かずにコマンドで出すのは、エージェントに読み飛ばされないようにするためと、`viz.css`・`demo.html` とずれていく複製を作らないため

`viz-check <file.html>` は、HTML を描画せずに分かる崩れを検査し、見つかれば exit 1 で終わる。エージェントは描画結果を見ないので、ここで拾う。

- 検査するもの: タグの誤り、存在しないクラス、アセットの参照切れ、dark mode で切り替わらない色指定（生の `#hex`、色付きの Tailwind ユーティリティ）など
- 検査が通ると、`agent-url` でファイルの URL を出す

dark mode は `prefers-color-scheme` で自動的に切り替わるので、エージェントは light の配色で書けばよい。

- 色は `viz.css` の `--viz-*` トークンと、意味を表す `.is-*` クラスにまとめてある。dark ではトークンの値だけが入れ替わる
- Tailwind の無彩色のユーティリティ（`bg-white`・`text-neutral-900` など）は、`viz.css` の末尾で dark 用に読み替える。背景とカードの明暗の差は dark でも保つ
- 色付きのユーティリティは読み替えない。意味のある色には `.is-*` を使う
- Mermaid は OS の設定に合わせて `theme` を選ぶ（`viz.js`）

本文は Markdown、図は Mermaid でも書ける。書式は `viz-new --parts`、実例は `assets/viz/demo.html` にある。描画ライブラリは、そのブロックがあるページでだけ CDN から読み込む。

`viz-bundle [--tailwind] [-o <out>] <in.html>` は、ローカルのアセットを埋め込んで 1 ファイルにする。共有や保存に使う。

- `--tailwind` を付けると、Tailwind を CDN から読む代わりに、`npx tailwindcss@3` でその HTML に要る CSS を作って埋め込む。CDN 版と同じ v3 なので見た目は変わらない。作れなかったときは CDN を読む形のまま出力する
- Markdown と Mermaid の描画には、1 ファイルにした後も CDN への接続が要る

## 作業ファイルの置き場所

- `agent-workdir <kind>` は、エージェントが作業中に書き出すもの（図解・プラン・ノート）の置き場所 `~/.agent/<repo>/<kind>/` を出力する
- `agent-url <path>` は、`~/.agent` の下のパスを、ほかの端末から開ける URL に変えて出力する。`~/.local/state/agent-serve/base-url` に配信元の URL が書かれたマシンでだけ働き、それ以外では何も出さない

## worktree

`git-wt-*` は `$PATH` にあるので、`git wt-add` のように git のサブコマンドとして呼べる。

- `git wt-add <branch> [base=HEAD]` は、base のリモートを fetch してから、upstream を設定せずにブランチと worktree を作る。fetch に失敗したら作らない
  - base にリモート追跡ブランチ（`origin/main` など）を渡すと、fetch した後の先端から作る
  - `HEAD` やローカルブランチを渡すと、そのコミットから作る。スタックした PR の作業を壊さないよう、ローカルブランチは更新しない
  - fetch するリモートは、base のリモート、ローカルの base の upstream、`origin` の順に決める。リモートのない repo では fetch しない
- `git wt-path <branch>` は、worktree の作成先 `<メイン worktree>-worktree/<branch>` を出力する。`--main` を付けるとメイン worktree を出力する。worktree を作るコマンドや alias はこれで作成先を決める
  - メイン worktree から求めるので、linked worktree の中で実行しても入れ子にならない
- `git wt-remove [-f] <branch>` は、worktree とローカルブランチを削除する。削除する worktree の中で実行しても、ブランチまで消える

## マージ済み worktree の削除

`git wt-prune-merged` は、ブランチがマージ済みと判定できる linked worktree を一覧する。**`--execute` を付けたときだけ、確認なしで worktree とローカルブランチを削除する。**

```
git wt-prune-merged                    # 実行中のリポジトリを判定して表示する
git wt-prune-merged --all              # ghq root の下の全リポジトリを判定して表示する
git wt-prune-merged --all --execute    # 削除する
```

| オプション | 意味 |
| --- | --- |
| `--all` | 実行中のリポジトリではなく、`ghq root` の下の全リポジトリを対象にする |
| `-x`, `--execute` | 削除する。付けなければ判定を表示するだけ |
| `-p`, `--pushed` | マージ前でも、push 済みの worktree を削除の対象に含める |
| `-u`, `--include-untouched` | 独自のコミットがない worktree も削除の対象に含める |
| `-v`, `--verbose` | `--all` のとき、削除の対象にならないものの判定も表示する（単一のリポジトリでは常に全件を表示する） |

終了コードは、正常なら `0`、失敗が 1 件以上あれば `1`、未知のオプションなら `2`。

`--all --execute` で定期的に実行する想定。ログは `${XDG_CACHE_HOME:-$HOME/.cache}/git-wt-prune-merged/<YYYY-MM-DD>.log` に残し、古いものは次の実行が消す。`--all` には 1 分ほどかかる（大半は `git status` と `gh` の待ち時間）。

### 削除の条件

次をすべて満たす worktree を削除し、そのローカルブランチも `git branch -D` で消す。

- linked worktree で、実行中の worktree ではない
- `ghq root` の下にあり、ディレクトリが実在する
- detached HEAD ではなく、ブランチが基準ブランチではない
- 未コミットの変更がない
- ブランチが次のどれかでマージ済みと判定できる
  - ブランチの先端が基準ブランチの祖先
  - ブランチを squash したのと同じ patch が基準ブランチにある
  - ブランチの先端と同じコミットを head とする、マージ済みの PR が GitHub にある

判定は手間の少ない順に行い、ローカルで判定できなかったブランチだけを `gh` で GitHub に問い合わせる。PR は head のコミットまで照合する。ブランチ名が再利用されたとき、同名の古い PR を根拠に未マージのコミットを消さないため。

`--execute` を付けなくても、squash の判定のために、どこからも参照されない一時的なコミットオブジェクトを作る。`git gc` で回収されるので、放置してよい。

`--pushed` を付けると、マージ済みでなくても、ローカルのコミットがすべて `origin` の同名ブランチにあるブランチを削除する。PR を出したら worktree を使わない運用に向く。

- 判定はローカルの `refs/remotes/origin/<branch>` だけで行う。このリポジトリから push すれば更新されるので、fetch は要らない
- リモートで削除されたブランチも、`git fetch --prune` するまでは push 済みと判定される。マージせずに削除されたブランチだと、コミットがどこにも残らないことがある

### 基準ブランチ

`origin/HEAD`（リモートの default branch）を使う。無ければ `origin/main`・`origin/master`・`origin/develop`、それも無ければ同名のローカルブランチの順に探す。どれも無いリポジトリは判定できないので、失敗にせず対象外にする。

ローカルブランチより remote-tracking ref を優先するのは、次の理由による。

- `main` と `develop` の両方をローカルに持つリポジトリでは、名前の順で選ぶと default branch を外す
- ローカルの trunk はリモートから大きく遅れることがあり、それを基準にすると祖先の判定がほとんど当たらない

remote-tracking ref は最後に fetch した時点のものなので、fetch していなければ、判定は削除しない側に外れる。

### 削除しない worktree

- 独自のコミットがない worktree: ブランチの先端が基準ブランチの first-parent の系列上にあり、分岐後のコミットがないものは、作ったばかりの worktree と区別できないので残す（`-u` で削除の対象に含める）。ただし、先端と同じコミットを head とするマージ済みの PR があれば（fast-forward でマージされたもの）、削除する
- `ghq root` の外にある worktree: 他のツールが作ったものなど。`ghq root` を求められない環境では区別できないので、何も削除しない

### リポジトリの列挙

`--all` は、`.git` がディレクトリであるものをリポジトリとして列挙する（`node_modules` の中は探さない）。linked worktree の `.git` はファイルなので含まれない。`ghq list` と違い、リポジトリの中にネストしたリポジトリも 1 つずつ処理できる。
