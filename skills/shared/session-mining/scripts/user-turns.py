#!/usr/bin/env python3
"""人間が打った発言だけを、transcript へのポインタ付きで一覧にする（Claude Code / Codex 両対応）。

Usage: user-turns.py [--since <file>] [<jsonl-path>...]
  jsonl を省略すると ~/.claude/projects と ~/.codex/sessions の全件（subagents/ を除く）。
  --since: そのファイルの mtime より古いセッション・発言を除く。
出力:
  ## <harness> · <repo> · <session-id>  <path>
  :<line>  <MM-DD HH:MM>  <発言（空白を潰して 400 字まで）>
  <line> は jsonl の行番号。前後関係は extract-dialogue.py --around <line> で読む。
除くもの: エージェントや scheduled task が投げたプロンプト、compaction サマリ、task-notification、
  skill 本文の注入、Codex の exec / subagent セッション。
"""
import datetime
import glob
import json
import os
import re
import signal
import sys

from session_parser import parse_session

signal.signal(signal.SIGPIPE, signal.SIG_DFL)
CLAUDE_DIR = os.path.expanduser("~/.claude/projects")
CODEX_DIR = os.path.expanduser("~/.codex/sessions")
MAXLEN = 400


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def claude_turns(path):
    """(session_id, repo, [(line, ts, text)])"""
    return turns_for_session(parse_session(path))


def turns_for_session(session):
    if session["harness"] == "codex" and session.get("source") != "human":
        return None, None, []
    turns = []
    for event in session["events"]:
        if event["kind"] != "user" or not event.get("human"):
            continue
        txt = event.get("text", "").strip()
        m = re.search(r"<command-name>(/?[\w:-]+)</command-name>", txt)
        if m:
            args = re.search(r"<command-args>(.*?)</command-args>", txt, re.S)
            txt = m.group(1) + (" " + args.group(1).strip() if args and args.group(1).strip() else "")
        turns.append((event["line"], event["timestamp"], squash(txt)))
    return session["session_id"], session.get("repo"), turns


def codex_turns(path):
    session = parse_session(path)
    if session["harness"] != "codex":
        return None, None, []
    return turns_for_session(session)


def default_files():
    claude_dir = os.path.expanduser(os.environ.get("CLAUDE_PROJECTS_DIR", CLAUDE_DIR))
    codex_dir = os.path.expanduser(os.environ.get("CODEX_SESSIONS_DIR", CODEX_DIR))
    files = [p for p in glob.glob(f"{claude_dir}/*/*.jsonl") if "/subagents/" not in p]
    files += glob.glob(f"{codex_dir}/**/rollout-*.jsonl", recursive=True)
    return sorted(files, key=os.path.getmtime)


def main():
    args = sys.argv[1:]
    since = None
    if "--since" in args:
        i = args.index("--since")
        since = os.path.getmtime(args[i + 1])
        del args[i:i + 2]
    files = args or default_files()
    since_iso = datetime.datetime.fromtimestamp(since, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M") if since else ""
    # 同文の重複を落とす。セッション内はモデル切替・API エラー後の再送、セッション間は resume による複製（同時刻）
    seen = set()
    for path in files:
        if since and os.path.getmtime(path) < since:
            continue
        session = parse_session(path)
        harness = session["harness"]
        sid, repo, turns = turns_for_session(session)
        local = set()
        turns = [t for t in turns if t[1] >= since_iso
                 and not ((t[1], t[2]) in local or (t[1], t[2]) in seen
                          or local.add((t[1], t[2])) or seen.add((t[1], t[2])))]
        if not turns:
            continue
        print(f"\n## {harness} · {repo or '?'} · {sid}  {path}")
        for n, ts, txt in turns:
            print(f":{n}  {ts[5:16].replace('T', ' ')}  {txt[:MAXLEN]}")


if __name__ == "__main__":
    main()
