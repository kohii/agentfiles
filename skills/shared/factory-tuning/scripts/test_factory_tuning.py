#!/usr/bin/env python3
"""scan.py / metrics.py の判定ロジックのテスト。"""

import datetime
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from metrics import (baseline_index, ci_failure_rate, ci_wait_minutes, compare, count_feedback,  # noqa: E402
                     date_ranges, escapes, flatten, grouped, in_repo, parse_time, pr_labels, pr_type, regressed_by,
                     turns_by_pr)
from scan import COMMAND_KINDS, classify, stale_refs, workflow_triggers  # noqa: E402


class WorkflowTriggersTest(unittest.TestCase):
    def test_block_keys_at_top_indent_only(self):
        text = "name: CI\non:\n  pull_request:\n  push:\n    branches: [main]\n    paths:\n      - 'a/**'\n\njobs:\n  x:\n"
        self.assertEqual(workflow_triggers(text), ["pull_request", "push"])

    def test_comments_and_blank_lines_inside_block(self):
        text = "on:\n  # nightly\n  schedule:\n    - cron: '0 0 * * *'\n\n  workflow_dispatch:\njobs: {}\n"
        self.assertEqual(workflow_triggers(text), ["schedule", "workflow_dispatch"])

    def test_inline_forms(self):
        self.assertEqual(workflow_triggers("on: push\n"), ["push"])
        self.assertEqual(workflow_triggers("on: [push, pull_request]\n"), ["push", "pull_request"])

    def test_missing(self):
        self.assertEqual(workflow_triggers("name: x\njobs: {}\n"), [])


class ClassifyTest(unittest.TestCase):
    def test_package_scripts(self):
        found = classify(["test", "test:scripts", "e2e", "lint:fix", "typecheck", "dev", "build:packages"], COMMAND_KINDS)
        self.assertEqual(found["test"], ["test", "test:scripts"])
        self.assertEqual(found["e2e"], ["e2e"])
        self.assertEqual(found["lint"], ["lint:fix"])
        self.assertIn("typecheck", found)
        self.assertNotIn("check", found)


class InRepoTest(unittest.TestCase):
    roots = ["/src/app", "/src/app-worktree", "/ws/app/fish"]

    def test_main_and_linked_worktrees(self):
        self.assertTrue(in_repo("/src/app", self.roots))
        self.assertTrue(in_repo("/src/app/.claude/worktrees/x", self.roots))
        self.assertTrue(in_repo("/src/app-worktree/fix/foo", self.roots))
        self.assertTrue(in_repo("/ws/app/fish/packages/core", self.roots))

    def test_sibling_repo_with_same_prefix(self):
        self.assertFalse(in_repo("/src/app-marketing", self.roots))
        self.assertFalse(in_repo("/ws/app/fishbone", self.roots))
        self.assertFalse(in_repo(None, self.roots))


class StaleRefsTest(unittest.TestCase):
    def test_reports_missing_paths_under_existing_roots_only(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "docs"))
            open(os.path.join(root, "docs", "guide.md"), "w").close()
            skill = os.path.join(root, ".claude", "skills", "run", "SKILL.md")
            os.makedirs(os.path.join(os.path.dirname(skill), "scripts"))
            open(os.path.join(os.path.dirname(skill), "scripts", "start.sh"), "w").close()
            with open(os.path.join(root, "AGENTS.md"), "w") as fh:
                fh.write("See `docs/guide.md`, `docs/gone.md:12`, `owner/repo`, `docs/<name>.md`, `~/x/y`.\n")
            with open(skill, "w") as fh:
                fh.write("Run `scripts/start.sh` then `scripts/stop.sh`.\n")
            files = ["AGENTS.md", ".claude/skills/run/SKILL.md"]
            self.assertEqual(stale_refs(root, files), [
                "AGENTS.md: docs/gone.md",
                ".claude/skills/run/SKILL.md: scripts/stop.sh",
            ])


