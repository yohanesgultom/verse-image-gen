"""Tests for the thin scripts/*.py wrappers themselves.

Each wrapper just puts the repo root on sys.path and delegates to a
verse_image_gen.cli main; the mains are covered in test_cli.py. Here we
check the wrappers' contents and that each runs standalone via
``--help`` (no network involved).
"""

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = {
    "random_bible_verse.py": "main_random_bible_verse",
    "quote_image.py": "main_quote_image",
    "verse_image.py": "main_verse_image",
}


class ScriptWrapperTests(unittest.TestCase):
    def test_each_script_delegates_to_its_cli_main(self):
        for filename, main_name in SCRIPTS.items():
            with self.subTest(script=filename):
                source = (REPO_ROOT / "scripts" / filename).read_text(encoding="utf-8")
                self.assertTrue(source.startswith("#!/usr/bin/env python3"))
                self.assertIn("sys.path.insert", source)
                self.assertIn(f"from verse_image_gen.cli import {main_name}", source)
                self.assertIn(f"sys.exit({main_name}())", source)


@unittest.skipUnless(importlib.util.find_spec("PIL"), "Pillow not installed")
class ScriptHelpTests(unittest.TestCase):
    def test_help_exits_zero_and_shows_usage(self):
        for filename in SCRIPTS:
            with self.subTest(script=filename):
                proc = subprocess.run(
                    [sys.executable, str(REPO_ROOT / "scripts" / filename), "--help"],
                    cwd=REPO_ROOT,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("usage:", proc.stdout)
                self.assertIn(filename, proc.stdout)


if __name__ == "__main__":
    unittest.main()
