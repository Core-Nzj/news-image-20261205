#!/usr/bin/env python3
"""Build pre-rendered grayscale alpha text atlas for runtime use without Pillow.

Development-only tool (requires Pillow). Generates:
  - fonts/atlas.bin : zlib-compressed binary atlas readable with stdlib zlib + struct
  - fonts/lines.json: metadata (id, width, height, font, size, text) for each line

Binary format of fonts/atlas.bin (after zlib.decompress):
  Header (8 bytes, big-endian):
    magic   : 4s  = b"ATLS"
    version : H   = 1
    count   : H   = number of rendered lines

  Repeated `count` times:
    id_len  : H   = byte length of UTF-8 line id
    id      : {id_len}s = UTF-8 line id
    width   : H   = bitmap width in pixels
    height  : H   = bitmap height in pixels
    pixels  : {width * height}B = row-major 8-bit grayscale alpha (0..255)
"""

from __future__ import annotations

import hashlib
import json
import struct
import zlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = ROOT / "fonts"
ATLAS_PATH = FONTS_DIR / "atlas.bin"
LINES_JSON_PATH = FONTS_DIR / "lines.json"

FONT_FILES = {
    "Regular": FONTS_DIR / "DejaVuSans.ttf",
    "Bold": FONTS_DIR / "DejaVuSans-Bold.ttf",
}

ATLAS_MAGIC = b"ATLS"
ATLAS_VERSION = 1

# Fixed line table: (id, text, font_style, size_px)
LINES: list[tuple[str, str, str, int]] = [
    ("title", "THE WORLD IN ONE DAY", "Bold", 52),
    ("date", "DEC 5, 2026", "Bold", 24),
    ("subtitle", "SATURDAY, 5 DECEMBER 2026 \u2014 FIVE STORIES, ONE DAY", "Bold", 18),
    ("tag1", "1 USA", "Bold", 14),
    ("tag2", "2 UKRAINE", "Bold", 14),
    ("tag3", "3 F1", "Bold", 14),
    ("tag4", "4 UK", "Bold", 14),
    ("tag5", "5 PAKISTAN", "Bold", 14),
    ("h_ukr_1", "UKRAINE HIT BY MASSIVE", "Bold", 36),
    ("h_ukr_2", "BARRAGE", "Bold", 36),
    ("b_ukr_1", "RUSSIA STRIKES KYIV AND CITIES", "Regular", 16),
    ("b_ukr_2", "OVERNIGHT \u2014 AT LEAST 12 KILLED.", "Regular", 16),
    ("h_f1_1", "HADJAR TAKES MAIDEN", "Bold", 28),
    ("h_f1_2", "POLE IN ABU DHABI", "Bold", 28),
    ("b_f1_1", "ISACK HADJAR STUNS QUALIFYING", "Regular", 16),
    ("b_f1_2", "WITH HIS FIRST F1 POLE.", "Regular", 16),
    ("h_usa_1", "US ARMY EXECUTES BY", "Bold", 20),
    ("h_usa_2", "FIRING SQUAD", "Bold", 20),
    ("b_usa_1", "FORT HOOD GUNMAN NIDAL HASAN", "Regular", 14),
    ("b_usa_2", "EXECUTED \u2014 FIRST US MILITARY", "Regular", 14),
    ("b_usa_3", "EXECUTION SINCE 1961.", "Regular", 14),
    ("stamp", "EXECUTED", "Bold", 20),
    ("h_uk_1", "LONDON MARCHES", "Bold", 20),
    ("h_uk_2", "AGAINST AI", "Bold", 20),
    ("b_uk_1", "PROTESTERS DEMAND AI RULES AND A", "Regular", 14),
    ("b_uk_2", "PAUSE ON NEW DATA CENTRES \u2014 MI6", "Regular", 14),
    ("b_uk_3", "CHIEF WARNS OF \u2018CATASTROPHIC\u2019 AI RISK.", "Regular", 14),
    ("ai_sign", "AI", "Bold", 24),
    ("h_pak_1", "MINE SIEGE ENDS,", "Bold", 20),
    ("h_pak_2", "8 KILLED", "Bold", 20),
    ("b_pak_1", "PAKISTAN ENDS OPERATION AT REKO", "Regular", 14),
    ("b_pak_2", "DIQ COPPER-GOLD MINE \u2014 8 HOSTAGES", "Regular", 14),
    ("b_pak_3", "CONFIRMED DEAD.", "Regular", 14),
    ("mine_tag", "8 KILLED", "Bold", 14),
    ("footer", "SOURCES: THE GUARDIAN, AL JAZEERA, REUTERS \u2014 5 DECEMBER 2026", "Regular", 12),
]


