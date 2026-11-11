---
name: claude-code-whats-new
description: Claude Code の週次アップデート（What's new）を読み、日本語要約と、自分の設定への反映提案を作る。週次 routine から起動する。
disable-model-invocation: true
---

# Claude Code What's new

未読の週次ダイジェストを読み、日本語要約と、自分の設定への反映提案を `~/dotfiles/docs/claude-code-whats-new/` に残し、要約を HTML Artifact で図解する。反映は提案どまりで、レポート以外のファイルは変更しない。

## 情報源

- 一覧 <https://code.claude.com/docs/en/whats-new> — 全週のサマリ。週番号・日付・バージョン範囲がわかる
- 各週 `https://code.claude.com/docs/en/whats-new/<YYYY-wNN>` — 機能解説・コード例・設定キー・"Other wins"。要約はここから作る
- <https://code.claude.com/docs/en/changelog> — ダイジェストに載らない修正を確かめたいときだけ

fetch では要約させず全文を書き出させる。"Other wins" に設定キーが埋まっており、要約させると落ちる。

## 手順

1. `git -C ~/dotfiles pull --rebase --autostash` で最新にする。`docs/claude-code-whats-new/<YYYY-wNN>.md` があればその週は処理済み（別のマシンで処理済みのことがある）
2. 一覧ページから未処理の週を決める。引数で週が指定されていればそれだけを扱う。ファイルが 1 つも無い初回は最新週だけ。未処理が 3 週を超えるときは新しい方から 3 週だけ扱い、飛ばした週を末尾に明記する
3. 各週の個別ページを取得する
4. `~/.claude/CLAUDE.md`、`~/dotfiles/agentfiles/`（skill・hook・常時指示）、dotfiles の `home/.claude/settings.json` を読み、ユーザーの使い方と現在の設定を把握する
5. 扱った週をまとめて 1 枚の HTML Artifact に図解し、publish する
6. 週ごとに `~/dotfiles/docs/claude-code-whats-new/<YYYY-wNN>.md` を書く。冒頭に Artifact の URL を置く
7. 書いたレポートだけを `git add` して commit し、push する。他の未コミット変更は巻き込まない。競合や push の失敗は報告だけして、無理に解決しない
8. セッションの応答には Artifact の URL と反映提案を出す（routine から無人で動くため、リンクが無いと気づかれない）

## 出力

### 要約

影響が大きい順に並べる。判断軸は次の 4 つで、どれにも当たらないものは末尾に 1 行ずつまとめる。

- settings.json / 環境変数の新しいキー
- skill・subagent・hook の仕様変更
- worktree と複数セッションの運用（持ち運び機から ssh / herdr でリモート接続する使い方）
- モデル・料金・制限の変化

各項目に「何が変わったか」「自分の使い方にどう効くか」「根拠 URL」を書く。

### 図解（Artifact）

扱った週を 1 枚にまとめ、週ごとにセクションを分ける。設定キー・環境変数・コマンド名は原文のまま載せる。週をまたいで打ち消し合う変更（前週の上限が翌週に撤廃される等）は、その関係が読める形にする。

図解するのは要約まで。反映提案の差分はコピーして使うので md と応答に置く。

### 反映提案

`~/dotfiles/agentfiles/` と dotfiles への変更案を、対象ファイルと差分の形で示す。すでに設定済みのもの、既存 skill と重複するものは出さない。提案が無い週は「なし」と書く。ひねり出さない。
