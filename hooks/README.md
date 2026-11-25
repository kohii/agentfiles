# hooks

Claude Code・Codex・Cursor の hook から呼ぶスクリプト。人が実行するものではないので `bin/` に置かない。

- `<name>.py` が hook の本体で、`run <name>` が専用の Python で起動する
  - 専用の Python は、`install.py` が uv で `${XDG_DATA_HOME:-~/.local/share}/agentfiles/hooks-venv` に用意する。それが無いとき、標準ライブラリだけを使う hook は `python3` で動く
- 登録: `install.py` が `~/.claude/settings.json`・`~/.codex/hooks.json`・`~/.cursor/hooks.json` に書く。repo の `install.sh` からも実行される。どの hook をどのハーネスのどのイベントに登録するかは、`install.py` の `HOOKS` で決める
  - 他のツールの hook は残し、登録済みの hook は位置を変えない
  - Claude Code のコマンドは、repo が HOME の下にあれば `~` からのパスで書く。`settings.json` を複数のマシンで共有しても差分が出ない
  - Codex は、追加・変更した hook を `/hooks` で信頼するまで実行しない
- 検証: 専用の Python で `python -m unittest discover -s hooks -p test_hooks.py`

## Bash ガード

`bash-guard` は、Claude Code と Codex が Bash を実行する前に呼ぶ。ブランチの切り替え、シークレットの出力、検証を経ていない PR の ready を止める。

シェル構文を tree-sitter で解析し、コメント・引用文・heredoc の本文を、実行されるコマンドと区別する。Git の alias と `bash -c` などは展開して検査する。外部スクリプトの中身や、変数から組み立てたコマンドまでは追わない。

`cd` と `git -C` をたどって、どのリポジトリで実行されるかを割り出す。変数やコマンド置換があって割り出せないときは、検査の対象のコマンドだけを止めて、絶対パスで書くよう求める。hook は Bash ツールの Sandbox の外で動くので、`gh` もネットワークも使える。

### ブランチの切り替え

ブランチを切り替える `git checkout`・`git switch` と `gh pr checkout` を止め、代わりに worktree を作るコマンドを案内する。

### zsh の特殊変数

zsh で `status`（読み取り専用）や `path`（`PATH` と連動）に代入するコマンドを止める。代入した時点でコマンドが止まったり、後続のコマンドが見つからなくなったりするため。`for` のループ変数も対象。

### PR の節目

PR を ready にすることを「検証済み」の宣言として扱い、その前に checkout skill の品質チェックを求める。

報告の書式は checkout skill の「報告」にある。どの項目の行が要るかは、checkout skill の太字のラベルと、repo の `.agents/checkout.md` の太字のラベルから決める。

- `gh pr create`: `--body-file` を求める。自分のリポジトリへの PR では `--draft` も求める
- `gh pr create`・`gh pr edit` の `--body-file`: 作業記録に checkout の報告（`対象:` の行）があれば、全項目の行がそろい、レビューの下に件数を書いた行と code-review の行（件数か skip の理由を書く）があることを確かめる。draft の段階なので `blocked` は止めない
- `gh pr ready`: GitHub 上の PR 本文に「## 検証」節と作業記録があり、checkout の報告が1つだけで HEAD を対象にし、全項目の行がそろっていれば通す。`blocked` が残っているとき、レビューが skip のとき、ready を実行するセッションの `セッション:` 行が無いときも止める
- `git push`: 現在のブランチに ready の PR があれば止め、`gh pr ready --undo` で draft に戻すよう求める

fork から出す PR（head と base が別のリポジトリ）には、`--draft` も検証も求めない。

`gh` への問い合わせは 1 回 0.6 秒ほどかかる。`gh` が答えられない（オフライン、未認証、PR が無い）ときは通す。

### シークレットの出力

エージェントが見た値は、会話とセッションの記録（`~/.claude/projects/` など）に残り、API にも送られる。そのため、シークレットの値がツールの出力に出るコマンドを止める。ファイルの読み取りは `permissions.deny` の `Read(...)` と Sandbox で防げるが、`gh`・`git` など Sandbox の外で動くコマンド（`excludedCommands`）にはその禁止がかからないので、ここで止める。

