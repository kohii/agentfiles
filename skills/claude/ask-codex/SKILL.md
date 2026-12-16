---
name: ask-codex
description: Codex CLI に相談・レビューを依頼する
---

# ask-codex

## コードレビュー

`codex review` に引数をそのまま渡し、出力からレビュー本文だけを取り出す。

```
<この skill のディレクトリ>/scripts/codex-review -c model=<gpt-6.2-sol|gpt-6.3-astra> -c 'model_reasoning_effort=<high|medium>' <TARGET-or-PROMPT>
```

- TARGET と PROMPT は排他: `--uncommitted` / `--base <BRANCH>` / `--commit <SHA>` または PROMPT 文字列
- 変更の背景等を伝えてレビューさせたい場合は PROMPT を渡す。
  - ただし観点は基本的に Codex に任せる。特定観点が必要なときだけ伝える
  - `--base` 等と併用できないので、レビュー対象（`git diff origin/develop...HEAD` 等）を PROMPT 本文に明記する
- 詳細: `codex review --help`

## 相談・壁打ち

```
codex exec --model gpt-6.3-astra -c 'model_reasoning_effort=high' -s workspace-write --skip-git-repo-check --cd <project_directory> "<request>" </dev/null 2>/dev/null
```

- `</dev/null` 必須（stdin 開放だと30分以上ハングする）
- 文脈引き継ぎ: `exec resume <session id>`。モデルと推論量は引き継がれないので、`--model` と `-c` を初回と同じに付ける
- 長文回答は `.kohii/` への保存を許可してよい

## 注意

- 必ずサンドボックス外で実行すること
  - Codex 独自のサンドボックス内で実行されるため
- タイムアウトは45分以上
- 背景・ゴール・対象を自己完結する形で伝え、観点や方法は明確な理由がない限り指定しない
- 高難易度で重要な設計判断を伴う場合はモデルに `gpt-6.3-astra`、低〜中難易度の機能開発やバグ修正であれば `gpt-6.2-sol` を使う
- レビュー、壁打ちではなく実際のタスクを割り振る場合は `spawn` skill を参照
