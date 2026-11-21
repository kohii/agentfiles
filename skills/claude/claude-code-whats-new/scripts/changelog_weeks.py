#!/usr/bin/env python3
"""Claude Code の changelog（標準入力の changelog.md）を ISO 週ごとに切り出す。

  ... | changelog_weeks.py                  終わった週の一覧（新しい順）
  ... | changelog_weeks.py 2026-w46 [...]   その週に出た版の本文（古い順）
  --fixes                                   バグ修正の節も出す（既定は件数だけ）
"""

import argparse
import datetime
import re
import sys
from dataclasses import dataclass

PAGE = "https://code.claude.com/docs/en/changelog"
VERSION = re.compile(r"\*\*(\d+\.\d+\.\d+)\*\*")
SECTION = re.compile(r"\*\*([^*]+)\*\*")
FIXES = re.compile(r"bug fix|^Fixed$")
WEEK = re.compile(r"(\d{4})-w(\d{2})")


@dataclass
class Release:
    version: str
    date: datetime.date
    sections: list  # [(見出し, [行])]

    @property
    def week(self):
        return iso_week(self.date)

    @property
    def url(self):
        return f"{PAGE}#{self.version.replace('.', '-')}"


def iso_week(date):
    y, w, _ = date.isocalendar()
    return f"{y}-w{w:02d}"


def parse(text):
    """changelog.md を版の並び（ページの順＝新しい順）にする。"""
    lines = text.splitlines()
    releases = []
    i = 0
    while i < len(lines):
        m = VERSION.fullmatch(lines[i].strip())
        if not m:
            i += 1
            continue
        j = i + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        date = datetime.datetime.strptime(lines[j].strip(), "%B %d, %Y").date()
        rel = Release(m.group(1), date, [])
        i = j + 1
        while i < len(lines) and not VERSION.fullmatch(lines[i].strip()):
            line = lines[i].rstrip()
            s = SECTION.fullmatch(line.strip())
            if s:
                rel.sections.append((s.group(1), []))
            elif line:
                if not rel.sections:  # 小さな版は節見出しが無い
                    rel.sections.append(("", []))
                rel.sections[-1][1].append(line)
            i += 1
        releases.append(rel)
    return releases


def by_week(releases):
    weeks = {}
    for r in releases:
        weeks.setdefault(r.week, []).append(r)
    for rs in weeks.values():
        rs.sort(key=lambda r: tuple(int(p) for p in r.version.split(".")))
    return weeks


def summary_line(week, rs):
    y, w = WEEK.fullmatch(week).groups()
    monday = datetime.date.fromisocalendar(int(y), int(w), 1)
    sunday = monday + datetime.timedelta(days=6)
    return (f"{week}  {monday}〜{sunday:%m-%d}  "
            f"v{rs[0].version}–v{rs[-1].version}  {len(rs)} releases")


def render(week, rs, fixes):
    out = [f"# {summary_line(week, rs)}", ""]
    for r in rs:
        out += [f"## {r.version} ({r.date}) {r.url}", ""]
        for head, body in r.sections:
            if head and FIXES.search(head) and not fixes:
                out += [f"**{head}**（--fixes で表示）", ""]
                continue
            out += [f"**{head}**"] if head else []
            out += [*body, ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("weeks", nargs="*", metavar="YYYY-wNN")
    ap.add_argument("--fixes", action="store_true")
    args = ap.parse_args()

    for w in args.weeks:
        if not WEEK.fullmatch(w):
            sys.exit(f"週は YYYY-wNN の形で指定する: {w}")
    try:
        weeks = by_week(parse(sys.stdin.read()))
    except (ValueError, IndexError) as e:
        sys.exit(f"changelog の形式が想定と違う（版の次の行が日付でない）: {e}")
    if not weeks:
        sys.exit("changelog から版が見つからない。取得に失敗したか、ページの形式が変わった")

    if not args.weeks:
        this_week = iso_week(datetime.date.today())
        for w in sorted(weeks, reverse=True):
            if w != this_week:
                print(summary_line(w, weeks[w]))
        return
    for w in args.weeks:
        if w in weeks:
            print(render(w, weeks[w], args.fixes))
        else:
            print(f"# {w}: この週に出た版は無い\n")


if __name__ == "__main__":
    main()
