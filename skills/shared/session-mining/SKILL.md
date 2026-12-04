---
name: session-mining
description: 過去の Claude Code / Codex セッション（jsonl）を走査し、繰り返し発生した課題パターンを findings JSONL として抽出する。ユーザー発言だけを索引化する scripts/user-turns.py も持つ。
disable-model-invocation: true
---

# Session Mining

過去セッションから「気づかれていない繰り返し」を機械的に拾うバッチ。出力は findings のみで、修正は行わない。

## scripts

この skill の `scripts/` にある。

- `user-turns.py [--since <file>] [<jsonl>...]`: 人が打った発言だけを `:<行番号>` 付きで一覧にする（Claude / Codex）。割り込みで打った発言も含む。エージェントが投げたプロンプト、compaction サマリ、Codex の exec / subagent セッションは除く
- `extract-dialogue.py <jsonl> [--around <line> [--before N] [--after N]]`: 1 セッションの対話を圧縮して読む。`--around` で特定の発言の前後だけ（その範囲では全ツール呼び出しも出す）
- `extract-signals.sh <jsonl>`: Claude 専用。tool_use も含む圧縮
- `aggregate.py` / `scan-sessions.sh` / `update-state.sh`: 下記ワークフロー用（Claude / Codex の両方）

## 出力先

セッション全体を横断するためグローバル固定パスを使う（`agent-workdir` の repo スコープは使わない）。

- findings: `~/.agent/session-mining/findings/<YYYYMMDD-HHmm>.jsonl`
- state: `~/.agent/session-mining/last-run`

## ワークフロー

1. `scripts/scan-sessions.sh <state-file>` を実行し、前回以降に更新された jsonl パスを得る。0 件なら "no new sessions" と報告して終了
2. `scripts/aggregate.py <out-dir> <jsonl...>` で横断集計する（入力を省略すると両方の全件）。`summary.txt` の反復エラー・Sandbox 無効化率・skill 使用数はそのまま findings の材料になり、末尾の深掘り候補から読むセッションを選ぶ
3. 選んだ jsonl を `scripts/extract-dialogue.py <jsonl-path>`（対話のみ）または `scripts/extract-signals.sh <jsonl-path>`（tool_use も含む）で圧縮して読み、次のパターンを抽出する
   - user の明示的訂正・指示の取り消し
   - 同じ指示や説明の繰り返し（前段の skill / CLAUDE.md の内面化が弱いシグナル）
   - 同じ判断を 2 回以上やり直したループ
   - tool 実行失敗の workaround（hook / 権限 / 環境差）
   - skill / CLAUDE.md の文面と実挙動の乖離
   - `aggregate.py` の訂正候補（`corrections`）は正規表現の当たりであり偽陽性を含む。レビュー依頼文や skill 本文の貼り付けは除外して読む

`parse_status=unavailable` は「発言やツールがゼロ」と解釈せず、未対応形式や読めないログとして形式を確認する。Codex のツール記録はバージョンや起動方法で粒度が異なるため、Claude と Codex の `tool_uses` を単純比較しない。
4. 同一パターンが複数セッションに渡って観測されたら 1 件に集約し `session_count` に反映する
5. findings JSONL に 1 行 1 finding で追記する
6. `scripts/update-state.sh <state-file>` で state を現在時刻に更新

### 中断保護（大量 jsonl 処理時）

セッション上限やモデル切断で途中停止しうるため、以下のパターンで進める:

- ステップ 3〜4 の途中結果は `~/.agent/session-mining/findings-partial/chunk-<N>.jsonl` に順次書き出す（N はチャンク番号）
- 全チャンク完了後にまとめて集約・重複排除し、`findings/<YYYYMMDD-HHmm>.jsonl` に単一ファイルとして出力してから state 更新
- `findings-partial/` は集約完了後も削除せず残す（監査用）

### 再開手順

再実行時、`findings-partial/` に chunk が残っていたら:

1. 既存 chunk を全て読み込み、パターン単位で集約（`evidence_count` / `session_count` を合算）
2. 集約後の合計が元 chunk の合計と一致することを検証
3. `findings/<新タイムスタンプ>.jsonl` に書き出し、state を更新
4. その後、通常フロー（ステップ 1〜）で残り jsonl を処理

## finding 形式（1 行 1 JSON オブジェクト）

| キー | 説明 |
|---|---|
| `pattern` | 観測パターンの 1-2 文サマリ |
| `cause_hypothesis` | 指示・skill 側の原因仮説 1 文 |
| `evidence_count` | 観測回数 |
| `session_count` | 観測されたセッション数 |
| `suggested_layer` | `structure` / `auto_detect` / `automation` / `doc` / `skill` / `memory` |
| `candidate_target` | 反映先候補のパス。低確信なら `null` |
| `confidence` | `low` / `medium` / `high` |

`suggested_layer` は解決手段の確実な順（構造 → 自動検出 → 自動実行 → ドキュメント → エージェントへの指示・記憶）に対応する。

## ガードレール

- findings は `~/.agent/session-mining/` 配下にのみ書く（Git 管理外）
- pattern / cause_hypothesis に literal の人名・組織名・URL・パスを残さず、再現可能な pattern に要約する
- 確信度の低い finding も捨てずに `confidence: low` で残す（採否は読み手に委ねる）