class CiWaitTest(unittest.TestCase):
    def test_spans_all_runs_of_a_commit(self):
        runs = [
            {"headSha": "a", "createdAt": "2026-10-01T00:00:00Z", "updatedAt": "2026-10-01T00:02:00Z"},
            {"headSha": "a", "createdAt": "2026-10-01T00:00:30Z", "updatedAt": "2026-10-01T00:10:00Z"},
            {"headSha": "b", "createdAt": "2026-10-01T01:00:00Z", "updatedAt": "2026-10-01T01:04:00Z"},
        ]
        self.assertEqual(ci_wait_minutes(runs), 7.0)
        self.assertIsNone(ci_wait_minutes([]))


class CiFailureRateTest(unittest.TestCase):
    def test_counts_every_unsuccessful_conclusion(self):
        conclusions = ["success", "failure", "timed_out", "startup_failure", "cancelled", "skipped", "neutral", ""]
        self.assertEqual(ci_failure_rate(conclusions), 0.429)
        self.assertIsNone(ci_failure_rate([""]))


def merged_pr(number, title, hours=1, body="", labels=()):
    return {"number": number, "title": title, "body": body, "labels": [{"name": name} for name in labels],
            "createdAt": "2026-10-01T00:00:00Z", "mergedAt": f"2026-10-01T{hours:02d}:00:00Z"}


class PrTypeTest(unittest.TestCase):
    def test_conventional_prefix(self):
        self.assertEqual(pr_type("fix(grid): 列を挿入する"), "fix")
        self.assertEqual(pr_type("feat!: 設定を変える"), "feat")
        self.assertEqual(pr_type("Refactor: split"), "refactor")

    def test_titles_without_prefix(self):
        self.assertEqual(pr_type("列幅の計測を共用する"), "other")
        self.assertEqual(pr_type("Merge pull request #1 from a/b"), "other")


class EscapesTest(unittest.TestCase):
    def test_regressed_by_reads_only_its_own_line(self):
        body = "## なぜ\n#7 の続き。\n\nRegressed-by: #12, #34\nregressed-by: #56\nSee Regressed-by: #99 in the docs\n"
        self.assertEqual(regressed_by(body), [12, 34, 56])
        self.assertEqual(regressed_by(None), [])

    def test_counts_culprits_merged_before_the_period_too(self):
        merged = [
            merged_pr(10, "refactor: a"),
            merged_pr(11, "fix: b", body="Regressed-by: #10"),
            merged_pr(12, "fix: c", body="Regressed-by: #10\nRegressed-by: #3"),
            merged_pr(13, "fix: d", body="Regressed-by: #13"),
        ]
        self.assertEqual(escapes(merged), {10: [11, 12], 3: [12]})


class GroupedTest(unittest.TestCase):
    def test_by_type_counts_culprits_outside_the_period(self):
        merged = [merged_pr(10, "refactor: a", hours=10), merged_pr(11, "refactor: b", hours=20),
                  merged_pr(12, "fix: c", hours=2), merged_pr(13, "列幅を直す", hours=4)]
        culprits = [merged[0], {"number": 3, "title": "refactor: old"}, {"number": 4, "title": "feat: old"}]
        self.assertEqual(grouped(merged, culprits, {10: 6, 12: 1}, lambda pr: [pr_type(pr["title"])]), {
            "refactor": {"merged": 2, "lead_time_h_median": 15.0, "escaped": 2, "human_turns_per_pr": 6.0},
            "fix": {"merged": 1, "lead_time_h_median": 2.0, "escaped": 0, "human_turns_per_pr": 1.0},
            "other": {"merged": 1, "lead_time_h_median": 4.0, "escaped": 0, "human_turns_per_pr": None},
        })

    def test_by_label_counts_a_pr_under_each_of_its_labels(self):
        merged = [merged_pr(10, "fix: a", labels=["kind:bugfix", "preview:web"]), merged_pr(11, "fix: b", labels=["kind:bugfix"]),
                  merged_pr(12, "docs: c")]
        result = grouped(merged, [], {10: 4, 11: 2}, pr_labels)
        self.assertEqual({label: group["merged"] for label, group in result.items()}, {"kind:bugfix": 2, "preview:web": 1})
        self.assertEqual(result["kind:bugfix"]["human_turns_per_pr"], 3.0)


