#!/usr/bin/env python3
"""1 セッションの対話を圧縮して読む（Claude Code / Codex 両対応）。

Usage: extract-dialogue.py <jsonl-path> [--around <line> [--before N] [--after N]]
  既定: セッション全体。USER / AI テキストと Skill・Agent・AskUserQuestion の呼び出し、エラーだけ
  --around: jsonl の <line> 行を中心に前 N 行（既定 80）・後 N 行（既定 20）。この範囲では全ツール呼び出しも出す
  出力行: :<line> [MM-DDTHH:MM USER|AI|tool:<name>|ERR] ...
  AI テキストは 1500 字、ツール入力は 300 字、エラーは 200 字で切る。
"""
import json
import re
import signal
import sys

from session_parser import parse_session

signal.signal(signal.SIGPIPE, signal.SIG_DFL)
KEEP_TOOLS = ("Skill", "Agent", "AskUserQuestion", "SubAgentActivity", "CollabAgentToolCall")


def arg(name, default):
    if name in sys.argv:
        return int(sys.argv[sys.argv.index(name) + 1])
    return default


def normalized_lines(session, all_tools):
    for event in session["events"]:
        kind = event["kind"]
        if kind == "user" and event.get("human"):
            text = event.get("text", "")
            match = re.search(r"<command-name>(\S+)</command-name>", text)
            yield event["line"], event["timestamp"], "USER", match.group(1) if match else text
        elif kind == "assistant":
            yield event["line"], event["timestamp"], "AI", event.get("text", "")[:1500]
        elif kind == "tool_use" and (all_tools or event.get("tool_name") in KEEP_TOOLS):
            yield event["line"], event["timestamp"], f"tool:{event.get('tool_name', '?')}", json.dumps(
                event.get("input"), ensure_ascii=False
            )[:300]
        elif kind == "tool_result" and event.get("error"):
            yield event["line"], event["timestamp"], "ERR", (event.get("text") or "")[:200]


def main():
    if len(sys.argv) < 2 or sys.argv[1] in {"-h", "--help"}:
        print(__doc__.strip())
        return
    path = sys.argv[1]
    around = arg("--around", 0)
    lo = around - arg("--before", 80) if around else 0
    hi = around + arg("--after", 20) if around else float("inf")
    session = parse_session(path)
    for n, timestamp, kind, text in normalized_lines(session, bool(around)):
        if n < lo or n > hi:
            continue
        ts = (timestamp or "")[5:16]
        print(f":{n} [{ts} {kind}] {text}")


if __name__ == "__main__":
    main()
