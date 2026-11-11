#!/usr/bin/env python3
"""Check agent-written Markdown / HTML for expressions technical-writing forbids.

Only rules with few false positives: NG expressions from the checklist, and a
full stop in a heading or title. Code and text quoted in 「」 are skipped, since
quoting an expression mentions it rather than uses it.

With file arguments, prints issues and exits 1. Without, runs as a PostToolUse
hook of Claude Code, Codex or Cursor and hands the issues back to the agent.
"""

from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys


REWRITE = "単語だけを差し替えず、その文を丸ごと書き直す。"
NG = [
    (re.compile(r"の第一歩|の要(?=[。、」）)]|$|と(?:なる|なって|して)|に(?:なる|なって)|で(?:ある|あり|す)|だ)"),
     "「〜の第一歩」「〜の要」のような位置づけの言葉は使わず、平易に書く"),
    (re.compile(r"着弾|平らに|無言で|被害窓|静かに"),
     "英語を直訳した語彙・比喩を使わない。日本の開発者が普段使う表現にする"),
]
HEADING_STOP = "見出し・タイトルに句点を入れない。2 文になるなら 1 つの句にまとめ、説明は本文に回す"
QUOTED = re.compile(r"「[^「」\n]*」|`[^`\n]*`")


def mask(text):
    """Blank out quoted spans, keeping offsets and line breaks."""
    return QUOTED.sub(lambda m: " " * len(m.group()), text)


def scan(text, first_line=1):
    """[(line, message)] for NG expressions in prose."""
    masked = mask(text)
    issues = []
    for pattern, message in NG:
        for m in pattern.finditer(masked):
            issues.append((first_line + masked.count("\n", 0, m.start()), f"「{m.group()}」: {message}"))
    return issues


def lint_markdown(text):
    issues = []
    fence = None
    for number, line in enumerate(text.splitlines(), 1):
        opener = re.match(r"\s*(`{3,}|~{3,})", line)
        if fence:
            if opener and opener.group(1)[0] == fence[0] and len(opener.group(1)) >= len(fence):
                fence = None
            continue
        if opener:
            fence = opener.group(1)
            continue
        if re.match(r"#{1,6}\s", line) and "。" in mask(line):
            issues.append((number, HEADING_STOP))
        issues += scan(line, number)
    return sorted(issues)


class _HtmlLinter(HTMLParser):
    SKIP = {"script", "style", "pre", "code", "svg"}
    HEADINGS = {"title", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.issues = []
        self.skipping = []
        self.heading = None  # [tag, first line, text]

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping.append(tag)
        elif tag in self.HEADINGS and not self.skipping:
            self.heading = [tag, self.getpos()[0], ""]

    def handle_endtag(self, tag):
        if self.skipping and self.skipping[-1] == tag:
            self.skipping.pop()
        elif self.heading and self.heading[0] == tag:
            if "。" in mask(self.heading[2]):
                self.issues.append((self.heading[1], HEADING_STOP))
            self.heading = None

    def handle_data(self, data):
        if self.skipping:
            return
        if self.heading:
            self.heading[2] += data
        self.issues += scan(data, self.getpos()[0])


def lint_html(text):
    linter = _HtmlLinter()
    linter.feed(text)
    linter.close()
    return sorted(linter.issues)


LINTERS = {".md": lint_markdown, ".html": lint_html}


def lint_file(path, written=None):
    """Issues in path; with written, only on the lines holding one of those strings."""
    lint = LINTERS.get(path.suffix.lower())
    if not lint or not path.is_file():
        return []
    text = path.read_text(errors="replace")
    issues = sorted(set(lint(text)))
    if written is None:
        return issues
    lines = set()
    for fragment in filter(str.strip, written):
        start = text.find(fragment)
        while start >= 0:
            first = text.count("\n", 0, start) + 1
            lines.update(range(first, first + fragment.count("\n") + 1))
            start = text.find(fragment, start + 1)
    return [issue for issue in issues if issue[0] in lines]


def report(path, issues):
    return "\n".join(f"{path}:{line}: {message}" for line, message in issues)


def parse_patch(patch, cwd):
    """[(path, added lines or None for a new file)] from a Codex apply_patch."""
    files = []
    for line in patch.splitlines():
        header = re.match(r"\*\*\* (Add File|Update File|Move to|Delete File): (.+)", line)
        if header:
            kind, name = header.groups()
            if kind == "Move to":
                files[-1] = (cwd / name.strip(), files[-1][1])
            elif kind != "Delete File":
                files.append((cwd / name.strip(), None if kind == "Add File" else []))
        elif line.startswith("+") and files and files[-1][1] is not None:
            files[-1][1].append(line[1:])
    return files


def written_files(payload):
    """[(path, written strings or None for the whole file)] of the tool call."""
    tool_input = payload.get("tool_input") or {}
    tool = payload.get("tool_name")
    if tool == "apply_patch":
        return parse_patch(tool_input.get("command") or "", Path(payload.get("cwd") or "."))
    file_path = tool_input.get("file_path")
    if not file_path:
        return []
    if tool == "Edit":
        return [(Path(file_path), [tool_input.get("new_string") or ""])]
    if tool == "MultiEdit":
        return [(Path(file_path), [e.get("new_string") or "" for e in tool_input.get("edits") or []])]
    return [(Path(file_path), None)]  # Write, from Claude Code or Cursor


def hook(payload):
    results = [(path, lint_file(path, written)) for path, written in written_files(payload)]
    found = "\n".join(report(path, issues) for path, issues in results if issues)
    if not found:
        return 0
    message = f"technical-writing の規則に反する箇所がある。{REWRITE}\n{found}"
    if payload.get("cursor_version"):
        # Cursor feeds back only JSON additional_context; exit 2 would mean deny.
        print(json.dumps({"additional_context": message}, ensure_ascii=False))
        return 0
    print(message, file=sys.stderr)
    return 2


def main(argv):
    if argv:
        found = [report(Path(arg), issues) for arg in argv if (issues := lint_file(Path(arg)))]
        if found:
            print("\n".join(found))
        return 1 if found else 0
    try:
        return hook(json.load(sys.stdin))
    except Exception:  # a broken check must not stop work
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
