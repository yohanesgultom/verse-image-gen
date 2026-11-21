#!/usr/bin/env python3
"""Print a random (or specific) Indonesian TB verse from alkitab.mobi.

Run from a checkout without installing:

    ./scripts/random_bible_verse.py "yohanes+3:16"
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from verse_image_gen.cli import main_random_bible_verse  # noqa: E402

if __name__ == "__main__":
    sys.exit(main_random_bible_verse())