- 値を出すもの
  - 認証情報を取り出すコマンド: `gh auth token`、`gcloud auth print-access-token`、`git credential fill`、`security find-generic-password -w`、`-o` を付けない `op read` など（`prints_secret()`）
  - 環境変数の一覧: 引数なしの `env`・`printenv`・`set`
  - シークレットらしい名前の変数を `echo`・`printf` で展開すること（`expands_secret()`）
    - 名前は末尾で判定する。`GITHUB_TOKEN`・`OPENAI_API_KEY`・`AWS_SECRET_ACCESS_KEY` は対象、`TOKEN_COUNT`・`MAX_TOKENS`・`AWS_ACCESS_KEY_ID` は対象外
    - `'$X'`（展開されない）と `${#X}`（長さだけ）は通す
- 値が出力に届かなければ通す（`reaches_output()`）
  - 変数やコマンドの引数に入る: `GH_TOKEN=$(gh auth token) gh api user`。`echo "$(gh auth token)"` は出力に出るので止める
  - ファイルか `/dev/null` へリダイレクトする: `gh auth token > /tmp/t`。`>&2` と `/dev/stderr` は出力に出るので止める
  - 標準入力を読むだけのコマンドへパイプする: `pbcopy`、`wc`、`docker login --password-stdin` など（`consumes()`）。`head`・`jq`・`tee` などは値をそのまま出すので止める
- 見ないもの
  - `cat` でのファイルの読み取りや、`python -c` での出力。ファイルは `permissions.deny` と Sandbox で守る
  - シークレットらしくない名前の変数を経由した表示（`X=$(gh auth token); echo $X`）

## skill ガード

`skill-guard` は、Claude Code がファイルを書く前と、コネクタ（MCP）のツールを使う前に呼ぶ。読み忘れやすい skill を、それが要る操作の前に読ませる。

Bash で `.md` に書くコマンド（リダイレクト・`tee`・`sed -i` / `perl -i`）も、ファイルの書き込みとして扱う。ファイルを書くスクリプト（`open(..., 'w')`・`write_text` など）を含むコマンドは、そこに出てくる `.md` のパスすべてを書くものとみなす。

| 操作 | 要る skill |
|---|---|
| git 管理下の `.md`、git 管理外の `.html`、`visualize` / `review-map` / `design-doc` ディレクトリの `.html`（`viz-new` と `design-doc` skill の出力先） | `technical-writing` |
| `AGENTS.md`・`CLAUDE.md`・`CLAUDE.local.md`・`SKILL.md`、パスに `skills` ディレクトリを含む `.md`（symlink の解決前後のどちらか） | `instruction-writing` |
| コネクタでのページ・メッセージ・コメントの投稿（`POSTS` のツール）。200字に満たない短い文は除く | `technical-writing` |

- 通す条件: その会話の transcript に、skill の読み込みか `<skill>/SKILL.md` の Read が記録されている
  - サブエージェントは自分の transcript で判定する。親が読み込んでも、子の文脈には入っていない
- transcript が読めないときは通す

## 応答の言語の検査

`language-guard` は、Claude Code が応答を終えるときと、ユーザーに質問する（AskUserQuestion）前に呼ぶ。最後の応答や質問が英語なら、日本語で書き直させる。

- 本文の最初と最後の文だけで判定する。英語の箇条書きや識別子が途中に並ぶ日本語の返信も通る
- コードブロック・インラインコード・引用・テーブル・URL・パスは本文に含めない。英文の下書きは、コードブロックか引用に入れれば通る
- 質問は、最初の質問文に日本語が無ければ英語とみなす。選択肢は見ない
- 短い応答は通す。依頼の言語は見ない（英語で依頼されても日本語で返させる）
- 応答を書き直させるのは 1 回だけ（`stop_hook_active` のときは通す）。英語の質問は毎回止める

## 文章の検査

`writing-lint` は、エージェントが書いた `.md`・`.html` から `technical-writing` skill が避ける表現を探し、見つけた箇所を伝えて書き直させる。

- 規則: 機械的に判定でき、誤検出の少ないものだけ。足すときは `writing-lint.py` の `NG` に書く
- 対象外: コードブロック、`<pre>`・`<code>`・`<script>` などの中身、バッククォートや「」で囲んだ部分。引用は表現の紹介であって、その表現を使っているわけではないため
- 範囲: Edit と `apply_patch` による更新では書いた行だけ、Write と新規作成ではファイル全体

違反は、Claude Code と Codex には exit 2 と stderr で、Cursor には JSON の `additional_context` で伝える。Cursor は exit 2 を deny として扱うため。

`hooks/run writing-lint <file>...` はファイル全体を検査し、違反を `path:line: メッセージ` の形で出して exit 1 で終わる。引数がなければ、hook として標準入力の JSON を待つ。
