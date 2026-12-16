#!/usr/bin/env python3
"""リポジトリでのエージェント開発の指標を期間で集計し、履歴に残して推移を見る。

Usage:
  metrics.py [--days N] [--record] [<repo>]   集計して表示する。--record で履歴に追記する
  metrics.py --history [<repo>]               履歴の推移を表で出す
  metrics.py --diff [<repo>]                  前回 skill を実行したときの記録と最新の記録で、主な指標を比べる
  metrics.py --sessions [--days N] [<repo>]   この repo（linked worktree を含む）のセッションのパスを出す
履歴: $(agent-workdir factory)/metrics.jsonl（対象 repo で実行した agent-workdir の置き場）
  記録した repo のパスを同じ置き場の root に書く。定点観測はこれを巡回する。
  前回 skill を実行した時刻は同じ置き場の last-run の mtime。

指標の定義と集計の範囲は ../metrics.md。取得できなかったものは値を null にし、理由を errors に入れる。
"""
import datetime
import glob
import json
import os
import re
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "session-mining", "scripts"))
sys.path.insert(0, HERE)

from aggregate import scan as scan_session  # noqa: E402
from scan import scan as scan_repo  # noqa: E402

CLAUDE_DIR = os.path.expanduser(os.environ.get("CLAUDE_PROJECTS_DIR", "~/.claude/projects"))
CODEX_DIR = os.path.expanduser(os.environ.get("CODEX_SESSIONS_DIR", "~/.codex/sessions"))

# --diff と定点観測の通知に出す指標。checklist.md が判断に使うものに絞る
KEY_METRICS = (
    "github.human_turns_per_pr",
    "sessions.correction_rate",
    "sessions.interrupts_per_session",
    "sessions.tool_error_rate",
    "github.stale_open_prs",
    "github.lead_time_h_median",
    "github.main_ci_failure_rate",
    "github.escape_rate",
    "git.fix_ratio",
    "feedback.open",
)
CI_NOT_FAILED = {"success", "skipped", "cancelled", "neutral", ""}
FIX_TYPES = {"fix", "hotfix", "bugfix"}
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# GitHub の検索は 1 回に 1000 件までしか返さない。期間を区切って取り、1 区間がこれに達したら欠けを疑う
SEARCH_CAP = 1000


def run(args, cwd):
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def main_worktree(root):
    # git-wt-path と同じ求め方。bare の repo（<name>.git）では .git を外した名前になる
    common = (run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], root) or "").strip().rstrip("/")
    if common.endswith("/.git"):
        return os.path.dirname(common)
    if common.endswith(".git"):
        return common[:-4]
    return common or root


def session_cwd(path):
    try:
        with open(path, errors="replace") as fh:
            for _, raw in zip(range(200), fh):
                try:
                    record = json.loads(raw)
                except ValueError:
                    continue
                cwd = record.get("cwd") or (record.get("payload") or {}).get("cwd")
                if cwd:
                    return cwd
    except OSError:
        pass
    return None


def repo_roots(main):
    """この repo のセッションが起動しうるディレクトリ。

    linked worktree は <main>-worktree/<branch>（git wt-add）か <main>/.claude/worktrees/ に置かれるほか、
    他のツールが任意の場所に作る。それらは git worktree list で拾う（消えた worktree は拾えない）。
    """
    listed = run(["git", "worktree", "list", "--porcelain"], main) or ""
    paths = [line[len("worktree "):] for line in listed.splitlines() if line.startswith("worktree ")]
    return [main, main + "-worktree", *paths]


def in_repo(cwd, roots):
    return bool(cwd) and any(cwd == root or cwd.startswith(root + "/") for root in roots)


def session_files(main, cutoff):
    roots = repo_roots(main)
    files = glob.glob(f"{CLAUDE_DIR}/*/*.jsonl") + glob.glob(f"{CODEX_DIR}/**/rollout-*.jsonl", recursive=True)
    for path in sorted(files):
        if "/subagents/" in path or os.path.getmtime(path) < cutoff:
            continue
        if in_repo(session_cwd(path), roots):
            yield path


