# 指標の定義と集計の範囲

`scripts/metrics.py` が直近 N 日（既定 28 日）を集計する。指標は状態の兆候であって目標ではない。1 つの値を良くするための打ち手は選ばず、checklist.md のギャップを埋めた結果として動くかを見る。

集計の範囲は指標のグループで違う。

- `sessions`: このマシンにある自分のセッションログ（`~/.claude/projects`、`~/.codex/sessions`）。他のマシンや他のメンバーのセッションは入らない
- `git` / `github`: repo 全体。`my_merged_prs` と `human_turns_per_pr` だけは、gh で認証した自分の PR

## sessions: この repo で人が始めたセッション

cwd が main worktree か linked worktree（`<main>-worktree/` か `<main>/.claude/worktrees/` の下）のセッションを数える。Claude Code のセッションと、Codex の CLI セッション（exec と subagent は除く）が対象。

| 指標 | 定義 | 読み方 |
| --- | --- | --- |
| `sessions` / `user_turns` | セッション数と、人が打った発言の総数 | 量の目安 |
| `turns_per_session` | 発言数の中央値 | 単独では良し悪しを言えない。大きな依頼が増えれば上がる |
| `correction_rate` | 訂正らしい発言（session-mining の正規表現）÷ 全発言 | 下がるのが良い。偽陽性を含むので、上がったら発言を読む |
| `interrupts_per_session` / `rejects_per_session` | 人による中断、ツール実行の拒否 | 下がるのが良い |
| `tool_error_rate` | 失敗したツール呼び出し ÷ 全呼び出し | 環境の摩擦。上がったら session-mining の `aggregate.py` で内訳を見る |
| `sandbox_bypass_per_session` | Sandbox 外で実行した Bash の数（Claude のみ） | gh や ssh など必要な分を含む。内訳を見て、Sandbox 内で動かせるはずのものを探す |
| `skill_uses` | Claude のメインのセッションでの、skill と slash command の呼び出し回数 | Codex と subagent からの呼び出しは入らない。0 回の skill は、Claude Code の `/skill-doctor` の結果と合わせて、削るか description を直す候補にする |

## git / github

| 指標 | 定義 | 読み方 |
| --- | --- | --- |
| `commits` / `fix_ratio` / `reverts` | origin の既定のブランチに入った非 merge コミット、件名が `fix` で始まる割合、revert 数 | `fix_ratio` と `reverts` は品質のガードレール。生産量が増えてもこれらが悪化していないか |
| `merged_prs` / `my_merged_prs` | 期間内にマージされた PR、そのうち自分が作ったもの | 生産量 |
| `lead_time_h_median` | PR 作成からマージまでの時間の中央値 | レビュー待ちの長さ |
| `by_type` | PR タイトルの種類（`fix(scope): …` の `fix`）ごとの、マージ数、マージまでの時間の中央値、すり抜けた数、PR 1 本あたりの人の発言数 | 待ちが長く、すり抜けておらず、人の発言が少ない種類は、人のレビューを省く候補 |
| `by_label` | 同じ値を PR のラベルごとに出す。複数のラベルが付いた PR は、それぞれのラベルで数える | PR を種類のラベルで分けている repo では、こちらで見る |
| `pr_ci_wait_min_median` | PR の commit ごとに、最初の CI run の開始から最後の run の終了までの分数の中央値 | エージェントが検証結果を待つ時間。長いと手番が途切れる |
| `pr_size_median` | マージされた PR の追加 + 削除行数の中央値 | 大きいほどレビューが重い |
| `main_ci_failure_rate` | 既定のブランチへの push で走った CI run のうち、success・skipped・cancelled・neutral 以外で終わった割合 | 検証の漏れ |
| `escaped_prs` / `escape_rate` | 期間内にマージされた PR が本文の `Regressed-by: #<番号>` で名指しした PR の数と、期間内のマージ数に対する割合。名指しされた PR のマージは期間より前でもよい。`escapes` は名指しされた PR ごとの、名指しした PR | 検査とレビューをすり抜けた変更が、この期間に見つかった量。品質のガードレール |
| `regressed_by_coverage` | 不具合修正の PR のうち、`Regressed-by` を書いたものの割合 | 低いと `escape_rate` は実際より低く出る |
| `stale_open_prs` | 14 日以上更新のない open PR | 仕上がらずに溜まった作業。増えたら新しい作業より整理を優先する |
| `human_turns_per_pr` | 自分のセッションの発言総数 ÷ `my_merged_prs` | 自律度。下がるほど、PR 1 本あたりの人の手間が少ない |
| `prs_with_sessions` | 自分の PR のうち、本文（作業記録）に書かれたセッション ID がこのマシンのセッションに当たるものの数 | `by_type` と `by_label` の発言数は、この PR だけで出す。複数の PR に書かれたセッションの発言は等分する。どの PR にも書かれていないセッション（計画、調査）の発言は入らないので、全体の `human_turns_per_pr` より小さく出る |

## feedback / assets

- `feedback.open`: このマシンの agent-feedback の受信箱にある、この repo の記録数。溜まり続けるなら、還元が回っていない
- `assets.*`: 指示の行数、rules、skill、subagent、エージェントの hook、CI の workflow、テストファイル、存在しないパスへの参照の数。増えたこと自体は改善ではない。指示の行数と skill の数は、増えたら効いているか確かめる

## 取得できないとき

取得に失敗した値は null になり、理由が `errors` に入る（gh の未認証、オフライン、Sandbox 内など）。マージした PR は 1 週間ずつ取る。1 週間に 1000 本以上あると数え漏れが出るので、`errors` に入る。`--diff` は `errors` を「取得できなかった」として出し、変化なしとは扱わない。
