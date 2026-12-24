# hooks

Claude Code・Codex・Grok の hook から呼ぶスクリプト。

- `<name>.py` が本体で、`run <name>` が専用の Python（`install.py` が uv で `${XDG_DATA_HOME:-~/.local/share}/agentfiles/hooks-venv` に用意）で起動する。それが無いとき、標準ライブラリだけを使う hook は `python3` で動く
- `install.py` が、各ハーネスの設定（`~/.claude/settings.json`・`~/.codex/hooks.json`・`~/.grok/hooks/agentfiles.json`）に hook を登録する。どの hook をどのイベントに登録するかは `HOOKS` で決める。repo の `install.sh` からも実行される
  - 他のツールの hook と、登録済みの hook の位置は変えない
  - Claude Code には、repo が HOME の下にあれば `~` からのパスで書く。`settings.json` を複数のマシンで共有しても差分が出ない
  - Codex は、追加・変更した hook を `/hooks` で信頼するまで実行しない

## bash-guard

Claude Code と Codex が Bash を実行する前に、次のコマンドを止める。

- ブランチを切り替える `git checkout`・`git switch`・`gh pr checkout`。代わりに worktree を作るコマンドを案内する
- zsh で `status`（読み取り専用）や `path`（`PATH` と連動）に代入するもの。`for` のループ変数も含む
- PR の節目で、checkout skill の品質チェックを経ていないもの（下記）
- シークレットの値を出力するもの（下記）

シェル構文を tree-sitter で解析し、コメント・引用文・heredoc の本文を除く。Git の alias と `bash -c` などは展開して検査する。`cd` と `git -C` から実行先の repo を割り出し、割り出せなければ絶対パスで書くよう求める。

### PR の節目

PR を ready にすることを「検証済み」の宣言として扱う。どの項目の報告が要るかは、checkout skill と repo の `.agents/checkout.md` の太字のラベルから決める。

- `gh pr create`: `--body-file` を求める。自分の repo への PR では `--draft` も求める
- `gh pr create`・`gh pr edit` の `--body-file`: checkout の報告があれば、全項目の行とレビューの行がそろっていることを確かめる
- `gh pr ready`: PR 本文に「検証」節（英語のテンプレートなら「Verification」）と、HEAD を対象にした checkout の報告が 1 つだけあり、全項目がそろい、`blocked` も、ユーザーの発言を引用していないレビューの skip も無く、実行中のセッションの `セッション:` 行があれば通す
- `git push`: push 先のブランチ（refspec の宛先、無ければ upstream）に ready の PR があれば止め、draft に戻すよう求める

本文ファイルはコマンドの実行前に読むので、同じ呼び出しの中で書いた内容は検査に反映されない。

fork からの PR と、`gh` が答えられない（オフライン、未認証、PR が無い）ときは通す。

### シークレットの出力

エージェントが見た値は会話の記録に残り、API にも送られる。ファイルの読み取りは `permissions.deny` と Sandbox で防げるが、Sandbox の外で動く `gh`・`git` などには効かないので、ここで止める。

- 止めるもの: 認証情報を取り出すコマンド（`gh auth token`・`op read` など）、引数なしの `env`・`printenv`・`set`、シークレットらしい名前（`*_TOKEN`・`*_API_KEY` など）の変数の `echo`・`printf`
- 通すもの: 値が出力に届かないとき。変数や引数に入れる、ファイルへリダイレクトする、`pbcopy`・`docker login --password-stdin` など標準入力を読むだけのコマンドへパイプする

## skill-guard

Claude Code がファイルを書く前、コネクタ（MCP）のツールを使う前、skill を呼ぶ前に、要る skill を読ませる。その会話の transcript に、skill の読み込みか `<skill>/SKILL.md` の Read が無ければ止める。サブエージェントは自分の transcript で判定する。

| 操作 | 要る skill |
|---|---|
| git 管理下の `.md`、git 管理外の `.html`、`visualize`・`review-map`・`design-doc` ディレクトリの `.html` | `technical-writing` |
| `AGENTS.md`・`CLAUDE.md`・`CLAUDE.local.md`・`SKILL.md`、パスに `skills` を含む `.md` | `instruction-writing` |
| コネクタでのページ・メッセージ・コメントの投稿（200字未満を除く） | `technical-writing` |
| `code-review` skill の呼び出し | `review-fix-loop`（レビューの対象の渡し方） |

Bash でのリダイレクト・`tee`・`sed -i` や、ファイルを書くスクリプトに出てくる `.md` も書き込みとして扱う。

## language-guard

Claude Code が応答を終えるときと AskUserQuestion の前に、英語なら日本語で書き直させる。

- 応答は、コード・引用・テーブル・URL・パスを除いた本文の最初と最後の文で判定する。短い応答は通す。書き直させるのは 1 回だけ
- 質問は、最初の質問文に日本語が無ければ毎回止める

## writing-lint

エージェントが書いた `.md`・`.html` から、`technical-writing` skill が避ける表現を探して書き直させる。規則は `writing-lint.py` の `NG` にあり、機械的に判定でき誤検出の少ないものだけを置く。

- コードブロック・`<code>` などの中身と、バッククォートや「」で囲んだ部分は検査しない
- Edit と `apply_patch` では書いた行だけを、Write ではファイル全体を検査する
- Grok は違反を JSON の `additionalContext` で伝え、exit 0 で戻る。`cursor_version` がある入力は、exit 2 が deny になるので `additional_context` で伝える
- `hooks/run writing-lint <file>...` で手元のファイルも検査できる