def ratio(numerator, denominator):
    return round(numerator / denominator, 3) if numerator is not None and denominator else None


def session_metrics(main, cutoff, errors):
    sessions = [scan_session(path) for path in session_files(main, cutoff)]
    unreadable = sum(1 for s in sessions if s["parse_status"] == "unavailable")
    if unreadable:
        errors.append(f"sessions: {unreadable} 件のログを読めなかった")
    human = [s for s in sessions if s["parse_status"] == "ok" and s["user_turns"] > 0
             and (s["harness"] == "claude" or s["source"] == "human")]
    turns = sum(s["user_turns"] for s in human)
    tool_uses = sum(s["tool_uses"] for s in human)
    claude = [s for s in human if s["harness"] == "claude"]
    skill_uses = {}
    for s in claude:
        for name, count in list(s["skills"].items()) + [(k.lstrip("/"), v) for k, v in s["slash"].items()]:
            skill_uses[name] = skill_uses.get(name, 0) + count
    return human, {
        "sessions": len(human),
        "by_harness": {h: sum(1 for s in human if s["harness"] == h) for h in ("claude", "codex")},
        "user_turns": turns,
        "turns_per_session": statistics.median([s["user_turns"] for s in human]) if human else None,
        "correction_rate": ratio(sum(len(s["corrections"]) for s in human), turns),
        "interrupts_per_session": ratio(sum(s["interrupts"] for s in human), len(human)),
        "rejects_per_session": ratio(sum(s["rejects"] for s in human), len(human)),
        "tool_error_rate": ratio(sum(sum(s["tool_errors"].values()) for s in human), tool_uses),
        "sandbox_bypass_per_session": ratio(sum(s["sandbox_off"] for s in claude), len(claude)),
        "skill_uses": dict(sorted(skill_uses.items(), key=lambda item: -item[1])),
    }


def default_branch(root):
    # 作業中のブランチや pull していない main に左右されないよう、origin の既定のブランチを数える
    ref = (run(["git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD"], root) or "").strip()
    return (ref, ref.split("/", 1)[1]) if ref.startswith("origin/") else (None, None)


def git_metrics(root, days, ref, errors):
    if ref is None:
        errors.append("git: origin の既定のブランチが分からない（git remote set-head origin --auto）")
        return {"commits": None, "fix_ratio": None, "reverts": None}
    subjects = (run(["git", "log", ref, f"--since={days}.days", "--no-merges", "--format=%s"], root) or "").splitlines()
    fixes = sum(1 for s in subjects if re.match(r"(?i)^(fix|hotfix|bugfix)\b", s))
    return {
        "commits": len(subjects),
        "fix_ratio": ratio(fixes, len(subjects)),
        "reverts": sum(1 for s in subjects if s.startswith("Revert ")),
    }


def parse_time(value):
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def ci_wait_minutes(runs):
    """PR の commit ごとに、最初の CI run の開始から最後の run の終了までの分数の中央値。"""
    spans = {}
    for r in runs:
        start, end = parse_time(r["createdAt"]), parse_time(r["updatedAt"])
        first, last = spans.get(r["headSha"], (start, end))
        spans[r["headSha"]] = (min(first, start), max(last, end))
    minutes = [(end - start).total_seconds() / 60 for start, end in spans.values()]
    return round(statistics.median(minutes), 1) if minutes else None


def ci_failure_rate(conclusions):
    finished = [c for c in conclusions if c]
    return ratio(sum(1 for c in finished if c not in CI_NOT_FAILED), len(finished))


def pr_type(title):
    """PR タイトルの種類（`fix(scope): …` の fix）。この形でないタイトルは other。"""
    match = re.match(r"(\w+)(?:\([^)]*\))?!?:", title)
    return match.group(1).lower() if match else "other"


def regressed_by(body):
    """PR 本文の `Regressed-by: #12, #34` の行が名指しする PR 番号。"""
    lines = re.findall(r"(?im)^regressed-by:(.*)$", body or "")
    return [int(number) for line in lines for number in re.findall(r"#(\d+)", line)]


