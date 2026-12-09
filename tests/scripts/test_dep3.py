"""Unit tests of the Author field of scripts/dep3.py:

  python3 -m unittest discover -s tests/scripts -v
"""

import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
DEP3 = os.path.join(ROOT, "scripts", "dep3.py")

DIFF = """\
diff --git a/file b/file
index 1111111..2222222 100644
--- a/file
+++ b/file
@@ -1 +1 @@
-old
+new
"""


def format_patch(author):
    """A patch with the header of git format-patch, from the given author."""
    return f"""\
From 0123456789abcdef0123456789abcdef01234567 Mon Sep 17 00:00:00 2001
From: {author}
Date: Sat, 14 Nov 2026 12:31:44 +0100
Subject: [PATCH 1/1] Change the file

Replace the old line.
---
 file | 2 +-
 1 file changed, 1 insertion(+), 1 deletion(-)

{DIFF}"""


class AuthorTest(unittest.TestCase):
    def author(self, text):
        """The Author lines of the DEP-3 patch that dep3.py makes from text."""
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "change.patch")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            out = subprocess.run(
                [sys.executable, "-I", DEP3, path, "--name", "change.patch",
                 "--origin", "https://example.invalid/change.patch",
                 "--author", "Maintainer", "--email", "maintainer@example.invalid"],
                check=True, capture_output=True, encoding="utf-8").stdout
        return [line for line in out.splitlines() if line.startswith("Author: ")]

    def test_maintainer_gets_the_address(self):
        self.assertEqual(self.author(format_patch("Maintainer")),
                         ["Author: Maintainer <maintainer@example.invalid>"])

    def test_other_author_without_address_keeps_the_name(self):
        self.assertEqual(self.author(format_patch("Jane Doe")), ["Author: Jane Doe"])

    def test_author_with_address_stays(self):
        self.assertEqual(self.author(format_patch("Jane Doe <jane@example.invalid>")),
                         ["Author: Jane Doe <jane@example.invalid>"])

    def test_encoded_name_is_decoded(self):
        self.assertEqual(
            self.author(format_patch("=?UTF-8?q?Jos=C3=A9=20N=C3=BA=C3=B1ez?= <jose@example.invalid>")),
            ["Author: José Núñez <jose@example.invalid>"])

    def test_plain_diff_gets_the_maintainer(self):
        self.assertEqual(self.author(DIFF), ["Author: Maintainer <maintainer@example.invalid>"])


if __name__ == "__main__":
    unittest.main()
