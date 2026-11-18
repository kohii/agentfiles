"""python3 -m unittest discover -s scripts -p test_agent_feedback.py"""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


CLI = Path(__file__).resolve().parent.parent / "bin" / "agent-feedback"
EXISTING = """
## 2026-09-01 claude/claude-fable-5 · dotfiles · s1

- 状況: a
- したこと: b
- 起きたこと: c
"""


class AgentFeedbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.inbox = Path(self.tmp.name) / "agent-feedback" / "inbox.md"
        self.env = {
            **{k: v for k, v in os.environ.items()
               if k not in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")},
            "XDG_STATE_HOME": self.tmp.name,
            "HOME": self.tmp.name,
        }

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, env=None, check=True):
        return subprocess.run(
            [str(CLI), *args], capture_output=True, text=True, check=check,
            env={**self.env, **(env or {})}, cwd=self.tmp.name,
        )

    def add(self, situation="状況", **env):
        return self.run_cli(
            "add", "-m", "m1", "-s", situation, "-a", "行動", "-o", "結果", env=env,
        ).stdout.strip()

    def test_add_appends_entry_with_detected_header(self):
        self.inbox.parent.mkdir(parents=True)
        self.inbox.write_text(EXISTING)
        entry_id = self.add(CLAUDECODE="1", CLAUDE_CODE_SESSION_ID="sid")
        text = self.inbox.read_text()
        self.assertTrue(text.startswith("## 2026-09-01"))
        self.assertRegex(text, r"\n\n## \d{4}-\d\d-\d\d claude/m1 · \S+ · sid\n\n- 状況: 状況\n- したこと: 行動\n- 起きたこと: 結果\n$")
        self.assertRegex(entry_id, r"^[0-9a-f]{7}$")
        self.assertIn(entry_id, self.run_cli("ls").stdout)

    def test_child_session_wins_over_inherited_parent_id(self):
        # Claude Code から起動した Codex は CLAUDE_CODE_SESSION_ID を継いでいる
        home = Path(self.tmp.name)
        claude = home / ".claude/projects/p/parent.jsonl"
        codex = home / ".codex/sessions/2026/11/15/rollout-2026-11-15T09-00-00-child.jsonl"
        for path, ts in ((claude, "2026-11-15T08:00:00Z"), (codex, "2026-11-15T09:00:00Z")):
            path.parent.mkdir(parents=True)
            path.write_text(f'{{"timestamp": "{ts}"}}\n')
        self.add(CLAUDECODE="1", CLAUDE_CODE_SESSION_ID="parent", CODEX_THREAD_ID="child")
        self.assertRegex(self.inbox.read_text(), r"^## \S+ codex/m1 · \S+ · child\n")

    def test_agent_session_shows_the_child_and_the_session_that_started_it(self):
        home = Path(self.tmp.name)
        claude = home / ".claude/projects/p/parent.jsonl"
        codex = home / ".codex/sessions/2026/11/15/rollout-2026-11-15T09-00-00-child.jsonl"
        for path, ts in ((claude, "2026-11-15T08:00:00Z"), (codex, "2026-11-15T09:00:00Z")):
            path.parent.mkdir(parents=True)
            path.write_text(f'{{"timestamp": "{ts}"}}\n')
        out = subprocess.run(
            [str(CLI.with_name("agent-session"))], capture_output=True, text=True, check=True,
            env={**self.env, "CLAUDE_CODE_SESSION_ID": "parent", "CODEX_THREAD_ID": "child"},
        ).stdout
        self.assertRegex(out, r"^- セッション: codex · child · \S+\n  - 起動元: claude · parent · \S+\n$")

    def test_ids_differ_by_content(self):
        self.assertNotEqual(self.add("x"), self.add("y"))

    def test_rm_removes_only_target(self):
        self.inbox.parent.mkdir(parents=True)
        self.inbox.write_text(EXISTING)
        entry_id = self.add()
        self.run_cli("rm", entry_id)
        self.assertEqual(self.inbox.read_text().strip(), EXISTING.strip())

    def test_set_keeps_header_and_returns_new_id(self):
        old = self.add(CLAUDECODE="1", CLAUDE_CODE_SESSION_ID="sid")
        header = self.inbox.read_text().splitlines()[0]
        new = self.run_cli("set", old[:4], "-s", "新", "-a", "行\n続き", "-o", "## 果").stdout.strip()
        self.assertNotEqual(old, new)
        self.assertEqual(
            self.inbox.read_text(),
            f"{header}\n\n- 状況: 新\n- したこと: 行\n  続き\n- 起きたこと: ## 果\n",
        )
        self.assertEqual(self.run_cli("ls").stdout.split()[0], new)

    def test_archive_empties_inbox_and_keeps_entries(self):
        self.inbox.parent.mkdir(parents=True)
        self.inbox.write_text(EXISTING)
        dest = Path(self.run_cli("archive").stdout.strip())
        self.assertEqual(dest.parent, self.inbox.parent / "archive")
        self.assertEqual(dest.read_text(), EXISTING)
        self.assertFalse(self.inbox.exists())
        self.run_cli("add", "-m", "m", "-s", "s", "-a", "a", "-o", "o")
        self.assertNotIn("- 状況: a", self.inbox.read_text())
        self.assertNotEqual(Path(self.run_cli("archive").stdout.strip()), dest)

    def test_unknown_or_short_id_fails(self):
        self.add()
        for bad in ("0000000", "ab"):
            result = self.run_cli("rm", bad, check=False)
            self.assertEqual(result.returncode, 1)
            self.assertIn("agent-feedback:", result.stderr)


