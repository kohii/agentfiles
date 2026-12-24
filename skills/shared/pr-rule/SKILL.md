---
name: pr-rule
description: GitHubでPRを作成・更新・コメントする時のルール。これらの操作の直前で使う。
---
※ fork して他オーナーのリポジトリへ出す PR ではこのルールの対象外

## draft と ready

- `--draft` で作り、`checkout` skill を終えて本文の検証と作業記録を書いたら `gh pr ready` にする。ready は「この HEAD を検証した」という宣言
- ready にしたら `ci-fix-loop` skill で CI を監視する
- `blocked` が残る報告では ready にしない
- ready な PR に push するときは先に `gh pr ready --undo` で draft に戻す。影響を受ける確認をやり直し、対象を新しい HEAD にしてから ready にし直す
- draft のまま渡すのは、`blocked` が残るときと、ユーザーが求めたときだけ

## PR 本文

ファイルに書き、`gh pr create` / `gh pr edit` に `--body-file` で渡す。hook がコマンドの実行前に本文を検査するので、ファイルへの書き込みと `gh` は別の呼び出しに分ける。置き場は worktree 内の `.kohii/PR_BODY.md`。既存の PR を直すときは `gh pr view --json body -q .body` から起こす。

本文は、読み手が diff を開く前に1分で変更を掴めるようにする。50行以内を目安に次の節をこの順で置き、書くことのない節は省く。

- `## なぜ` — どんな場面で何が問題だったか、この変更で何が変わるか
- `## 変更内容` — 利用者や呼び出し元から見た変更点
- `## スコープ` — 扱う範囲、意図して扱わなかったこと、割り切ったこと
- `## 代替案` — 採らなかった案のうち、レビュアーが聞きそうなものとその理由
- `## トレードオフ` — この変更で利用者や呼び出し元が失うもの、変わるほかの挙動、性能の低下
- `## 影響範囲` — 誰・何に影響するか。なぜ安全か。何が壊れうるかと戻し方
- `## 検証` — 後述

リポジトリに PR テンプレートがあればその形式で上の内容を書く。テンプレートの節に収まらない内容は、節を足して書く。

- `technical-writing` skill で磨く
- 同スタック内の PR の順序は GitHub が PR 画面に表示するので書かない
- UI が変わる PR はスクリーンショットまたは録画を、`gh pr create` / `gh pr edit` の `--attach` で添付する
  - 見た目やバリエーションは文章で説明するより画像で示す
  - 切り抜きなどの加工をした画像は、添付する前に開いて確かめる
- Linear の関連 Issue があれば書く
  - `Closes <issue番号>` → PR マージで自動 Done
  - `Refs <issue番号>` → 関連づけ
- 不具合の修正では、その不具合を入れた PR を `Regressed-by: #<PR番号>` の行で書く。検査をすり抜けた変更を数えるのに使う

### 検証

「## 検証」節は、読み手がこの変更をどこまで信じてよいかを判断するために書く。

- 何をどう動かして何を見たか。修正前に落ちるテスト、アプリでの操作と結果など、確かさが伝わる形で書く
- 確かめていないことがある場合、それができなかった理由や代わりの根拠
- CI で分かること（lint・型・テストの通過）は書かない

### 作業記録

本文の最後に、作成者が後で見返すための記録を畳んで置く。この PR を作ったセッションと関連文書を辿れるようにする。

```markdown
<details>
<summary>作業記録</summary>

- セッション: claude/claude-opus-5-5 · 6f1d2c3a-8b4e-4c2a-9d7f-1e5b3a0c9d24 · 2026-11-15T16:43+09:00 · PR 作業記録の改善
  - きっかけ: [Sentry](https://…) からの自動修正
- 関連文書:
  - 計画: ~/.agent/dotfiles/plans/work-record.md
  - design doc: ~/.agent/dotfiles/design-doc/work-record.src.html
(checkout skill の報告。`- 対象:` の行から始まる)

</details>
```

- 「セッション」には、`agent-session` の出力をそのまま置く。別のセッションで手を入れたり ready にしたりするなら、そのセッションで実行して行を足す
- 「きっかけ」には、そのセッションの起点（人の依頼、アラート、定期実行など）を書く。並列開発していると PR の出どころがわからなくなるため
- 「関連文書」にはこの PR のために作った計画・design doc などがあればそのパスや URL を書く。`agent-url` が URL を出せるなら添える
- 報告の証拠が本文に書いたことと同じなら、繰り返さずに節の名前で指す

## PR 作成

- スタックの PR は前段のブランチを base に作り、`gh stack link 41 42 43` のように stack 全体の PR 番号を bottom→top 順に並べて GitHub の stack に登録する（PR を積むたびに全番号で再実行する。既存分は変更されない）
  - `init` / `add` / `checkout` / `rebase` などローカル追跡系の git stack サブコマンドはブランチを切り替えるため、worktree 運用では使わない
- PR を作ったあとに、理解が難しそうなところがあればインラインのレビューコメントを付けて、読み手の理解を助ける
  - 自明なものやコードコメントを読めば分かるものは付けない。ミニマムで OK

## コメント

- 先頭に種別を示すバッジを置く（人間のコメントと一目で区別できるようにする）
  - `![agent:note](https://img.shields.io/badge/agent-note-blue)` — 読み手の理解を助ける注釈
  - `![agent:review](https://img.shields.io/badge/agent-review-orange)` — レビューの指摘
  - `![agent:comment](https://img.shields.io/badge/agent-comment-lightgrey)` — それ以外
- `technical-writing` skill を使用。ですます調は使わない
