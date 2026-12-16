---
name: spawn
description: 実装・調査タスクを外部の中堅エンジニアに任せる。ユーザーに指示されたときに使う。
---
# spawn

依頼文は `delegate` skill で作り、契約まで含めて 1 つの文字列で渡す。長い依頼はファイルに書いて `"$(cat <file>)"` で渡す。Sandbox 外で実行し、タイムアウトは通常 60 分以上。ユーザーの指定がなければ Codex。

## Codex

```bash
codex exec --model gpt-6.2-sol -c 'model_reasoning_effort=medium' -s workspace-write --cd <プロジェクトのルートの絶対パス> "<request>" </dev/null 2>/dev/null
```

- `</dev/null` 必須。stdin 開放だと 30 分以上ハングする
- 前回文脈を引き継ぐなら `exec resume <session id>`。モデルと推論量は引き継がれないので、`--model` と `-c` を毎回付ける
- model と effort: 通常は `gpt-6.2-sol` / `medium`、低難易度は `gpt-6-luna` / `xhigh`、重要な設計判断を伴うなら `gpt-6.3-astra` / `medium`

## Grok

```bash
grok --sandbox enabled --trust --always-approve --model grok-4.7-high --cwd <プロジェクトのルートの絶対パス> -p "<request>"
```

- 前回文脈を引き継ぐなら `-p` の前に `--continue`。通常は引き継がない
