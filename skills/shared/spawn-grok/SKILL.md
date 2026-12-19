---
name: spawn-grok
description: 実装・調査タスクを Grok に任せる。ユーザーに指示されたときに使う。
---
# spawn-grok

依頼文は `delegate` skill で作り、契約まで含めて1つの文字列で渡す。長い依頼はファイルに書いて `"$(cat <file>)"` で渡す。Sandbox 外で実行し、タイムアウトは通常60分以上。

```bash
grok --sandbox enabled --trust --always-approve --model grok-4.7-high --cwd <プロジェクトのルートの絶対パス> -p "<request>"
```

- 前回文脈を引き継ぐなら `-p` の前に `--continue`。通常は引き継がない
