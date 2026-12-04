#!/usr/bin/env python3
"""scan.py / metrics.py の判定ロジックのテスト。"""

import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from metrics import (baseline_index, ci_failure_rate, ci_wait_minutes, compare, count_feedback, flatten,  # noqa: E402
                     in_repo, parse_time)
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