def escapes(merged):
    """merged の PR が Regressed-by で名指しした PR と、名指しした PR。名指しされた PR は merged の外でもよい。"""
    found = {}
    for pr in merged:
        for culprit in regressed_by(pr["body"]):
            if culprit != pr["number"]:
                found.setdefault(culprit, []).append(pr["number"])
    return found


def date_ranges(start, end, days=7):
    """start から end までの日付を、days 日ごとの (最初の日, 最後の日) に区切る。"""
    ranges = []
    while start <= end:
        last = min(start + datetime.timedelta(days=days - 1), end)
        ranges.append((start.isoformat(), last.isoformat()))
        start = last + datetime.timedelta(days=1)
    return ranges


def turns_by_pr(prs, sessions):
    """PR 本文（作業記録）に ID が書かれたセッションの発言数を、その PR に割り当てる。

    複数の PR に書かれたセッションの発言は等分する。手元にセッションが 1 つも無い PR は結果に入れない。
    """
    turns = {}
    for s in sessions:
        found = UUID.search(os.path.basename(s["file"]))
        if found:
            turns[found.group()] = turns.get(found.group(), 0) + s["user_turns"]
    named = {pr["number"]: set(UUID.findall(pr["body"] or "")) & turns.keys() for pr in prs}
    shared = {}
    for ids in named.values():
        for session in ids:
            shared[session] = shared.get(session, 0) + 1
    return {number: sum(turns[session] / shared[session] for session in ids) for number, ids in named.items() if ids}


def lead_hours(pr):
    return (parse_time(pr["mergedAt"]) - parse_time(pr["createdAt"])).total_seconds() / 3600


def pr_labels(pr):
    return [label["name"] for label in pr.get("labels") or []]


def grouped(merged, culprits, turns, keys):
    """keys(pr) が返すグループごとの、マージ数・マージまでの時間・名指しされた数・人の発言数。

    culprits は Regressed-by で名指しされた PR（merged の外のものを含む）。
    """
    groups, escaped = {}, {}
    for pr in merged:
        for key in keys(pr):
            groups.setdefault(key, []).append(pr)
    for pr in culprits:
        for key in keys(pr):
            escaped[key] = escaped.get(key, 0) + 1
    result = {}
    for key, prs in sorted(groups.items(), key=lambda item: -len(item[1])):
        counted = [turns[pr["number"]] for pr in prs if pr["number"] in turns]
        result[key] = {"merged": len(prs),
                       "lead_time_h_median": round(statistics.median(map(lead_hours, prs)), 1),
                       "escaped": escaped.get(key, 0),
                       "human_turns_per_pr": ratio(sum(counted), len(counted))}
    return result


