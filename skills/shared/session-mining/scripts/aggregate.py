#!/usr/bin/env python3
"""セッション jsonl 群を横断集計し、読むべきセッションと反復エラーを一覧にする。

jsonl を省略すると ~/.claude/projects と ~/.codex/sessions の全件（subagents/ を除く）。
出力:
  <out-dir>/sessions.json   セッションごとの指標（user_turns, corrections, tool_errors, ...）
  <out-dir>/summary.txt     ツール別エラー上位・Sandbox 無効化率・skill / slash 使用数・深掘り候補
"""
import argparse
import collections
import glob
import json
import os
import re

from session_parser import parse_session

CORR = re.compile(
    r"(違う|そうじゃない|やめて|戻して|しないで|間違|ではなく|じゃなく|やり直|もう一度|何回|毎回|"
    r"また同じ|さっき言った|前も話した|勝手に|聞いてない|頼んでない|余計|不要|ちゃんと|忘れ|無視)"
)


def default_files():
    claude_dir = os.path.expanduser(os.environ.get("CLAUDE_PROJECTS_DIR", "~/.claude/projects"))
    codex_dir = os.path.expanduser(os.environ.get("CODEX_SESSIONS_DIR", "~/.codex/sessions"))
    files = glob.glob(f"{claude_dir}/*/*.jsonl")
    files += glob.glob(f"{codex_dir}/**/rollout-*.jsonl", recursive=True)
    return sorted(path for path in files if "/subagents/" not in path)
def scan(path):
    session = parse_session(path)
    s = dict(file=path, harness=session["harness"], source=session.get("source"),
             parse_status=session["parse_status"], project=os.path.basename(os.path.dirname(path)),
             repo=session.get("repo"), title=session.get("title"), first=None,
             user_turns=0, corrections=[], tool_uses=0, tool_errors=collections.Counter(),
             error_msgs=collections.Counter(), skills=collections.Counter(), slash=collections.Counter(),
             sandbox_off=0, interrupts=0, rejects=0, api_errors=0, start=None, end=None)
    for event in session["events"]:
        ts = event.get("timestamp")
        if ts:
            s["start"] = s["start"] or ts
            s["end"] = ts
        kind = event["kind"]
        if kind == "api_error":
            s["api_errors"] += 1
            continue
        if kind == "interrupt":
            s["interrupts"] += 1
            continue
        if kind == "tool_use":
            name = event.get("tool_name") or "?"
            inp = event.get("input") or {}
            s["tool_uses"] += 1
            if name == "Skill" and isinstance(inp, dict) and inp.get("skill"):
                s["skills"][inp["skill"]] += 1
            if name == "Bash" and isinstance(inp, dict) and inp.get("dangerouslyDisableSandbox"):
                s["sandbox_off"] += 1
            continue
        if kind == "tool_result":
            body = event.get("text") or ""
            if event.get("error"):
                name = event.get("tool_name") or "?"
                s["tool_errors"][name] += 1
                s["error_msgs"][f"{name}: {body[:110]}"] += 1
                if "doesn't want to proceed" in body:
                    s["rejects"] += 1
            if "Request interrupted by user" in body:
                s["interrupts"] += 1
            continue
        if kind != "user" or not event.get("human"):
            continue
        txt = event.get("text", "").strip()
        if not txt:
            continue
        m = re.search(r"<command-name>(/?[\w:-]+)</command-name>", txt)
        if m:
            s["slash"][m.group(1)] += 1
            continue
        s["user_turns"] += 1
        s["first"] = s["first"] or re.sub(r"\s+", " ", txt)[:200]
        if len(txt) < 600 and CORR.search(txt):
            s["corrections"].append(f"[{(ts or '')[:16]}] " + re.sub(r"\s+", " ", txt)[:300])
    return s


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out_dir")
    parser.add_argument("jsonl", nargs="*")
    args = parser.parse_args()
    out = args.out_dir
    files = args.jsonl or default_files()
    files = list(dict.fromkeys(files))
    os.makedirs(out, exist_ok=True)
    sessions = [scan(f) for f in files]
    tool_err, msgs, skills, slash = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    bash_total = sandbox_off = 0
    statuses = collections.Counter()
    for s in sessions:
        statuses[s["parse_status"]] += 1
        tool_err.update(s["tool_errors"])
        msgs.update(s["error_msgs"])
        skills.update(s["skills"])
        slash.update(s["slash"])
        sandbox_off += s["sandbox_off"]
        bash_total += s["tool_uses"]
    lines = [f"sessions: {len(sessions)}  tool_uses: {bash_total}  Bash sandbox off: {sandbox_off}",
             f"parse_status: ok={statuses['ok']} empty={statuses['empty']} unavailable={statuses['unavailable']}",
             "", "## tool errors by tool"]
    lines += [f"{n:5d} {k}" for k, n in tool_err.most_common(15)]
    lines += ["", "## repeated error messages (>=3)"]
    lines += [f"{n:5d} {k}" for k, n in msgs.most_common(60) if n >= 3]
    lines += ["", "## skills"] + [f"{n:5d} {k}" for k, n in skills.most_common(30)]
    lines += ["", "## slash"] + [f"{n:5d} {k}" for k, n in slash.most_common(20)]
    lines += ["", "## deep-dive candidates (score = corrections*3 + interrupts*2 + rejects*2 + user_turns*0.3)"]
    ranked = sorted(sessions, key=lambda s: -(len(s["corrections"]) * 3 + s["interrupts"] * 2 + s["rejects"] * 2 + s["user_turns"] * 0.3))
    for s in ranked[:25]:
        lines.append(f"{os.path.basename(s['file'])[:8]} {s['project'][-30:]:30s} ut={s['user_turns']:3d} "
                     f"corr={len(s['corrections']):2d} int={s['interrupts']:2d} rej={s['rejects']:2d} "
                     f"terr={sum(s['tool_errors'].values()):3d} | {(s['title'] or s['first'] or '')[:60]}")
    with open(os.path.join(out, "summary.txt"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    for s in sessions:
        for k in ("tool_errors", "error_msgs", "skills", "slash"):
            s[k] = dict(s[k])
    with open(os.path.join(out, "sessions.json"), "w") as fh:
        json.dump(sessions, fh, ensure_ascii=False, indent=0)
    print("\n".join(lines[:3]))
    print(f"wrote {out}/summary.txt, {out}/sessions.json")


if __name__ == "__main__":
    main()
