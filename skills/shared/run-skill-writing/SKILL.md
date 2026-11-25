---
name: run-skill-writing
description: プロジェクトのアプリを起動・操作して証拠を残す手順を、プロジェクトローカルの run skill（run-<unit>）として作る・直す。アプリの起動や操作に手間取ったとき、既存の run skill が古かったときに使う。
---

# run-skill-writing

プロジェクトのアプリを起動し、ユーザーと同じ経路で操作し、証拠を残す手順を固定したプロジェクトローカル skill を作る。読者は、そのアプリを初めて見るエージェント。開いた瞬間に実行できる具体性で書く。

## 置き場と名前

- `<unit>/.claude/skills/run-<unit>/SKILL.md`。unit は起動・操作のレシピが 1 つになる単位（web / desktop / cli 等）。レシピが違えば別 skill
- Codex からも使うリポは `.codex/skills -> ../.claude/skills` の symlink を置く（Codex は `.claude/skills` を読まない）
- 名前は `run-` で始め、description に起動・操作・スクリーンショットの語を入れる
  - Claude Code 組み込みの `run` / `verify` はこの規約で project skill を見つける

## 節

- **Surfaces**: 動かせる面（dev server / 実バイナリ / CLI）と、それぞれで証明できること・できないこと。検証は変更が届く面で行う
- **Launch**: 起動コマンドと準備完了の判定（ポーリング。固定 sleep は不可）
  - ポート・データ dir は worktree ごとに導出し、他の worktree やユーザー自身のインスタンスと衝突させない
  - 操作しているのが自分の起動したものだと確かめる方法を 1 つ
  - 1 行で済まない起動手順は、skill に同梱したスクリプトにする。コマンド置換やサブシェルを含むコードブロックは、ハーネスの安全検査に拒否されることがある
- **Drive**: 使うハーネス（`playwright-cli` / tmux / curl / 既存の E2E ドライバ）と安定したハンドル。観測専用 API があるなら、観測に使ってよい範囲と、操作の代用にしてはいけないこと
- **Evidence**: 何をどこに残すか。置き場は `agent-workdir evidence` で解決するリポ外のディレクトリ。持ち運び機からは見えないので、PR コメントへの添付か review-map への掲載で届ける。基準は `evidence` skill
- **Cleanup**: 自分が起動したプロセスを PID で止める。名前指定の `pkill` / `killall` は他の worktree やユーザーのインスタンスを巻き込む
- **Gotchas**: 実際に踏んだものだけ

GUI と Chromium は Sandbox 内で起動しない。該当する手順には「Sandbox 外で実行する」と書く。

## 作る・直すとき

- 起動スクリプト・E2E 設定・既存の skill から調べ、そこに無いことだけユーザーに聞く
- 全コードブロックは、その環境で実際に走らせて動いたもの。渡す前に起動 → 操作 → 証拠 → cleanup を 1 回通す
- 入口の列挙元（command manifest、route table 等）が構造化されているなら、列挙をスクリプトにして同梱する
- 既存の skill は、陳腐化したとき・足りない手順があったときだけ直す。体裁の整理はしない
- 同じ機能の検証手順を 2 回組み立てたら、`features/<機能>.md` に残す（入口すべて / 操作 → コマンド → 観測 / Gotchas）
- Claude Code なら `/run-skill-generator` を下書きに使ってよい。Linux コンテナ前提（apt-get / xvfb）の記述は削る
