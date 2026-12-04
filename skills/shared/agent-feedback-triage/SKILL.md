---
name: agent-feedback-triage
description: agent-feedback の受信箱に溜まった記録を棚卸しし、再発防止策を決めて反映する。
disable-model-invocation: true
---
受信箱 `~/.local/state/agent-feedback/inbox.md` と、前回以降のセッションログにあるユーザーの発言を突き合わせ、同じ困りごとをまとめて再発防止策案を練る。受信箱はマシンごとに独立しており、このマシンで起きた分と、このマシンが取り込むクラウドのセッションの分が入る。

## 材料を集める

1. `agent-feedback pull` でクラウドのセッションから届いた分を受信箱に取り込む（Sandbox 外で実行する。取り込み元が無いマシンでは飛ばす）。続けて `agent-feedback archive` で受信箱を退避して空にし、出力されたファイルを上から読む（作業中に届く記録は次回に回る）
2. `session-mining` skill の `scripts/user-turns.py --since ~/.local/state/agent-feedback/last-triage` で、前回以降にユーザーが打った発言を一覧にする（Claude / Codex 両方。`last-triage` が無ければ 2 週間前の日付で `touch -t` して作る）
   - 受信箱は「エージェントが訂正に気づいた分」しか無い。気づかなかった訂正はここでしか拾えない
   - 一覧は索引であって材料ではない。訂正らしい発言は同じ skill の `scripts/extract-dialogue.py <path> --around <line>` で前後（エージェントが何をしていて、何に対して言われたか）を読んでから扱う。発言だけで一般化しない
3. 受信箱の見出しにあるセッション ID からも transcript を引いて前後関係を確かめる（Claude: `~/.claude/projects/*/<id>.jsonl`、Codex: `~/.codex/sessions/**/rollout-*-<id>.jsonl`）。クラウドのセッションの transcript は手元に無いので、エントリの本文だけで判断する。長い transcript の読み取りはサブエージェントに移譲してよい

## 対応を決める

採用するのは、半年後も真で、将来の判断を変えるものだけ（SHA・パス・版数のような短命な事実は残さない）。既に指示に書いてあるのに守られなかったなら、書き方と配置を直す。

- まずエージェントがなぜそう動いたかの仮説を立てる
- 対応先（仕組みか指示か、どこに置くか）と書き方は `instruction-writing` と `technical-writing` に従い、経緯（きっかけの記録と、そのときのハーネスとモデル）をコミットメッセージに書く
- 特定の状況でしか役に立たない指示を書いてはいけない。一般化・蒸留した価値あるルールとして記述するか、活かせそうにないフィードバックなら捨てる
- 常時指示に足すのは、よほど重大な誤りを防ぐものだけ。それ以外は skill に置くか捨てる
- 何もしないと決めたものも含め、判断の経緯はコミットメッセージに書く。先送りするものは、対象リポジトリの issue などに移すか、退避ファイルから受信箱へ書き戻す
- 対象リポジトリの skill・hook・スクリプト・lint・テスト・`REVIEW.md` で直すもので、そのリポジトリが `factory-tuning` skill の対象（`~/.agent/<repo>/factory/root` がある）なら、退避ファイルから受信箱へ書き戻して任せる
- そもそも受信箱に書くべきでない情報が集まっていたら、 `agent-feedback` skill の description や本文を調整する。
- 変更案は main ブランチの未コミットの変更として反映し、変更内容と理由を図解してユーザーに確認を依頼する
- 終わったら `touch -r <退避したファイル> ~/.local/state/agent-feedback/last-triage`（作業中の発言は次回に拾う）
