#!/bin/bash

set -euo pipefail

JSONL="${1:?jsonl path required}"
[ -f "$JSONL" ] || { echo "session-mining: missing $JSONL" >&2; exit 1; }

# Emit a compressed transcript: user text, assistant text, tool_use names, tool errors.
# Drops: thinking blocks, non-error tool_result bodies, large embeddings.
jq -R 'fromjson?' < "$JSONL" | jq -r '
  select(.type == "user" or .type == "assistant")
  | .type as $role
  | (.message.content // []) as $content
  | (
      if ($content | type) == "string" then
        "[" + $role + "] " + $content
      else
        $content[]
        | if .type == "text" then
            "[" + $role + "] " + (.text // "")
          elif .type == "tool_use" then
            "[tool_use] " + (.name // "") + " " + ((.input // {}) | tostring | .[0:200])
          elif .type == "tool_result" and ((.is_error // false) == true) then
            "[tool_error] " + ((.content // "") | tostring | .[0:400])
          else empty
          end
      end
    )
  | select(length > 0)
'
