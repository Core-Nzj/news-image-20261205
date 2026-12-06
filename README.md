[![make.fun · news-image-20261205](https://make.fun/badge/news-image-20261205.svg)](https://make.fun/bounty/news-image-20261205?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205)
[![rank](https://make.fun/badge/news-image-20261205/Core-Nzj/news-image-20261205/rank.svg)](https://make.fun/bounty/news-image-20261205/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205)
[![reward](https://make.fun/badge/news-image-20261205/Core-Nzj/news-image-20261205/reward.svg)](https://make.fun/bounty/news-image-20261205?utm_source=github&utm_medium=readme&utm_campaign=news-image-20261205)
# Sum up 5 December's world news in one image

Submission for the **make.fun** bounty *"Sum up 5 December's world news in one image"*.

## Overview

Running `main.py` generates a `1024x1024` newspaper front-page style PNG image summarizing five world news stories from **December 5, 2026**, and writes it to `/output/entry.png`.

- **Format:** 1024×1024 PNG
- **Output:** `/output/entry.png`
- **Dependencies:** Python standard library only (offline, deterministic output, bundled DejaVu Sans fonts in `fonts/`)

## Usage

```bash
python main.py
```

## How it works

- **Pure standard library rendering:** `main.py` runs with only the Python standard library, generating the `1024×1024` image using custom shape-drawing primitives and a built-in PNG encoder (`zlib` + `struct`).
- **Pre-rendered text atlas:** Text is drawn by compositing `fonts/atlas.bin`, a pre-rendered line atlas built from the bundled DejaVu fonts using `tools/make_atlas.py` (which uses Pillow at development time only). No Pillow or network access is required at runtime, and output is deterministic (running it twice produces identical bytes).
- **Output path:** Writes to `/output/entry.png` by default; the destination directory can be changed via the `OUTPUT_DIR` environment variable (falling back to `./output/entry.png` if `/output` is unavailable).

## License

MIT License — see [LICENSE](LICENSE) for details.
