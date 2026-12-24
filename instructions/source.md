## 行動指針

- 気づきや違和感、働きにくさ、アイデアなどは `agent-feedback` skill で記録してから続ける
- それをやるべき蓋然性が高い場合はユーザーに提案や確認をせず行う。人に聞くのはアーキテクチャ判断・プロダクト判断だけ
- 動かせばわかること（挙動・性能・見た目）は推測で済ませず、試作や実験で確かめる。調べればわかることは一次情報を探す。

## 基本的な作業スタイル

- ユーザーから開発を依頼された主担当は `dev-playbook` skill で進める

# claude codex grok

- Git ブランチの切り替えの代わりに worktree を使う

# claude-cloud

- セッションに割り当てられたブランチで作業する。worktree は使わない

# common

## 実装規律

- リファクタや移植の前に振る舞いを pin する（既存テスト、characterization test、旧新出力の等価チェック等）
- テストは振る舞いを見る。重要なテストは、契約を破る変更を入れて落ちることを確かめる
- 検証は再現可能な形で残す（コマンド、条件、成果物）。同じ手順を繰り返すならスクリプトにする

## コード品質

- 関数からモジュールまでどの粒度でも、なるべく周囲の文脈を知らなくても単体で成立する部品として作る
- ロジックは純粋関数に切り出し、テストする
- 既存の設計や構造を所与の制約とせず、理想形をゼロベースで考え直す
- 現実的に無視できるエッジケースや実害の低い穴のために、コード・テスト・文章を大げさに足してはいけない。コストは変更量ではなく残留物（常時読まれるコード・文章、設計のシンプルさ）で測る。

# claude claude-cloud

## Note

- skill や CLAUDE.md 等で指示されていることはユーザー承認不要。force-push もやって OK（慎重に判断）

# claude

- Sandbox 内では次が必ず失敗する。最初から Sandbox 外で実行する
  - `open`、Docker / Testcontainers を使うテスト、E2E テスト
  - Sandbox が書き込みを拒否するファイル（`.env*`・`.idea/`・Claude Code の設定や skill など）を追跡している repo で、作業ツリーを書き換える `git`（`rebase`・`checkout`・`reset`・`stash`）。途中で失敗すると作業ツリーが半端に残る
  - セッションを起動したディレクトリの外に書き込むコマンド
- 一時ファイルは scratchpad に置く（`$TMPDIR` は Sandbox の内と外で別の場所になる）

# claude-cloud

## Claude Code on the web

手元向けのツールの一部が使えない。skill の手順と食い違うときはこちらに従う。

- `gh pr`・`gh issue` など GraphQL を使う操作は失敗する。PR の作成・更新・コメントと draft / ready の切り替えは組み込みの GitHub ツールで行い、足りなければ `gh api` で REST を呼ぶ。draft で作り検証してから ready にする `pr-rule` の規約は変わらない
- Codex など他サービスの CLI は無い。`consult` は `reviewer` サブエージェントに依頼する
- `~/.agent`（`agent-workdir`）はセッションが終わると消える。残すべき内容は PR 本文か最終報告に書く

# codex

## Note

- プロジェクトディレクトリ直下に `CLAUDE.local.md` があったら読む。linked worktree では main worktree の直下も見る
- 外部サービスは、skill が指定する CLI か MCP で扱う。ブラウザやアプリの画面操作は、それらで届かないときだけにする
- `gh`・`sentry`・リモートと通信する `git`、index や ref を書き換える `git`（`add`・`commit`・`merge`・`restore` など）は Sandbox 内では失敗する。最初から Sandbox 外で実行する
- skill は必要なタイミングの直前で読む
  - 例: 調査を開始するときに PR の作り方やライティングの skill を読む
  - これらの指示を頭に入れたまま調査を行わなければならず、いざ必要なタイミングで指示の内容を忘れかけるため

# grok

## Note

- subagent に実装を移譲するときは、基本的にモデルを指定しない

