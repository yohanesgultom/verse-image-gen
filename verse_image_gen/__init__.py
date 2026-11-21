"""Random verse image generator.

Three building blocks, combined into one importable package:

* :mod:`verse_image_gen.bible` — fetch Indonesian TB verses from alkitab.mobi
* :mod:`verse_image_gen.render` — draw a paper-texture quote card with Pillow
* :mod:`verse_image_gen.telegram` — optionally deliver text/photo via Telegram
"""

__version__ = "1.0.0"

from .bible import FAVORITE_VERSES, fetch_verse, random_slug  # noqa: E402
from .render import render_quote  # noqa: E402

__all__ = ["FAVORITE_VERSES", "fetch_verse", "random_slug", "render_quote", "__version__"]