SESSION_A = "6f1d2c3a-8b4e-4c2a-9d7f-1e5b3a0c9d24"
SESSION_B = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"


class TurnsByPrTest(unittest.TestCase):
    sessions = [{"file": f"/logs/app/{SESSION_A}.jsonl", "user_turns": 6},
                {"file": f"/logs/2026/10/01/rollout-2026-10-01T00-00-00-{SESSION_B}.jsonl", "user_turns": 3}]

    def test_splits_a_session_between_the_prs_that_name_it(self):
        prs = [merged_pr(10, "feat: a", body=f"- セッション: claude/x · {SESSION_A} · 計画"),
               merged_pr(11, "fix: b", body=f"- セッション: claude/x · {SESSION_A}\n- セッション: codex/y · {SESSION_B}")]
        self.assertEqual(turns_by_pr(prs, self.sessions), {10: 3.0, 11: 6.0})

    def test_leaves_out_prs_without_a_local_session(self):
        prs = [merged_pr(10, "feat: a", body="- セッション: claude/x · ffffffff-ffff-4fff-8fff-ffffffffffff"),
               merged_pr(11, "fix: b", body=None)]
        self.assertEqual(turns_by_pr(prs, self.sessions), {})


class DateRangesTest(unittest.TestCase):
    def test_covers_every_day_once(self):
        day = datetime.date
        self.assertEqual(date_ranges(day(2026, 10, 1), day(2026, 10, 16)),
                         [("2026-10-01", "2026-10-07"), ("2026-10-08", "2026-10-14"), ("2026-10-15", "2026-10-16")])
        self.assertEqual(date_ranges(day(2026, 10, 1), day(2026, 10, 1)), [("2026-10-01", "2026-10-01")])


class CountFeedbackTest(unittest.TestCase):
    def test_matches_repo_field_only(self):
        listing = "\n".join([
            "a1  2026-10-19 claude/opus · smoothcsv · 1234",
            "b2  2026-10-19 codex/gpt · smoothcsv",
            "c3  2026-10-19 claude/opus · dotfiles · smoothcsv",
            "d4  2026-10-19 claude/opus · smoothcsv-web · 99",
        ])
        self.assertEqual(count_feedback(listing, "smoothcsv"), 2)


def record(at, errors=(), **sessions):
    return {"repo": "app", "at": at, "sessions": sessions, "errors": list(errors)}


class DiffTest(unittest.TestCase):
    def test_baseline_is_last_record_at_or_before_last_run(self):
        records = [record("2026-10-01T09:00:00+09:00"), record("2026-10-05T09:00:00+09:00"),
                   record("2026-10-12T09:00:00+09:00")]
        last_run = parse_time("2026-10-05T10:00:00+09:00").timestamp()
        self.assertEqual(baseline_index(records, last_run), 1)
        self.assertEqual(baseline_index(records, None), 1)
        self.assertEqual(baseline_index(records[:1], None), 0)

    def test_reports_errors_instead_of_no_change(self):
        lines = compare(record("2026-10-01T09:00:00+09:00", correction_rate=0.1),
                        record("2026-10-08T09:00:00+09:00", ["github: PR の CI を取得できなかった"], correction_rate=0.1))
        self.assertIn("取得できなかった: github: PR の CI を取得できなかった", lines)
        self.assertIn("主な指標に変化なし", lines)

    def test_lists_changed_key_metrics_only(self):
        lines = compare(record("2026-10-01T09:00:00+09:00", correction_rate=0.1, user_turns=10),
                        record("2026-10-08T09:00:00+09:00", correction_rate=0.05, user_turns=20))
        self.assertEqual(lines[1:], ["sessions.correction_rate: 0.1 → 0.05"])


class FlattenTest(unittest.TestCase):
    def test_skips_nested_and_missing_groups(self):
        record = {"sessions": {"sessions": 3, "by_harness": {"claude": 3}}, "github": None, "assets": {"skills": 2}}
        self.assertEqual(flatten(record), {"sessions.sessions": 3, "assets.skills": 2})


if __name__ == "__main__":
    unittest.main()
