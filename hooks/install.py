#!/usr/bin/env python3
"""Prepare the hooks' Python and register the hooks in Claude Code, Codex and Grok,
leaving the hooks other tools registered where they are.

usage: install.py [--python-only | --hooks-only] [--without <hook>]..."""

import argparse
import json
import os
import re
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

# (event, matcher, hook) per harness. A matcher of None matches every tool.
HOOKS = {
    "claude": [
        ("PreToolUse", "Bash", "bash-guard"),
        ("PreToolUse", "Bash|Write|Edit|MultiEdit|Skill|mcp__.*", "skill-guard"),
        ("PreToolUse", "AskUserQuestion", "language-guard"),
        ("Stop", None, "language-guard"),
        ("PostToolUse", "Write|Edit|MultiEdit", "writing-lint"),
    ],
    "codex": [
        ("PreToolUse", "Bash", "bash-guard"),
        ("PostToolUse", "apply_patch", "writing-lint"),  # Codex reports every file edit as apply_patch.
    ],
    "grok": [
        ("PostToolUse", "Write", "writing-lint"),
    ],
}
STATUS = {"bash-guard": "agentfiles: Bash workflow guard", "writing-lint": "agentfiles: writing lint"}  # Codex only

HOOKS_DIR = Path(__file__).resolve().parent
RUN = HOOKS_DIR / "run"
OURS = re.compile(r"/hooks/run'?\s+([\w-]+)")


def settings_path(harness):
    return {
        "claude": Path.home() / ".claude/settings.json",
        "codex": Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")) / "hooks.json",
        "grok": Path.home() / ".grok/hooks/agentfiles.json",
    }[harness]


def command(harness, name):
    run = shlex.quote(str(RUN))
    # Claude Code's settings.json is often shared across machines (e.g. in dotfiles), so write a path from ~.
    if harness == "claude" and RUN.is_relative_to(Path.home()):
        run = "~/" + shlex.quote(str(RUN.relative_to(Path.home())))
    return f"bash {run} {name}"


def handler(harness, matcher, name):
    h = {"type": "command", "command": command(harness, name), "timeout": 10}
    return {**h, "statusMessage": STATUS[name]} if harness == "codex" else h


def register(config, harness, without=()):
    """Make our handlers in `config` exactly those HOOKS lists. Ones already registered keep their place,
    so the file doesn't change and Codex keeps trusting them."""
    hooks = config.setdefault("hooks", {})
    wanted = [entry for entry in HOOKS[harness] if entry[2] not in without]
    found = set()

    def keep(event, matcher, h):
        m = OURS.search(h.get("command", ""))
        if not m:
            return True
        key = (event, matcher, m.group(1))
        if key in wanted and key not in found and h == handler(harness, matcher, key[2]):
            found.add(key)
            return True
        return False

    for event, entries in hooks.items():
        for group in entries:
            group["hooks"] = [h for h in group.get("hooks", []) if keep(event, group.get("matcher"), h)]
        entries[:] = [g for g in entries if g["hooks"]]
    for event, matcher, name in wanted:
        if (event, matcher, name) in found:
            continue
        h = {**({"matcher": matcher} if matcher else {}), "hooks": [handler(harness, matcher, name)]}
        hooks.setdefault(event, []).append(h)
    return config


def strip_ours(config):
    """Drop handlers this repo registered, in either the grouped or the flat Cursor shape."""
    hooks = config.get("hooks")
    if not isinstance(hooks, dict):
        return config
    for event, entries in list(hooks.items()):
        if not isinstance(entries, list):
            continue
        grouped = bool(entries) and isinstance(entries[0], dict) and "hooks" in entries[0]
        if grouped:
            for group in entries:
                if isinstance(group, dict):
                    group["hooks"] = [h for h in group.get("hooks", []) if not OURS.search(h.get("command", ""))]
            entries[:] = [g for g in entries if isinstance(g, dict) and g.get("hooks")]
        else:
            entries[:] = [
                h for h in entries if not (isinstance(h, dict) and OURS.search(h.get("command", "")))
            ]
        if not entries:
            del hooks[event]
    return config


def retire_cursor_hooks():
    path = Path.home() / ".cursor/hooks.json"
    if path.exists():
        update(path, strip_ours)


def update(path, change):
    config = json.loads(path.read_text()) if path.exists() else {}
    content = json.dumps(change(config), indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text() == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def prepare_python():
    data_home = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    venv = data_home / "agentfiles/hooks-venv"
    python = venv / "bin/python"
    requirements = str(HOOKS_DIR / "requirements.txt")
    # Hooks execute this interpreter directly, without cache writes or resolution.
    if shutil.which("uv"):
        if not python.exists():
            subprocess.run(["uv", "venv", str(venv)], check=True)
        subprocess.run(["uv", "pip", "sync", "--python", str(python), requirements], check=True)
    else:
        if not python.exists():
            subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        subprocess.run([str(python), "-m", "pip", "install", "-q", "-r", requirements], check=True)
    subprocess.run([str(python), str(HOOKS_DIR / "bash-guard.py"), "--check-install"], check=True)


def main():
    parser = argparse.ArgumentParser()
    steps = parser.add_mutually_exclusive_group()
    steps.add_argument("--python-only", action="store_true")
    steps.add_argument("--hooks-only", action="store_true")
    parser.add_argument("--without", action="append", default=[], metavar="HOOK")
    args = parser.parse_args()
    if not args.hooks_only:
        prepare_python()
    if args.python_only:
        return
    for harness in HOOKS:
        update(settings_path(harness), lambda config: register(config, harness, args.without))
    retire_cursor_hooks()
    print("Hooks registered. Codex runs new or changed hooks only after you trust them with /hooks.")


if __name__ == "__main__":
    main()