def render_line(text: str, font: ImageFont.FreeTypeFont) -> tuple[int, int, bytes]:
    """Render a single line to an 8-bit grayscale alpha bitmap."""
    left, top, right, bottom = font.getbbox(text)
    width = right - left
    height = bottom - top
    if width <= 0 or height <= 0:
        raise ValueError(f"Empty bounding box for text: {text!r}")

    img = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(img)
    draw.text((-left, -top), text, font=font, fill=255)
    pixels = img.tobytes()
    assert len(pixels) == width * height
    return width, height, pixels


def pack_atlas(entries: list[tuple[str, int, int, bytes]]) -> bytes:
    """Serialize and zlib-compress rendered line bitmaps deterministically."""
    chunks: list[bytes] = [struct.pack(">4sHH", ATLAS_MAGIC, ATLAS_VERSION, len(entries))]
    for line_id, width, height, pixels in entries:
        id_bytes = line_id.encode("utf-8")
        if len(pixels) != width * height:
            raise ValueError(f"Pixel size mismatch for {line_id}")
        chunks.append(struct.pack(">H", len(id_bytes)))
        chunks.append(id_bytes)
        chunks.append(struct.pack(">HH", width, height))
        chunks.append(pixels)
    raw = b"".join(chunks)
    return zlib.compress(raw, level=9)


def load_atlas(path: Path) -> dict[str, tuple[int, int, bytes]]:
    """Reference stdlib-only decoder (uses only zlib and struct)."""
    data = zlib.decompress(path.read_bytes())
    magic, version, count = struct.unpack_from(">4sHH", data, 0)
    if magic != ATLAS_MAGIC or version != ATLAS_VERSION:
        raise ValueError(f"Unsupported atlas header: magic={magic!r}, version={version}")
    pos = 8
    result: dict[str, tuple[int, int, bytes]] = {}
    for _ in range(count):
        (id_len,) = struct.unpack_from(">H", data, pos)
        pos += 2
        line_id = data[pos : pos + id_len].decode("utf-8")
        pos += id_len
        width, height = struct.unpack_from(">HH", data, pos)
        pos += 4
        nbytes = width * height
        pixels = data[pos : pos + nbytes]
        pos += nbytes
        result[line_id] = (width, height, pixels)
    if pos != len(data):
        raise ValueError(f"Trailing bytes in atlas: parsed {pos} of {len(data)}")
    return result


def build_atlas() -> None:
    font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
    entries: list[tuple[str, int, int, bytes]] = []
    metadata: list[dict[str, object]] = []
    seen_ids: set[str] = set()

    for line_id, text, style, size in LINES:
        if line_id in seen_ids:
            raise ValueError(f"Duplicate line id: {line_id}")
        seen_ids.add(line_id)

        key = (style, size)
        if key not in font_cache:
            font_path = FONT_FILES[style]
            if not font_path.is_file():
                raise FileNotFoundError(f"Font file not found: {font_path}")
            font_cache[key] = ImageFont.truetype(
                str(font_path),
                size,
                layout_engine=ImageFont.Layout.BASIC,
            )

        width, height, pixels = render_line(text, font_cache[key])
        entries.append((line_id, width, height, pixels))
        metadata.append(
            {
                "id": line_id,
                "width": width,
                "height": height,
                "font": style,
                "size": size,
                "text": text,
            }
        )

    compressed = pack_atlas(entries)
    ATLAS_PATH.write_bytes(compressed)

    lines_json_text = json.dumps(metadata, ensure_ascii=False, indent=2) + "\n"
    LINES_JSON_PATH.write_text(lines_json_text, encoding="utf-8", newline="\n")

    # Round-trip verification with stdlib-only decoder
    decoded = load_atlas(ATLAS_PATH)
    assert len(decoded) == len(entries)
    for line_id, width, height, pixels in entries:
        dw, dh, dpixels = decoded[line_id]
        assert (dw, dh, dpixels) == (width, height, pixels), f"Round-trip mismatch: {line_id}"

    digest = hashlib.sha256(compressed).hexdigest()
    print(f"Wrote {ATLAS_PATH} ({len(compressed)} bytes, sha256={digest[:16]}...)")
    print(f"Wrote {LINES_JSON_PATH} ({len(metadata)} lines)")


if __name__ == "__main__":
    build_atlas()
