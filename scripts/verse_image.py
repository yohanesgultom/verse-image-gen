#!/usr/bin/env python3
"""Fetch a random TB verse and render it as an image.

Run from a checkout without installing:

    ./scripts/verse_image.py            # random verse, prints MEDIA:<path>
    ./scripts/verse_image.py --send     # upload to Telegram
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from verse_image_gen.cli import main_verse_image  # noqa: E402

if __name__ == "__main__":
    sys.exit(main_verse_image())
