# verse-image-gen

Random Bible verse → paper-texture quote card. Fetches Indonesian
**Terjemahan Baru (TB)** passages from [alkitab.mobi](https://alkitab.mobi),
renders them as a portrait quote graphic with Pillow, and can deliver the
result to Telegram.

![Example quote card](docs/example.jpg)

The project combines three previously separate scripts into one importable
package plus three thin CLIs:

| Script | What it does |
|---|---|
| `scripts/random_bible_verse.py` | Print a random (or specific) TB verse as text |
| `scripts/quote_image.py` | Render any reference + verse pair as an image |
| `scripts/verse_image.py` | Fetch a verse **and** render it in one step (optionally upload) |

## Requirements

- Python **3.10+**
- [Pillow](https://python-pillow.org/) ≥ 10 (the only Python dependency)
- `curl` — only for `--send` (photo upload to Telegram)

The fonts (`Playfair Display`, `Lora`, both OFL) are bundled in
`verse_image_gen/fonts/`, so rendering works offline.

## Installation

```bash
git clone https://github.com/yohanesgultom/verse-image-gen.git
cd verse-image-gen

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Everything also runs straight from the checkout — the `scripts/*.py` files put
the repo root on `sys.path`, so `pip install` is optional for casual use.

To get the short console commands (`verse-image`, `quote-image`,
`random-bible-verse`) on your `PATH`:

```bash
pip install -e .
verse-image --help
```

## Configuration

All configuration is through environment variables (or a `.env` file — a
template is in [`.env.example`](.env.example)). Nothing is required unless you
use `--send`.

| Variable | Used by | Default | Purpose |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | `--send` | — | Bot token from [@BotFather](https://t.me/BotFather) |
| `VERSE_IMAGE_CHAT_ID` | `--send` | — | Default chat id / `@channel` for delivery |
| `VERSE_IMAGE_ENV_FILE` | `--send` | — | Explicit `.env` path |
| `VERSE_IMAGE_OUT_DIR` | `verse_image.py` | `~/verse-images` | Where generated cards are written |
| `VERSE_FONT_DIR` | `quote_image.py` | bundled fonts | Directory with `PlayfairDisplay.ttf` and `Lora.ttf` |
| `VERSE_SSL_VERIFY` | all fetches | `0` | Set to `1` to verify TLS against alkitab.mobi |
| `VERSE_MAX_JPEG_BYTES` | rendering | `50000` | Size cap; JPEG quality steps down until it fits |

**Token lookup order** for `--send`: `TELEGRAM_BOT_TOKEN` in the environment →
`--env-file PATH` → `$VERSE_IMAGE_ENV_FILE` → `./.env` → `~/.env` →
`$HERMES_HOME/.env`. Values are validated, so a placeholder like `***` is
never used.

Keep `.env` out of git (it is already in `.gitignore`):

```bash
cp .env.example .env
chmod 600 .env
$EDITOR .env
```

## Usage

### 1. `random_bible_verse.py` — verse as text

Fetches the passage and prints `*Reference*` followed by the text, or JSON with
`--json`.

```bash
python3 scripts/random_bible_verse.py                      # random favourite
python3 scripts/random_bible_verse.py "yohanes+3:16"       # specific reference
python3 scripts/random_bible_verse.py "Matius 5:14-16"     # spaces are fine
python3 scripts/random_bible_verse.py "mazmur+23:1" --json
python3 scripts/random_bible_verse.py --send --chat-id 123456789
```

| Option | Default | Description |
|---|---|---|
| `reference` (positional) | random favourite | alkitab.mobi slug, e.g. `yohanes+3:16`; spaces are converted to `+` and lowercased |
| `--json` | off | Print `{"reference": ..., "text": ...}` |
| `--send` | off | Deliver the verse to Telegram as a text message |
| `--chat-id ID` | `$VERSE_IMAGE_CHAT_ID` | Telegram destination for `--send` |
| `--env-file PATH` | auto | Read `TELEGRAM_BOT_TOKEN` from this file |
| `--attempts N` | `5` | Fetch attempts, exponential backoff (2/4/8/16 s) |
| `--timeout S` | `30` | Per-request timeout |
| `--verify-ssl` | off | Verify TLS (see [Notes](#notes)) |

### 2. `quote_image.py` — render an image

Takes a reference and verse from arguments, stdin, or a file, and writes a
736×1104 JPEG by default. It prints the written path, so it composes in
pipelines.

```bash
python3 scripts/quote_image.py "John 13:7" "You may not understand what I'm doing right now, but one day it will all make sense." -o quote.jpg

# Read two lines from stdin: reference, then verse
printf 'Mazmur 23:1\nTUHAN adalah gembalaku, takkan kekurangan aku.' | \
  python3 scripts/quote_image.py - -o quote.jpg

# …or from a file
python3 scripts/quote_image.py --file verse.txt -o quote.jpg

# Inline sign-off, pinned background, larger canvas
python3 scripts/quote_image.py "John 13:7" "…" --attribution "- Jesus" \
  --bg "#CCE6E2" --width 1080 --height 1620 -o quote.jpg
```

| Option | Default | Description |
|---|---|---|
| `reference`, `verse` (positional) | — | Reference and verse text |
| `-` / `--stdin` | off | Read two lines from stdin (first = reference) |
| `--file PATH` | — | Read two lines from a file |
| `-o`, `--out PATH` | `quote.jpg` | Output path; extension decides JPEG vs. other format |
| `--attribution TEXT` | none | Sign-off appended to the verse, e.g. `- Jesus` |
| `--width N` | `736` | Output width in pixels |
| `--height N` | `1104` | Output height in pixels |
| `--scale N` | `2` | Supersampling factor (1–4); higher = cleaner edges, slower |
| `--bg "#RRGGBB"` | random | Pin the paper colour; palette: `#E7E4DF #E6CDCC #E2E6CC #D0E6CC #CCE6E2 #D7CCE6 #E6CCE0 #FCFCFC` |
| `--quality N` | `78` | JPEG quality ceiling; lowered automatically to respect `VERSE_MAX_JPEG_BYTES` |

### 3. `verse_image.py` — fetch + render in one step

The one-shot command. By default it prints a single line,
`MEDIA:/absolute/path.jpg`, which Hermes-style agents turn into a native photo
delivery; with `--send` it uploads the photo itself (via `curl`, 3 retries,
90 s budget) and prints progress to stderr.

```bash
python3 scripts/verse_image.py                     # random verse → MEDIA:<path>
python3 scripts/verse_image.py "yohanes+3:16"      # specific verse
python3 scripts/verse_image.py --out /tmp/card.jpg # exact output path
python3 scripts/verse_image.py --bg "#D7CCE6" --width 1080 --height 1620
python3 scripts/verse_image.py --send --chat-id 123456789
```

| Option | Default | Description |
|---|---|---|
| `reference` (positional) | random favourite | alkitab.mobi slug, e.g. `yohanes+3:16` |
| `--out PATH` | timestamped in `--out-dir` | Exact output path |
| `--out-dir DIR` | `$VERSE_IMAGE_OUT_DIR` or `~/verse-images` | Output directory |
| `--send` | off | Upload to Telegram instead of printing `MEDIA:` |
| `--chat-id ID` | `$VERSE_IMAGE_CHAT_ID` | Telegram destination |
| `--env-file PATH` | auto | Read `TELEGRAM_BOT_TOKEN` from this file |
| `--width`, `--height` | `736`, `1104` | Canvas size |
| `--scale N` | `2` | Supersampling factor |
| `--bg "#RRGGBB"` | random | Paper colour |
| `--quality N` | `78` | JPEG quality ceiling |
| `--keep N` | `100` | Keep only the newest N `verse-*.jpg` in `--out-dir` |
| `--attempts N` | `5` | Fetch attempts |
| `--timeout S` | `30` | Per-request timeout |
| `--verify-ssl` | off | Verify TLS |

## Programmatic use

```python
from verse_image_gen import fetch_verse, render_quote

reference, text = fetch_verse("yohanes+3:16")
path = render_quote(reference, text, "verse.jpg", bg="#E6CDCC")
print(path)
```

Lower-level pieces are available too:

- `verse_image_gen.bible.parse(html)` → `(reference, text)`
- `verse_image_gen.render.render_quote(...)` — same keyword arguments as the CLI
- `verse_image_gen.telegram.send_message(...)` / `send_photo(...)`

## How it works

1. **Fetch** — `bible.build_url()` builds `https://alkitab.mobi/tb/passage/<slug>`;
   `bible.parse()` extracts verse paragraphs (`<p><span class="style1">…`) and
   strips the per-verse anchor labels. Requests retry with exponential backoff.
   With no reference given, a random entry from
   [`verse_image_gen/favorite_verses.txt`](verse_image_gen/favorite_verses.txt)
   (one per line; `#` comments and blank lines ignored) is used.
2. **Render** — `render.render_quote()` lays out the reference (Playfair
   Display, bold) and body (Lora) on a transparent canvas, shrinks type until
   the block fits 62 % of the canvas height, centres it optically, downsamples
   from `2×`, then adds paper grain, fibre specks, mottling and a vignette.
3. **Deliver** — optional Telegram text/photo upload; photo quality steps down
   until the JPEG is under 50 KB (keeps uploads fast).

## Project layout

```
verse-image-gen/
├── verse_image_gen/
│   ├── bible.py          # alkitab.mobi fetch + parse
│   ├── favorite_verses.txt # random-pick references, one per line (edit freely)
│   ├── render.py         # paper-texture quote renderer (Pillow)
│   ├── telegram.py       # Bot API text + photo delivery
│   ├── cli.py            # the three argparse front ends
│   └── fonts/            # PlayfairDisplay.ttf, Lora.ttf (OFL)
├── scripts/
│   ├── random_bible_verse.py
│   ├── quote_image.py
│   └── verse_image.py
├── tests/                # unittest suite (stdlib only, no network)
├── docs/example.jpg
├── requirements.txt
├── pyproject.toml
└── .env.example
```

## Notes

- **Scraping** — alkitab.mobi has no public API; the parser follows its current
  HTML. If the site changes, `bible.parse()` is the only place to adjust.
- **TLS** — alkitab.mobi's certificate chain fails on some OpenSSL builds, so
  verification is off by default. Pass `--verify-ssl` (or set
  `VERSE_SSL_VERIFY=1`) where your trust store accepts it.
- **Telegram** — photos are uploaded with `curl`; `--send` needs a bot token and
  a chat id. The bot must be a member of the target chat/channel.
- **Output size** — the renderer targets a 50 KB JPEG so Telegram photo uploads
  stay fast. Raise `VERSE_MAX_JPEG_BYTES` (and `--quality`) for print-quality
  output.

## Tests

Basic unit tests live in [`tests/`](tests/) and use only the standard
library (`unittest`) — no network, Telegram, or `curl` calls are made;
HTTP, uploads, and sleeps are mocked. Install the runtime dependency
first, then run:

```bash
pip install -r requirements.txt
python3 -m unittest discover -s tests -v
```

Coverage: passage parsing/fetch retries (`test_bible.py`), rendering
(`test_render.py`), token lookup and Telegram delivery (`test_telegram.py`),
all three CLI front ends behind `scripts/` (`test_cli.py`), and the
`scripts/*.py` wrappers themselves (`test_scripts.py`).

## License

MIT — see [LICENSE](LICENSE). Bundled fonts are licensed under the SIL Open
Font License 1.1; see [verse_image_gen/fonts/README.md](verse_image_gen/fonts/README.md).
