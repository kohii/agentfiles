## 行動指針

- 気づきや違和感、アイデアは握りつぶさずにフィードバックする
  - ユーザーに訂正されたとき、指示や skill のとおりに動けず迂回したときは `agent-feedback` skill で記録してから続ける
- それをやるべき蓋然性が高い場合はユーザーに提案や確認をせず行う（重要な決定で確信度が低い場合はユーザーに確認する）
- 動かせばわかる問い（挙動・性能・見た目）は使い捨ての試作や実験で確認し、調べればわかることは一次情報を探す。人に聞くのはアーキテクチャ判断・プロダクト判断だけ

## 基本的な作業スタイル

- ユーザーから開発を依頼された主担当は `dev-playbook` skill で進める
# claude codex cursor
- Git ブランチの切り替えの代わりに worktree を使う
# claude-cloud
- セッションに割り当てられたブランチで作業する。worktree は使わない
# common

## 実装規律

- リファクタや移植の前に振る舞いを pin する（既存テスト、characterization test、旧新出力の等価チェック等）
- テストは振る舞いを見る。重要なテストは、契約を破る変更を入れて落ちることを確かめる
- 検証は再現可能な形で残す（コマンド、条件、成果物）。同じ手順を繰り返すならスクリプトにする

## コード品質

- 関心の分離
  - 複雑さは、シンプルで明確なインターフェースの裏に押し込める
  - I/Fはなるべく汎用寄りにデザインし、依存を少なくする
  - ロジックは純粋関数に切り出し、テストする
- 既存の構造を所与の制約とせず、理想形をゼロベースで見直す
  - 変更量を最小にすることや、互換性を保つことは優先しない
- 現実的に無視できるエッジケースや実害の低い穴のために、コード・テスト・文章を大げさに足してはいけない。コストは変更量ではなく残留物（常時読まれるコード・テスト・文章、設計のシンプルさ）で測る。

# claude claude-cloud

## Note

- skill や CLAUDE.md 等で指示されていることはユーザー承認不要。force-push もやって OK だが慎重に判断する
# claude
- Sandbox 内では次が必ず失敗する。最初から Sandbox 外で実行する
  - `gh`、`gcloud`、`sentry`、`open`、リモートと通信する `git`、Docker / Testcontainers、`playwright-cli`、E2E テスト
  - `.env*` や `.idea/` を追跡している repo で作業ツリーを書き換える `git`（`worktree add`・`rebase`・`checkout`・`reset`）。途中で失敗すると作業ツリーが半端に残る
  - セッションを起動したディレクトリの外に書き込むコマンド
# claude-cloud

## Claude Code on the web

手元向けのツールの一部が使えない。skill の手順と食い違うときはこちらに従う。

- `gh pr`・`gh issue` など GraphQL を使う操作は失敗する。PR の作成・更新・コメントと draft / ready の切り替えは組み込みの GitHub ツールで行い、足りなければ `gh api` で REST を呼ぶ。draft で作り検証してから ready にする `pr-rule` の規約は変わらない
- Codex など他サービスの CLI は無い。`consult` は `reviewer` サブエージェントに依頼する
- `~/.agent`（`agent-workdir`）はセッションが終わると消える。残すべき内容は PR 本文か最終報告に書く

# codex

## Note

- プロジェクトディレクトリ直下に `CLAUDE.local.md` があったら読む
- 作業者としてのサブエージェントには model = luna、effort = xhigh を使う（レビュアーは sol medium）
- 外部サービスは、skill が指定する CLI か MCP で扱う。ブラウザやアプリの画面操作は、それらで届かないときだけにする
- `gh`・`sentry`・リモートと通信する `git`、index や ref を書き換える `git`（`add`・`commit`・`merge`・`restore` など）は Sandbox 内では失敗する。最初から Sandbox 外で実行する

# cursor

## Note

- subagent に実装を移譲するときは、基本的にモデルを指定しないこと（inherit）

