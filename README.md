# agentfiles

コーディングエージェント（Claude Code・Codex・Cursor）の skill・hook・常時指示と、それらを手元のハーネスに入れる仕組み。

## 構成

| パス | 中身 |
|---|---|
| `skills/{shared,claude,codex}/<name>/` | skill。`shared` は Claude と Codex の両方、`claude`・`codex` はそのハーネスだけに配る。その skill だけが使うコマンドは `scripts/` に置く |
| `instructions/` | 常時読まれる指示。`source.md` が生成元で、`<harness>.md` が生成物（[bin/README.md](bin/README.md) の「常時指示の生成」） |
| `agents/{claude,cursor}/` | サブエージェントの定義 |
| `hooks/` | ハーネスの hook から呼ぶスクリプト（[hooks/README.md](hooks/README.md)） |
| `bin/` | 複数の skill や常時指示から使うコマンドと、人が使うコマンド（[bin/README.md](bin/README.md)） |
| `assets/viz/` | 図解の HTML が使う共通の CSS・JS |
| `PRINCIPLES.md` | skill・指示・hook を作る・直す前に読む原則 |
| `THIRD_PARTY_NOTICES.md` | 他の作品をもとにした skill と、もとの作品のライセンス |

## 入れ方

`install.sh` は、常時指示とサブエージェント定義への symlink を各ハーネスの置き場所に張り、skill を同期し、hook を各ハーネスの設定に登録する（[hooks/README.md](hooks/README.md)）。何度実行してもよい。

- skill は `~/.claude/skills`・`~/.codex/skills` に 1 つずつ symlink する。Cursor は `~/.claude/skills` も読むので、別には配らない
- Claude 用と Codex 用には、同名の skill（`consult` など）を置ける。同じハーネスに同名の skill が 2 つあるとエラーになる
- `bin/` は自分で `$PATH` に載せる

## 設定

マシンごとの値は `${XDG_CONFIG_HOME:-~/.config}/agentfiles/config.toml` から読む（環境変数 `AGENTFILES_CONFIG` で場所を変えられる）。

```toml
# agent-feedback pull の取り込み元（owner/name）
feedback_inbox = "owner/agent-inbox"

# この repo の skills/ と一緒に配る skill の置き場所。中は skills/ と同じく shared/・claude/・codex/ に分ける
[sources]
upstream = "~/path/to/upstream-skills"
work = "~/path/to/work-skills"
```

## この repo の外にあるもの

- 上流から取り込んだ skill（playwright-cli など）と、仕事用の skill は、設定の `[sources]` から配る
- skill-eval・claude-code-whats-new・pstack-whats-new は、非公開の dotfiles にある eval のケースやレポートを読み書きする
- Claude Code の `settings.json` の hook 以外の設定、定期実行（factory-tuning の定点観測、マージ済み worktree の削除）、`~/.agent` をほかの端末から開くための配信（`agent-url` が使う）は、dotfiles で設定している