def github_metrics(root, since, branch, sessions, errors):
    date = since.strftime("%Y-%m-%d")

    def gh(label, args):
        raw = run(["gh", *args], root)
        if raw is None:
            errors.append(f"github: {label} を取得できなかった（gh の認証・ネットワーク・Sandbox を確かめる）")
            return None
        return json.loads(raw)

    # 検索の日付は UTC。手元の日付とずれても漏れないよう、翌日まで取る
    until = datetime.datetime.now(datetime.timezone.utc).date() + datetime.timedelta(days=1)
    merged = {}
    for first, last in date_ranges(since.date(), until):
        found = gh("マージした PR", ["pr", "list", "--state", "merged", "--search", f"merged:{first}..{last}",
                                     "--limit", str(SEARCH_CAP),
                                     "--json", "number,title,body,createdAt,mergedAt,additions,deletions,author,labels"])
        if found is None:
            return None
        if len(found) >= SEARCH_CAP:
            errors.append(f"github: {first}..{last} にマージした PR が {SEARCH_CAP} 本以上あり、数え漏れがある")
        merged.update((pr["number"], pr) for pr in found)
    merged = list(merged.values())
    me = gh("自分のアカウント", ["api", "user"])
    mine = [pr for pr in merged if (pr.get("author") or {}).get("login") == me["login"]] if me else None
    pr_runs = gh("PR の CI", ["run", "list", "--event", "pull_request", "--created", f">={date}", "--limit", "1000",
                              "--json", "headSha,createdAt,updatedAt"])
    main_runs = gh("既定のブランチの CI", ["run", "list", "--branch", branch, "--event", "push", "--created", f">={date}",
                                         "--limit", "500", "--json", "conclusion"]) if branch else None
    stale_before = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=14)).strftime("%Y-%m-%d")
    stale = gh("放置された PR", ["pr", "list", "--state", "open", "--search", f"updated:<{stale_before}", "--limit", "500",
                                 "--json", "number"])
    escaped = escapes(merged)
    by_number = {pr["number"]: pr for pr in merged}
    outside = [gh(f"#{number}", ["pr", "view", str(number), "--json", "number,title,labels"])
               for number in escaped if number not in by_number]
    culprits = [by_number[number] for number in escaped if number in by_number] + [pr for pr in outside if pr]
    turns = turns_by_pr(mine or [], sessions)
    fixes = [pr for pr in merged if pr_type(pr["title"]) in FIX_TYPES]

    return {
        "merged_prs": len(merged),
        "my_merged_prs": len(mine) if mine is not None else None,
        "lead_time_h_median": round(statistics.median(map(lead_hours, merged)), 1) if merged else None,
        "pr_size_median": statistics.median(pr["additions"] + pr["deletions"] for pr in merged) if merged else None,
        "pr_ci_wait_min_median": ci_wait_minutes(pr_runs) if pr_runs else None,
        "main_ci_failure_rate": ci_failure_rate([r["conclusion"] for r in main_runs]) if main_runs else None,
        "stale_open_prs": len(stale) if stale is not None else None,
        "escaped_prs": len(escaped),
        "escape_rate": ratio(len(escaped), len(merged)),
        "regressed_by_coverage": ratio(sum(1 for pr in fixes if regressed_by(pr["body"])), len(fixes)),
        "prs_with_sessions": len(turns),
        "by_type": grouped(merged, culprits, turns, lambda pr: [pr_type(pr["title"])]),
        "by_label": grouped(merged, culprits, turns, pr_labels),
        "escapes": escaped,
    }


def assets(root):
    data = scan_repo(root)
    settings = data["agent_settings"]
    return {
        "instruction_lines": sum(f["lines"] for f in data["instructions"]["files"]),
        "rules": len(data["instructions"]["claude_rules"]),
        "skills": len(data["agent_assets"]["skills"]),
        "subagents": len(data["agent_assets"]["subagents"]),
        "agent_hooks": sum(len(s.get("hooks", [])) for s in settings.values() if isinstance(s, dict)),
        "workflows": len(data["ci"]),
        "test_files": data["test_files"],
        "stale_refs": len(data["stale_refs"]),
    }


def count_feedback(listing, repo):
    # agent-feedback ls の 1 行は「<id>  <date> <harness>/<model> · <repo>[ · <session>]」
    return sum(1 for line in listing.splitlines()
               if len(parts := line.split(" · ")) >= 2 and parts[1].strip() == repo)


def collect(root, days):
    now = datetime.datetime.now().astimezone()
    since = now - datetime.timedelta(days=days)
    main = main_worktree(root)
    repo = os.path.basename(main)
    errors = []
    ref, branch = default_branch(root)
    human, sessions = session_metrics(main, since.timestamp(), errors)
    github = github_metrics(root, since, branch, human, errors)
    if github is not None:
        # 自分のセッションの発言を自分の PR で割る。チームの PR で割ると、人が増えるほど自律して見える
        github["human_turns_per_pr"] = ratio(sessions["user_turns"], github["my_merged_prs"]) if sessions["sessions"] else None
    listing = run(["agent-feedback", "ls"], os.getcwd())
    if listing is None:
        errors.append("feedback: agent-feedback ls が失敗した")
    return {
        "at": now.isoformat(timespec="seconds"),
        "repo": repo,
        "head": (run(["git", "rev-parse", "--short", ref or "HEAD"], root) or "").strip(),
        "days": days,
        "sessions": sessions,
        "git": git_metrics(root, days, ref, errors),
        "github": github,
        "feedback": {"open": count_feedback(listing, repo) if listing is not None else None},
        "assets": assets(root),
        "errors": errors,
    }


