#!/usr/bin/env python3
"""Claude Code PreToolUse guard: load the skill a tool call needs before making it.

- Write/Edit of Markdown in a git work tree, of HTML outside one, or of a
  visualize / review-map / design-doc page needs technical-writing.
- Write/Edit of an agent's instructions (AGENTS.md, CLAUDE.md, a SKILL.md, or
  any .md under a skills directory) needs instruction-writing.
- Posting prose through a connector (a page, message, comment or note) needs
  technical-writing. A short text, such as a one-line reply, passes.
- Invoking the code-review skill needs review-fix-loop, which says how to name
  the target: the review forks in the directory the session started in, so a PR
  number or a range ending in HEAD can review other code than the agent's worktree.

A Bash command writes a Markdown file when it redirects to it, tees to it or
edits it in place with sed/perl. A command that runs a script writing files
counts as writing every Markdown path it names.

A subagent has to load the skill itself: the parent's context is not its own.
When the transcript cannot be read, the call passes.
"""

import json
from pathlib import Path
import re
import subprocess
import sys


WRITING_MESSAGE = (
    "人に読まれる文章（Markdown・図解・コネクタで投稿する文章）を書く前に technical-writing skill を読む。"
    "この会話ではまだ読んでいない。読んだら同じ操作をやり直す。"
)
INSTRUCTION_MESSAGE = (
    "エージェントへの指示（AGENTS.md・CLAUDE.md・SKILL.md・skills ディレクトリの .md）を書く前に"
    " instruction-writing skill を読む。"
    "この会話ではまだ読んでいない。読んだら同じ編集をやり直す。"
)
REVIEW_MESSAGE = (
    "code-review に渡す対象の書き方は review-fix-loop skill にある。"
    "この会話ではまだ読んでいない。読んだら同じ呼び出しをやり直す。"
)
VIEWS = {"visualize", "review-map", "design-doc"}  # HTML pages agents write under these directories
INSTRUCTION_FILES = {"AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", "SKILL.md"}
# Connector tools (mcp__<server>__<tool>) that post text for people: pages, messages, comments, notes.
POSTS = re.compile(
    r"mcp__.+__(?:notion-create-pages|notion-update-page|notion-create-comment"
    r"|slack_send_message(?:_draft)?|slack_schedule_message|slack_(?:create|update)_canvas"
    r"|save_(?:issue|comment|document|project|status_update)|update_doc|add_issue_note|create_draft)"
)
PROSE_LENGTH = 200  # characters; a status change or a one-line reply is shorter
MD_PATH = r"""[^\s'"`|;&<>()]+\.md\b"""
SHELL_WRITES = re.compile(
    rf"""(?:>>?|\btee(?:\s+-a)?)\s*['"]?({MD_PATH})"""
    rf"""|\b(?:sed|perl)\s+(?:[^|;&\n]*?\s)?-\w*i\b[^|;&\n]*?\s['"]?({MD_PATH})"""
)
SCRIPT_WRITES = re.compile(r"""write_text\(|\.write\(|open\([^)]*['"][wa]\+?['"]""")


def loaded(skill):
    """A loaded skill starts a text block with its base directory (after compaction, the
    content of an invoked_skills attachment); a Read of the file names it in the tool input.
    Anchored so that grep output quoting them does not count."""
    return re.compile(
        rf'"(?:text|content)": ?"Base directory for this skill: [^"]*/{skill}\\n'
        rf'|"name": ?"Read", ?"input": ?\{{"(?:file_path|path)": ?"[^"]*/{skill}/SKILL\.md"'.encode()
    )


def in_work_tree(path):
    folder = next((p for p in path.parents if p.is_dir()), None)
    return folder is not None and subprocess.run(
        ["git", "-C", str(folder), "rev-parse", "--is-inside-work-tree"],
        capture_output=True, text=True, timeout=3,
    ).stdout.strip() == "true"


def is_prose(path):
    """HTML in a repo is usually app source; outside one it is a page written for a person."""
    suffix = path.suffix.lower()
    if suffix == ".html":
        return path.parent.name in VIEWS or not in_work_tree(path)
    return suffix == ".md" and in_work_tree(path)


def is_instruction(given, path):
    """An agent's instructions: a file a harness loads by name, or a .md under a skills directory
    (~/.claude/skills, .agents/skills, ...). Installed skills are often symlinks, so both spellings count."""
    in_skills = "skills" in given.parent.parts + path.parent.parts
    return path.name in INSTRUCTION_FILES or (path.suffix.lower() == ".md" and in_skills)


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def script_paths(command):
    """Markdown paths a script may write: a string literal that is the whole path, or a word of the
    shell line that starts it (`python3 - a.md <<EOF`, `B=a.md`). A path mentioned in prose the
    script writes (\"AGENTS.md と照合した\") is neither."""
    heredoc = command.find("<<")
    body = command.find("\n", heredoc) if heredoc >= 0 else -1
    shell = command[:body] if body >= 0 else command
    words = re.findall(r"""(?:^|[\s=])([^\s'"`|;&<>()=]+\.md)(?=[\s;|&)]|$)""", shell, re.M)
    literals = [m.group(2) for m in re.finditer(rf"""(['"])({MD_PATH})\1""", command)]
    return words + literals


def bash_writes(command, cwd):
    """The Markdown files a Bash command writes."""
    paths = [m.group(1) or m.group(2) for m in SHELL_WRITES.finditer(command)]
    if SCRIPT_WRITES.search(command):
        paths += script_paths(command)
    return [Path(cwd) / Path(p).expanduser() for p in dict.fromkeys(paths)]


def requirements(payload):
    """[(skill, message)] the call needs."""
    tool = payload.get("tool_name") or ""
    tool_input = payload.get("tool_input") or {}
    if POSTS.fullmatch(tool):
        posts_prose = any(len(text) >= PROSE_LENGTH for text in strings(tool_input))
        return [("technical-writing", WRITING_MESSAGE)] if posts_prose else []
    if tool == "Skill":
        return [("review-fix-loop", REVIEW_MESSAGE)] if tool_input.get("skill") == "code-review" else []
    if tool == "Bash":
        targets = bash_writes(tool_input.get("command") or "", payload.get("cwd") or ".")
    elif tool in {"Write", "Edit", "MultiEdit"} and tool_input.get("file_path"):
        targets = [Path(tool_input["file_path"]).expanduser()]
    else:
        return []
    needed = {}
    for target in targets:
        given = target.absolute()
        path = given.resolve()
        if is_prose(path):
            needed.setdefault("technical-writing", WRITING_MESSAGE)
        if is_instruction(given, path):
            needed.setdefault("instruction-writing", INSTRUCTION_MESSAGE)
    return list(needed.items())


def transcript(payload):
    """The transcript of the conversation making the call."""
    path = Path(payload.get("transcript_path") or "")
    agent = payload.get("agent_id")
    # Hooks get the main transcript; a subagent's sits beside it.
    return path.with_suffix("") / "subagents" / f"agent-{agent}.jsonl" if agent else path


def violation(payload):
    needed = requirements(payload)
    log = transcript(payload)
    if not needed or not log.is_file():
        return None
    text = log.read_bytes()
    return next((message for skill, message in needed if not loaded(skill).search(text)), None)


def main():
    try:
        reason = violation(json.load(sys.stdin))
    except Exception:  # a broken guard must not stop work
        return 0
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
