---
name: pstack-whats-new
description: Cursor の pstack プラグインで前回確認後に入った変更を調べ、日本語でレポートする。
disable-model-invocation: true
---

# pstack What's new

`cursor/plugins` の `main` ブランチにある `pstack/` の変更を読み、ユーザーの開発フローに関係する更新を報告する。

## 確認位置

- `~/dotfiles/docs/pstack-whats-new/last-checked.json` に `checked_at_utc`（ISO 8601）と `head_sha`（40 桁の commit SHA）を保存する。日時は実際に確認を終えた時刻、SHA は比較の起点。初期状態ではまだ確認していないため、日時は `null` のままにする。
- 毎回、保存した SHA から取得時点の `main` の HEAD までを比較する。`git log` と `git diff` の対象を `pstack/` に絞り、変更したファイルの本文も読む。commit メッセージや manifest のバージョンだけで内容を判断しない。
- 保存した SHA が現在の `main` の祖先でなければ、比較できない理由を報告して確認位置を維持する。

## レポート

- `~/dotfiles/docs/pstack-whats-new/<YYYY-MM-DD>-<HEAD の先頭 12 桁>.md` に日本語で保存し、応答にも要点とパスを載せる。`YYYY-MM-DD` は確認日の UTC。
- 冒頭に確認日時、比較した SHA 範囲、`https://github.com/cursor/plugins/compare/<比較元>...<HEAD>` へのリンクを書く。
- 関連する設定（`~/dotfiles/agentfiles/` の skill・hook・常時指示と、dotfiles の残りの設定）を確認し、変更を利用者への影響が大きい順にまとめる。各項目に「何が変わったか」「自分の運用にどう効くか」「根拠となる commit またはファイルへのリンク」を載せる。文言整理など挙動に影響しない変更はまとめて短く書く。
- 反映案があれば対象ファイルと具体的な変更を示す。上流の文言を移すのではなく、自分の運用で何が変わるかから書き、前提が違って意味をなさないものは出さない。反映案がなければ「なし」と書く。提案した変更は実施しない。
- pstack に変更がなければ、その旨を応答で伝え、レポートファイルは作らない。

確認を終えてから `last-checked.json` を現在時刻と取得した HEAD で更新する。取得や読解に失敗したときは更新しない。レポートと確認位置のコミット・push はユーザーの通常の確認手順に委ねる。
