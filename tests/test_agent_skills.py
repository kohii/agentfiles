import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parent.parent / "bin" / "agent-skills"


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.repo = root / "repo"
        self.extra = root / "extra"
        (self.repo / "bin").mkdir(parents=True)
        shutil.copy(CLI, self.repo / "bin" / "agent-skills")
        self.config = root / "config.toml"
        self.config.write_text(f'[sources]\nextra = "{self.extra}"\n')

    def tearDown(self):
        self.tmp.cleanup()

    def skill(self, base, section, name):
        d = base / section / name
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
        return d

    def sync(self, *args, check=True):
        env = {**os.environ, "HOME": str(self.home), "AGENTFILES_CONFIG": str(self.config)}
        return subprocess.run([str(self.repo / "bin" / "agent-skills"), "sync", *args],
                              capture_output=True, text=True, check=check, env=env)

    def links(self, agent):
        d = self.home / f".{agent}" / "skills"
        return {p.name: Path(os.readlink(p)) for p in d.iterdir() if p.is_symlink()}

    def test_links_each_section_to_its_harnesses(self):
        shared = self.skill(self.repo / "skills", "shared", "both")
        only_claude = self.skill(self.repo / "skills", "claude", "c")
        only_codex = self.skill(self.extra, "codex", "x")
        self.sync()
        self.assertEqual(self.links("claude"), {"both": shared, "c": only_claude})
        self.assertEqual(self.links("codex"), {"both": shared, "x": only_codex})

    def test_same_name_for_one_harness_is_an_error(self):
        self.skill(self.repo / "skills", "shared", "dup")
        self.skill(self.extra, "claude", "dup")
        result = self.sync(check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dup", result.stderr)

    def test_removes_links_it_no_longer_distributes(self):
        keep = self.skill(self.repo / "skills", "shared", "keep")
        gone = self.skill(self.repo / "skills", "shared", "gone")
        self.skill(self.repo / "skills", "shared", "excluded")
        self.sync()
        shutil.rmtree(gone)
        excluded = Path(self.tmp.name) / "excluded.txt"
        excluded.write_text("excluded  # クラウドでは動かない\n")
        runtime = self.home / ".claude" / "skills"
        other = Path(self.tmp.name) / "other-tool" / "o"
        other.mkdir(parents=True)
        (runtime / "o").symlink_to(other)
        (runtime / ".system").mkdir()

        self.sync("--agent", "claude", "--exclude-file", str(excluded))
        # 他のツールが置いた link と、symlink でないものには触れない
        self.assertEqual(self.links("claude"), {"keep": keep, "o": other})
        self.assertTrue((runtime / ".system").is_dir())

    def test_does_not_replace_a_real_directory(self):
        self.skill(self.repo / "skills", "shared", "s")
        (self.home / ".claude" / "skills" / "s").mkdir(parents=True)
        result = self.sync(check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlink でない", result.stderr)


if __name__ == "__main__":
    unittest.main()
