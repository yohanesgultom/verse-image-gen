#!/usr/bin/env python3
"""Render a verse reference + text as a paper-texture quote image.

Run from a checkout without installing:

    ./scripts/quote_image.py "John 13:7" "You may not understand..." -o quote.jpg
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from verse_image_gen.cli import main_quote_image  # noqa: E402

if __name__ == "__main__":
    sys.exit(main_quote_image())