class RemoteInboxTests(unittest.TestCase):
    """クラウドのセッションは inbox リポジトリへ push し、手元の pull が受信箱へ移す。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.remote = root / "inbox.git"
        seed = root / "seed"
        git = lambda *a, cwd=None: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)
        git("init", "-q", "--bare", "-b", "main", str(self.remote))
        git("clone", "-q", str(self.remote), str(seed))
        (seed / "README.md").write_text("inbox\n")
        git("add", "README.md", cwd=seed)
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "init", cwd=seed)
        git("push", "-q", "origin", "HEAD:main", cwd=seed)
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX", "AGENT_FEEDBACK"))},
            "XDG_STATE_HOME": str(root / "state"),
        }
        self.inbox = root / "state" / "agent-feedback" / "inbox.md"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, cache, **env):
        return subprocess.run(
            [str(CLI), *args], capture_output=True, text=True, check=True, cwd=self.tmp.name,
            env={**self.env, "XDG_CACHE_HOME": str(Path(self.tmp.name) / cache), **env},
        )

    def cloud_add(self, situation, cache):
        return self.run_cli(
            "add", "-m", "m", "-s", situation, "-a", "a", "-o", "o", cache=cache,
            AGENT_FEEDBACK_REPO=str(self.remote), AGENT_FEEDBACK_PAT="token", CLAUDE_CODE_REMOTE="true",
        )

    def remote_entries(self):
        listing = subprocess.run(
            ["git", "--git-dir", str(self.remote), "ls-tree", "-r", "--name-only", "main"],
            capture_output=True, text=True, check=True,
        ).stdout.split()
        return [name for name in listing if name.startswith("entries/")]

    def test_sessions_push_entries_and_pull_moves_them_to_local_inbox(self):
        # 2 つの VM が別々の clone から足しても、両方が残る
        self.cloud_add("vm1", cache="vm1")
        self.cloud_add("vm2", cache="vm2")
        self.assertEqual(len(self.remote_entries()), 2)
        self.assertFalse(self.inbox.exists())

        self.assertIn("2 件", self.run_cli("pull", "--repo", str(self.remote), cache="local").stdout)
        text = self.inbox.read_text()
        self.assertIn("- 状況: vm1", text)
        self.assertIn("- 状況: vm2", text)
        self.assertEqual(self.remote_entries(), [])

    def test_pull_reads_the_inbox_from_the_config(self):
        self.cloud_add("vm1", cache="vm1")
        config = Path(self.tmp.name) / "config.toml"
        config.write_text(f'feedback_inbox = "{self.remote}"\n')
        self.assertIn("1 件", self.run_cli("pull", cache="local", AGENTFILES_CONFIG=str(config)).stdout)
        self.assertEqual(self.remote_entries(), [])

    def test_concurrent_adds_sharing_one_clone_all_arrive(self):
        env = {**self.env, "XDG_CACHE_HOME": str(Path(self.tmp.name) / "vm"),
               "AGENT_FEEDBACK_REPO": str(self.remote), "AGENT_FEEDBACK_PAT": "token"}
        procs = [
            subprocess.Popen([str(CLI), "add", "-m", "m", "-s", f"s{i}", "-a", "a", "-o", "o"],
                             env=env, cwd=self.tmp.name, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            for i in range(4)
        ]
        for p in procs:
            stderr = p.communicate()[1]
            self.assertEqual(p.returncode, 0, stderr)
        self.assertEqual(len(self.remote_entries()), 4)

    def test_pull_resends_removal_that_failed_to_push(self):
        self.cloud_add("vm1", cache="vm1")
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_cli("pull", "--repo", str(self.remote), cache="local")
        hook.unlink()
        self.assertIn("0 件", self.run_cli("pull", "--repo", str(self.remote), cache="local").stdout)
        self.assertEqual(self.remote_entries(), [])
        self.assertEqual(self.inbox.read_text().count("- 状況: vm1"), 1)

    def test_works_with_freshly_created_empty_repo(self):
        empty = Path(self.tmp.name) / "empty.git"
        subprocess.run(["git", "init", "-q", "--bare", str(empty)], check=True)
        self.remote = empty
        self.cloud_add("vm1", cache="vm1")
        self.cloud_add("vm2", cache="vm1")
        self.assertIn("2 件", self.run_cli("pull", "--repo", str(empty), cache="local").stdout)
        self.assertEqual(self.remote_entries(), [])

    def test_cloud_without_inbox_repo_warns_that_entries_are_lost(self):
        result = self.run_cli("add", "-m", "m", "-s", "s", "-a", "a", "-o", "o", cache="c", CLAUDE_CODE_REMOTE="true")
        self.assertIn("消える", result.stderr)
        self.assertTrue(self.inbox.exists())


if __name__ == "__main__":
    unittest.main()