def store(root):
    path = (run(["agent-workdir", "factory"], root) or "").strip()
    if not path:
        sys.exit("metrics.py: agent-workdir が見つからない")
    return path


def flatten(record):
    row = {}
    for group in ("sessions", "git", "github", "feedback", "assets"):
        for key, value in (record.get(group) or {}).items():
            if not isinstance(value, dict):
                row[f"{group}.{key}"] = value
    return row


def load_history(root):
    path = os.path.join(store(root), "metrics.jsonl")
    if not os.path.exists(path):
        sys.exit(f"metrics.py: 履歴が無い（{path}）。--record で記録する")
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def baseline_index(records, last_run):
    """前回 skill を実行したときの記録。skill は記録してから last-run を更新するので、last-run 以前で最新のもの。"""
    if last_run is not None:
        before = [i for i, r in enumerate(records) if parse_time(r["at"]).timestamp() <= last_run]
        if before:
            return before[-1]
    return max(len(records) - 2, 0)


def compare(baseline, latest):
    before, after = flatten(baseline), flatten(latest)
    lines = [f"{latest['repo']}（{baseline['at'][:10]} → {latest['at'][:10]}）"]
    # 取得できなかったことを「変化なし」に紛れさせない
    lines += [f"取得できなかった: {e}" for e in latest.get("errors", [])]
    changed = [f"{k}: {before.get(k)} → {after.get(k)}" for k in KEY_METRICS if before.get(k) != after.get(k)]
    lines += changed or ["主な指標に変化なし"]
    return lines


def diff(root):
    records = load_history(root)
    marker = os.path.join(store(root), "last-run")
    last_run = os.path.getmtime(marker) if os.path.exists(marker) else None
    base = baseline_index(records, last_run)
    if base == len(records) - 1:
        print(f"{records[-1]['repo']}: 前回 skill を実行してからの記録が無い")
        return
    print("\n".join(compare(records[base], records[-1])))
    if last_run is not None:
        days = (datetime.datetime.now().timestamp() - last_run) / 86400
        print(f"前回 skill を実行してから {days:.0f} 日")


def history(root):
    records = load_history(root)
    rows = [flatten(r) for r in records]
    keys = list(dict.fromkeys(k for row in rows for k in row))
    header = ["metric"] + [r["at"][:10] for r in records]
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for key in keys:
        print("| " + " | ".join([key] + ["" if row.get(key) is None else str(row[key]) for row in rows]) + " |")


def main():
    args = sys.argv[1:]
    days = 28
    if "--days" in args:
        i = args.index("--days")
        days = int(args[i + 1])
        del args[i:i + 2]
    flags = {a for a in args if a.startswith("--")}
    rest = [a for a in args if not a.startswith("--")]
    target = rest[0] if rest else os.getcwd()
    root = (run(["git", "rev-parse", "--show-toplevel"], target) or "").strip()
    if not root:
        sys.exit(f"metrics.py: {target} is not a git repository")
    if "--history" in flags:
        history(root)
        return
    if "--diff" in flags:
        diff(root)
        return
    if "--sessions" in flags:
        cutoff = (datetime.datetime.now() - datetime.timedelta(days=days)).timestamp()
        print("\n".join(session_files(main_worktree(root), cutoff)))
        return
    record = collect(root, days)
    print(json.dumps(record, ensure_ascii=False, indent=1))
    if "--record" in flags:
        directory = store(root)
        with open(os.path.join(directory, "metrics.jsonl"), "a") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        with open(os.path.join(directory, "root"), "w") as fh:
            fh.write(main_worktree(root) + "\n")
        print(f"recorded: {directory}/metrics.jsonl", file=sys.stderr)


if __name__ == "__main__":
    main()
