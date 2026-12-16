# bin

`$PATH` に載せて、人やエージェントが実行するコマンド。引数は各コマンドの `-h`。

## skill と常時指示の配布

- `agent-skills sync` は、skill を `~/.claude/skills`・`~/.codex/skills` に 1 つずつ symlink する
- `agent-instructions render` は、生成元の `instructions/source.md` から、ハーネスごとの `instructions/<harness>.md` を作る。`install.sh` が呼ぶ
  - 生成元は H1 行で節を切り替える。`# <harness> [<harness>...]` から下は挙げたハーネスだけに、`# common` から下と最初の H1 より前は全ハーネスに入る。H1 行は生成物に入らない
  - 生成物も git で追跡する。各ハーネスの置き場所（`~/.claude/CLAUDE.md` など）は生成物への symlink なので、そこを直接書き換えても差分で気づける

## フィードバックとセッション

- `agent-feedback` は、`agent-feedback` skill の受信箱を読み書きする。`pull` は、クラウドのセッションなどが GitHub の repo（設定の `feedback_inbox`）に送った記録を取り込む
- `agent-session` は、今動いているエージェントのセッションを、pr-rule skill の作業記録に貼る行として出す
  - 子のハーネスは親の環境変数を継ぐので、Claude Code と Codex の両方の ID があれば、transcript の始まりが新しいほうを今のセッション、古いほうを起動元とする

## 図解の HTML

visualize・review-map skill が書く HTML のためのコマンド。HTML は共通のアセット `assets/viz/`（`viz.css`・`viz.js`・組み立ての見本 `example.html`・部品の見本帳 `demo.html`）を使う。

- `viz-new` は、`agent-workdir <kind>` の場所にアセットをコピーし、それを相対パスで参照する雛形を書く。使える部品の索引も標準出力に出す
  - 索引を skill に書かないのは、読み飛ばされないようにするためと、`viz.css`・`demo.html` とずれる複製を作らないため
  - アセットは毎回上書きするので、同じ場所にある過去の図解も最新のアセットで表示される
- `viz-check` は、描画せずに分かる崩れ（タグの誤り、存在しないクラス、アセットの参照切れ、dark mode で切り替わらない色指定）と、読みにくさにつながる書き方（冒頭に図が無い、13px 未満の文字、雛形の設計メモの埋め忘れ）を検査する
- `viz-shot` は、HTML を Playwright で描画し、幅と配色ごとの全体スクリーンショットを `<file>.shots/` に書き出す。横へのはみ出しとスクリプトエラーも出力する。エージェントが見た目を自分で確かめるために使う
  - Playwright は、手元に無ければ PATH 上の `playwright-cli` が同梱するものを使う（`lib/playwright.cjs`）
- `viz-bundle` は、アセットを埋め込んで 1 ファイルにする。`--tailwind` で Tailwind の CSS も埋め込む。Markdown と Mermaid の描画には CDN が要る

dark mode は `prefers-color-scheme` で切り替わるので、HTML は light の配色で書けばよい。色は `viz.css` の `--viz-*` トークンと `.is-*` クラスを使う。Tailwind の無彩色のユーティリティは dark 用に読み替えるが、色付きのものは読み替えない。

## 作業ファイルの置き場所

- `agent-workdir <kind>` は、エージェントが作業中に書き出すもの（図解・プラン・ノート）の置き場所 `~/.agent/<repo>/<kind>/` を出す
- `agent-url <path>` は、`~/.agent` の下のパスを、ほかの端末から開ける URL にする。`~/.local/state/agent-serve/base-url` があるマシンでだけ働く

## worktree

`git-wt-*` は `git wt-add` のように git のサブコマンドとして呼べる。worktree は `<メイン worktree>-worktree/<branch>` に作る。

- `git wt-add <branch> [base=HEAD]` は、base のリモートを fetch してから、upstream を設定せずにブランチと worktree を作る
  - リモート追跡ブランチ（`origin/main` など）を渡すと fetch 後の先端から、ローカルブランチを渡すとそのコミットから作る。スタックした PR を壊さないよう、ローカルブランチは更新しない
- `git wt-path <branch>` は作成先を出す（`--main` でメイン worktree）。worktree を作るコマンドや alias はこれで作成先を決める
- `git wt-remove [-f] <branch>` は、worktree とローカルブランチを削除する
- `git wt-prune-merged` は、マージ済みのブランチの linked worktree を一覧する。**`--execute` を付けたときだけ、確認なしで worktree とローカルブランチを削除する**
  - worktree の場所は `ghq root` の下と `~/orca/workspaces/` の下が対象
  - `--all --execute` で `ghq root` の下の全 repo を定期的に掃除する想定。ログは `${XDG_CACHE_HOME:-~/.cache}/git-wt-prune-merged/` に残る
  - `--pushed` は、マージ前でも、全コミットがローカルの `refs/remotes/origin/<branch>` にあれば削除する。リモートでマージせずに消したブランチは、`git fetch --prune` するまで push 済みに見えるので、コミットを失うことがある

### マージ済みの判定

基準ブランチ（`origin/HEAD`、無ければ `origin/main` などの remote-tracking ref）に対し、次のどれかならマージ済みとする。手間の少ない順に試し、最後だけ `gh` に問い合わせる。

- ブランチの先端が基準ブランチの祖先
- ブランチを squash したのと同じ patch が基準ブランチにある
- ブランチの先端を head とする、マージ済みの PR がある（head まで照合するので、名前を再利用したブランチを古い PR を根拠に消さない）

remote-tracking ref は最後に fetch した時点のものなので、判定は消さない側に外れる。

次の worktree は削除しない。

- 未コミットの変更がある、detached HEAD、`ghq root` の外にある
- 独自のコミットがない（作ったばかりの worktree と区別できない）。`-u` で対象に含める
