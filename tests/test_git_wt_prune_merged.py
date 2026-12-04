import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "bin" / "git-wt-prune-merged"


class PruneMergedWorktreesTest(unittest.TestCase):
    def test_removes_only_clean_merged_worktrees_in_supported_locations(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory).resolve()
            ghq_root = home / "dev"
            repo = ghq_root / "project"
            commands = home / "bin"
            commands.mkdir()
            for name, body in {
                "ghq": 'printf "%s\\n" "$HOME/dev"',
                "gh": "exit 1",
            }.items():
                command = commands / name
                command.write_text(f"#!/bin/sh\n{body}\n")
                command.chmod(0o755)

            env = dict(os.environ, HOME=str(home), PATH=f"{commands}:{os.environ['PATH']}")

            def run(*args, cwd=home):
                return subprocess.run(
                    args, cwd=cwd, env=env, check=True, capture_output=True, text=True,
                ).stdout

            run("git", "init", "-q", "-b", "main", str(repo))
            run("git", "config", "user.name", "Test", cwd=repo)
            run("git", "config", "user.email", "test@example.com", cwd=repo)
            run("git", "commit", "-qm", "Initial commit", "--allow-empty", cwd=repo)

            orca = home / "orca" / "workspaces" / "project"
            worktrees = {
                "ghq-merged": ghq_root / "project-worktree" / "merged",
                "orca-merged": orca / "merged",
                "orca-dirty": orca / "dirty",
                "orca-unmerged": orca / "unmerged",
                "outside-merged": home / "orca" / "workspaces-other" / "merged",
            }
            for branch, worktree in worktrees.items():
                run("git", "worktree", "add", "-qb", branch, str(worktree), cwd=repo)
                (worktree / branch).write_text(f"{branch}\n")
                run("git", "add", branch, cwd=worktree)
                run("git", "commit", "-qm", branch, cwd=worktree)
                if branch != "orca-unmerged":
                    run("git", "merge", "-q", "--no-ff", "--no-edit", branch, cwd=repo)
            (worktrees["orca-dirty"] / "untracked.txt").touch()

            preview = run(str(SCRIPT), cwd=repo)
            self.assertIn("would remove: ghq-merged", preview)
            self.assertIn("would remove: orca-merged", preview)
            self.assertIn("skip (dirty): orca-dirty", preview)
            self.assertTrue(all(path.exists() for path in worktrees.values()))

            result = run(str(SCRIPT), "--all", "--execute")
            for branch in ("ghq-merged", "orca-merged"):
                self.assertIn(f"remove: {branch}", result)
                self.assertFalse(worktrees[branch].exists())
            for branch in ("orca-dirty", "orca-unmerged", "outside-merged"):
                self.assertTrue(worktrees[branch].exists(), result)
            branches = run("git", "branch", "--format=%(refname:short)", cwd=repo)
            self.assertEqual(
                set(branches.splitlines()),
                {"main", "orca-dirty", "orca-unmerged", "outside-merged"},
            )
