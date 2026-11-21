import importlib.util
from pathlib import Path
import unittest

SCRIPT = (Path(__file__).resolve().parent.parent / "skills" / "claude"
          / "claude-code-whats-new" / "scripts" / "changelog_weeks.py")
spec = importlib.util.spec_from_file_location("changelog_weeks", SCRIPT)
cw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cw)

# docs の changelog.md と同じ形（新しい版が上、版の次の行が日付）
CHANGELOG = """
# Claude Code changelog

**2.1.12**

November 15, 2026

**Added**

* Added `fooSetting`

**3 bug fixes**

* Fixed a crash

**2.1.11**

November 10, 2026

* Fixed something small

**2.1.10**

November 8, 2026

**Changed**

* Changed bar
"""


class ChangelogWeeksTests(unittest.TestCase):
    def setUp(self):
        self.weeks = cw.by_week(cw.parse(CHANGELOG))

    def test_groups_releases_by_iso_week_oldest_first(self):
        self.assertEqual(sorted(self.weeks), ["2026-w45", "2026-w46"])
        self.assertEqual([r.version for r in self.weeks["2026-w46"]],
                         ["2.1.11", "2.1.12"])

    def test_render_hides_fixes_unless_asked(self):
        out = cw.render("2026-w46", self.weeks["2026-w46"], fixes=False)
        self.assertIn("v2.1.11–v2.1.12", out)
        self.assertIn("changelog#2-1-12", out)
        self.assertIn("`fooSetting`", out)
        self.assertIn("Fixed something small", out)  # 節見出しの無い版
        self.assertNotIn("Fixed a crash", out)
        full = cw.render("2026-w46", self.weeks["2026-w46"], fixes=True)
        self.assertIn("Fixed a crash", full)


if __name__ == "__main__":
    unittest.main()
