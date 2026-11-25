---
name: ci-fix-loop
description: CI の結果を確認し、失敗があれば原因特定・修正・ローカル検証・push を繰り返して CI を通す。
---

# CI Fix Loop

対象は `$ARGUMENTS`（ブランチ名・PR 番号・PR URL）。省略時は現在のブランチ。この skill の `scripts/gh-ci-result` は 1 回に 1 対象なので、複数あれば対象ごとに実行する。

## 結果取得

`scripts/gh-ci-result --report-file <path> $ARGUMENTS` で全 run の完了を待ち、失敗ログをファイルに得る（長いので stdout に出さない）。

- `CI_STATUS=success` → 完了を報告して終了
- `CI_STATUS=no_runs`（run が 1 件も登録されない）→ CI が走らない状態。多くは PR の衝突で、分かれば `CI_FAILURE_SUMMARY` に出る。GitHub のスタックに入った PR は、base と衝突しなくても main との衝突で止まるので、両方を確かめる。スタックの依存関係を保って解消する（rebase・force-push してよい）
- `NO_FAILED_JOB` の付いた run（ジョブが作られずに失敗した）→ 出力のとおり `gh run rerun` して結果取得に戻る
- `CI_STATUS=error`（gh が失敗し続けた）→ `CI_FAILURE_SUMMARY` のエラーをユーザーに報告して止まる
- サンドボックス外で、バックグラウンドで実行する

## 修正

レポートから失敗箇所とカテゴリ（テスト/ビルド/lint/型）を特定する。原因が絞れなければ `debugging` skill に従う。

- フレーキー・タイムアウト・ネットワーク依存など、リランで直る見込みが立つなら `gh run rerun <RUN_ID> --failed`（RUN_ID はレポート内）して結果取得に戻る
- push 前に、CI で失敗したチェックをローカルで実行して通す

## 停止条件

CI が通るまで繰り返し、結果を見るまで完了を報告しない。同じエラーが 3 回続いたら、状況をユーザーに報告して止まる。
