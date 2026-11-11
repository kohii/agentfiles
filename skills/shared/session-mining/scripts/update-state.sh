#!/bin/bash

set -euo pipefail

STATE_FILE="${1:?state file path required}"
mkdir -p "$(dirname "$STATE_FILE")"
touch "$STATE_FILE"
