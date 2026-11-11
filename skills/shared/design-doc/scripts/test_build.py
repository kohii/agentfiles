import hashlib
import tempfile
import unittest
from pathlib import Path

from build import build, new_side_lines

DIFF = """\
diff --git a/src/save.ts b/src/save.ts
index 1111111..2222222 100644
--- a/src/save.ts
+++ b/src/save.ts
@@ -10,3 +10,4 @@ export class Save {
 \tconstructor() {}
-\told() {}
+\tcaptureSave(format) {}
+\tcommit() {}
 }
"""
BASE = "https://github.com/o/r/pull/1/files"
ANCHOR = "diff-" + hashlib.sha256(b"src/save.ts").hexdigest()


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.files = new_side_lines(DIFF)

    def test_links_to_the_new_side_line(self):
        out, errors = build('<a href="pr:src/save.ts::commit(">x</a>', Path("."), [(self.files, BASE)])
        self.assertEqual(errors, [])
        self.assertIn(f'href="{BASE}#{ANCHOR}R12" target="_blank"', out)

    def test_links_to_the_file_without_text(self):
        out, _ = build('<a href="pr:src/save.ts">x</a>', Path("."), [(self.files, BASE)])
        self.assertIn(f'href="{BASE}#{ANCHOR}"', out)

    def test_reports_every_unresolved_reference(self):
        source = '<a href="pr:src/save.ts::old(">a</a><a href="pr:src/none.ts">b</a><img src="embed:none.png">'
        _, errors = build(source, Path("."), [(self.files, BASE)])
        self.assertEqual(len(errors), 3)

    def test_pr_number_prefix_links_to_that_pr(self):
        later = "https://github.com/o/r/pull/12/files"
        source = '<a href="pr12:src/save.ts">a</a><a href="pr1:src/save.ts">b</a><a href="pr2:src/save.ts">c</a>'
        out, errors = build(source, Path("."), [(self.files, later), (self.files, BASE)])
        self.assertIn(f'<a href="{later}#{ANCHOR}"', out)
        self.assertIn(f'<a href="{BASE}#{ANCHOR}"', out)
        self.assertEqual(errors, ["pr2:src/save.ts: その番号の PR の --base-url がない"])

    def test_bare_prefix_needs_a_single_pr(self):
        second = "https://github.com/o/r/pull/2/files"
        _, errors = build('<a href="pr:src/save.ts">a</a>', Path("."), [(self.files, BASE), (self.files, second)])
        self.assertEqual(len(errors), 1)

    def test_embeds_images_as_data_uri(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "shot.png").write_bytes(b"\x89PNG")
            out, errors = build('<img src="embed:shot.png">', Path(d), [])
        self.assertEqual(errors, [])
        self.assertIn('src="data:image/png;base64,iVBORw=="', out)


if __name__ == "__main__":
    unittest.main()
