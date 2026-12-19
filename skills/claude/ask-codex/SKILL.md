---
name: ask-codex
description: Codex CLI にレビュー・相談・作業を依頼する
---

# ask-codex

Sandbox 外で実行する（Codex は独自のサンドボックスで動くため）。タイムアウトは長めに設定する。
背景・ゴール・対象を自己完結する形で伝え、観点や方法は明確な理由がない限り指定しない。

## コードレビュー

`codex review` に引数をそのまま渡し、出力からレビュー本文だけを取り出す。

```
<この skill のディレクトリ>/scripts/codex-review -c model=<gpt-6.2-sol|gpt-6.3-astra> -c 'model_reasoning_effort=<high|medium>' <TARGET-or-PROMPT>
```

- モデルは、重要な設計判断を伴う変更なら `gpt-6.3-astra`、低〜中難易度の機能開発やバグ修正なら `gpt-6.2-sol`
- TARGET と PROMPT は排他: `--uncommitted` / `--base <BRANCH>` / `--commit <SHA>` または PROMPT 文字列
- 変更の背景等を伝えてレビューさせたい場合は PROMPT を渡す
  - 観点は基本的に Codex に任せる。特定観点が必要なときだけ伝える
  - `--base` 等と併用できないので、レビュー対象（`git diff origin/develop...HEAD` 等）を PROMPT 本文に明記する
- 詳細: `codex review --help`

## 相談・作業

```
codex exec --model <model> -c 'model_reasoning_effort=<effort>' -s workspace-write --skip-git-repo-check --cd <プロジェクトのルートの絶対パス> "<request>" </dev/null 2>/dev/null
```

| 用途 | model / effort |
|---|---|
| 相談・壁打ち | `gpt-6.3-astra` / `high` |
| 作業（通常） | `gpt-6.2-sol` / `medium` |
| 作業（低難易度） | `gpt-6-luna` / `xhigh` |
| 作業（重要な設計判断を伴う） | `gpt-6.3-astra` / `medium` |

- `</dev/null` 必須。stdin 開放だと30分以上ハングする
- 文脈を引き継ぐなら `exec resume <session id>`。モデルと推論量は引き継がれないので、`--model` と `-c` を初回と同じに付ける
- 作業の依頼文は `delegate` skill で作り、契約まで含めて1つの文字列で渡す。長い依頼はファイルに書いて `"$(cat <file>)"` で渡す
- 相談の長文回答は `.kohii/` への保存を許可してよい
