---
name: ask-claude
description: Claude Code CLI に壁打ち・レビューを依頼する
---

# ask-claude

## 相談・レビュー・調査

```bash
claude --effort <high|xhigh> --model opus -p "<request>"
```

- 通常は opus を使う。最高難易度または最重要局面では effort を xhigh にする
- Sandbox 外でプロジェクトルートから実行する
- タイムアウトは30分
- 出力はファイルにリダイレクトせず直接受け取る。リダイレクトすると exit 0 で戻ってもファイルが空のことがある（数分後に中身が入る）
- 背景・ゴール・対象を自己完結する形で伝え、観点や方法は明確な理由がない限り指定しない
- 依頼の末尾に `※ consult skill に委譲しないこと` を付ける
