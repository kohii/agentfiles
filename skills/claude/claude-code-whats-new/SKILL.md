---
name: claude-code-whats-new
description: Claude Code の changelog を週ごとに読み、日本語要約と、自分の設定への反映提案を作る。週次 routine から起動する。
disable-model-invocation: true
---

# Claude Code What's new

未読の週に出た Claude Code の更新を changelog から読み、日本語要約と、自分の設定への反映提案を `~/dotfiles/docs/claude-code-whats-new/` に残し、要約を HTML Artifact で図解する。反映は提案どまりで、レポート以外のファイルは変更しない。

## 情報源

- <https://code.claude.com/docs/en/changelog.md> — 版ごとのリリースノート（日付と Added / Changed / improvements / bug fixes）
  - 1MB を超えるので WebFetch では読まない。curl で取り、この skill の `scripts/changelog_weeks.py` に標準入力で渡す
  - スクリプトは引数なしで終わった週の一覧（版の範囲つき）を、週を渡すとその週の版の本文を出す
- 各機能の docs ページ — changelog の1行で何が変わったかが分からないときに読む。ページの一覧は <https://code.claude.com/docs/llms.txt>

## 手順

1. `git -C ~/dotfiles pull --ff-only` で最新にする。未コミットの変更とぶつかって失敗したら、作業ツリーに手を入れずに続け、そのことを応答に書く。`docs/claude-code-whats-new/<YYYY-wNN>.md` があればその週は処理済み（別のマシンで処理済みのことがある）
2. 週の一覧から未処理の週を決める。引数で週が指定されていればそれだけを扱う。ファイルが1つも無い初回は最新週だけ。未処理が3週を超えるときは新しい方から3週だけ扱い、飛ばした週を末尾に明記する
3. 扱う週の本文を出す。バグ修正の節は既定で件数だけになる。自分が使っている機能の退行や挙動の変化を確かめたいときだけ `--fixes` を付けて読む
4. `~/.claude/CLAUDE.md`、`~/dotfiles/agentfiles/`（skill・hook・常時指示）、dotfiles の `home/.claude/settings.json` を読み、ユーザーの使い方と現在の設定を把握する
5. 扱った週をまとめて1枚の HTML Artifact に図解し、publish する
6. 週ごとに `~/dotfiles/docs/claude-code-whats-new/<YYYY-wNN>.md` を書く。冒頭に Artifact の URL と、その週の版の範囲を置く
7. 書いたレポートだけを `git add` して commit し、push する。他の未コミット変更は巻き込まない。競合や push の失敗は報告だけして、無理に解決しない
8. セッションの応答には Artifact の URL と反映提案を出す（routine から無人で動くため、リンクが無いと気づかれない）

## 出力

### 要約

changelog は全変更の羅列なので、何を載せるかはここで選ぶ。影響が大きい順に並べ、判断軸は次の4つ。どれにも当たらないものは、自分の使い方に効くものだけを末尾に1行ずつまとめ、それ以外（使っていない IDE・プロバイダ・管理者向けの機能など）は載せない。

- settings.json / 環境変数の新しいキー
- skill・subagent・hook の仕様変更
- worktree と複数セッションの運用（持ち運び機から ssh / herdr でリモート接続する使い方）
- モデル・料金・制限の変化

同じ週の中で後の版が前の版を直したり取り消したりしていれば、最終的な状態を1項目にまとめる。

各項目に「何が変わったか」「自分の使い方にどう効くか」「根拠 URL」を書く。根拠 URL は changelog の版のアンカー（スクリプトの出力に載る）と、読んだ docs ページ。

### 図解（Artifact）

扱った週を1枚にまとめ、週ごとにセクションを分ける。設定キー・環境変数・コマンド名は原文のまま載せる。週をまたいで打ち消し合う変更（前週の上限が翌週に撤廃される等）は、その関係が読める形にする。

図解するのは要約まで。反映提案の差分はコピーして使うので md と応答に置く。

### 反映提案

`~/dotfiles/agentfiles/` と dotfiles への変更案を、対象ファイルと差分の形で示す。すでに設定済みのもの、既存 skill と重複するものは出さない。ハーネスが引き受けるようになった振る舞いと重なる、常時指示・skill・hook の記述があれば、削除も提案する。提案が無い週は「なし」と書く。ひねり出さない。
