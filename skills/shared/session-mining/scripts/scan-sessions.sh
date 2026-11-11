#!/bin/bash
# 前回以降に更新されたセッション jsonl を列挙する（Claude Code / Codex）

set -euo pipefail

STATE_FILE="${1:?state file path required}"
CLAUDE_DIR="${CLAUDE_PROJECTS_DIR:-$HOME/.claude/projects}"
CODEX_DIR="${CODEX_SESSIONS_DIR:-$HOME/.codex/sessions}"

newer=()
[ -f "$STATE_FILE" ] && newer=(-newer "$STATE_FILE")

[ -d "$CLAUDE_DIR" ] && find "$CLAUDE_DIR" -type f -name '*.jsonl' -not -path '*/subagents/*' "${newer[@]}"
[ -d "$CODEX_DIR" ] && find "$CODEX_DIR" -type f -name 'rollout-*.jsonl' "${newer[@]}"
exit 0
