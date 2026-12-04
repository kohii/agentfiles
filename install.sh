#!/bin/bash
# この repo の常時指示・サブエージェント定義・skill・hook を、手元の Claude Code・Codex・Grok に入れる。
# 何度実行しても同じ結果になる。
set -euo pipefail

repo_dir="$(cd "$(dirname "$0")" && pwd)"
codex_home="${CODEX_HOME:-$HOME/.codex}"

# 置き場所に symlink 以外のもの（手で書いたファイルなど）があれば、消さずに止める
link() {
    local source="$1" target="$2"
    if [ -e "$target" ] && [ ! -L "$target" ]; then
        echo "install.sh: symlink でないものがあるので置き換えない: $target" >&2
        return 1
    fi
    mkdir -p "$(dirname "$target")"
    ln -snf "$source" "$target"
}

"$repo_dir/bin/agent-instructions" render
link "$repo_dir/instructions/claude.md" "$HOME/.claude/CLAUDE.md"
link "$repo_dir/instructions/codex.md" "$codex_home/AGENTS.md"
link "$repo_dir/instructions/grok.md" "$HOME/.grok/rules/AGENTS.md"
link "$repo_dir/agents/claude" "$HOME/.claude/agents"
link "$repo_dir/agents/grok" "$HOME/.grok/agents"

# Grok は ~/.cursor の指示と hook も読む。以前の symlink と hook が残ると二重になる。
retire() {
    local target="$1" dest
    [ -L "$target" ] || return 0
    dest="$(readlink "$target")"
    case "$dest" in
        "$repo_dir"/*) rm -f "$target" ;;
    esac
}
retire "$HOME/.cursor/AGENTS.md"
retire "$HOME/.cursor/agents"
"$repo_dir/bin/agent-skills" sync
python3 "$repo_dir/hooks/install.py"
