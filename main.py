#!/usr/bin/env python3
"""Generate a 1024x1024 newspaper front-page PNG summarizing 5 Dec 2026 world news.

Uses only the Python standard library (no Pillow) and pre-rendered text bitmaps
from fonts/atlas.bin + fonts/lines.json. Output is deterministic with no PNG
metadata chunks.
"""

from __future__ import annotations

import json
import math
import os
import struct
import sys
import zlib

# Canvas dimensions
WIDTH = 1024
HEIGHT = 1024

# Color palette (R, G, B)
COLOR_BG = (0xF4, 0xF1, 0xEA)        # #F4F1EA newsprint cream
COLOR_WHITE = (0xFF, 0xFF, 0xFF)     # #FFFFFF paper white
COLOR_BLACK = (0x11, 0x11, 0x11)     # #111111 ink black
COLOR_DARK_GRAY = (0x33, 0x33, 0x33) # #333333 body / footer / asphalt
COLOR_RED = (0xC8, 0x10, 0x2E)       # #C8102E tags / accents

# Panel art background & illustration palette
COLOR_UKR_BG = (0x1B, 0x1E, 0x33)    # #1B1E33 Ukraine night sky
COLOR_UKR_CITY = (0x2E, 0x33, 0x52)  # #2E3352 Ukraine city silhouette
COLOR_F1_BG = (0xDC, 0xE8, 0xF8)     # #DCE8F8 F1 sky blue
COLOR_USA_BG = (0xE7, 0xDF, 0xD4)    # #E7DFD4 USA panel background
COLOR_UK_BG = (0xFF, 0xFF, 0xFF)     # #FFFFFF AI demo background
COLOR_PAK_BG = (0xEA, 0xD9, 0xC2)    # #EAD9C2 Pakistan mine background
COLOR_ORANGE = (0xFF, 0x8A, 0x00)    # #FF8A00 orange accent
COLOR_YELLOW = (0xFF, 0xC4, 0x00)    # #FFC400 yellow accent
COLOR_BROWN = (0x8A, 0x6A, 0x45)     # #8A6A45 mountain brown

# Atlas format constants (must match tools/make_atlas.py)
ATLAS_MAGIC = b"ATLS"
ATLAS_VERSION = 1

# Layout geometry (1024x1024, top-left origin)
MARGIN = 32
HEADER_RECT = (32, 24, 960, 88)
HEADER_BORDER = 3.0

PANEL_BORDER = 1.5
TEXT_PAD_X = 16
TAG_INSET_X = 12
TAG_INSET_Y = 12
TAG_PAD_X = 8
TAG_PAD_Y = 6

# Panel specifications following spec-newsimage.md
# Bottom row uses h=380 (explicitly allowed by spec to keep generous footer room).
PANELS = [
    {
        "key": "ukraine",
        "x": 32,
        "y": 128,
        "w": 560,
        "h": 460,
        "art_bg": COLOR_UKR_BG,
        "tag": "tag2",
        "headlines": ["h_ukr_1", "h_ukr_2"],
        "headline_center": False,
        "bodies": ["b_ukr_1", "b_ukr_2"],
        "text_top_pad": 10,
        "headline_body_gap": 15,
        "headline_cap_h": 26,
    },
    {
        "key": "f1",
        "x": 608,
        "y": 128,
        "w": 384,
        "h": 460,
        "art_bg": COLOR_F1_BG,
        "tag": "tag3",
        "headlines": ["h_f1_1", "h_f1_2"],
        "headline_center": True,
        "bodies": ["b_f1_1", "b_f1_2"],
        "text_top_pad": 16,
        "headline_body_gap": 16,
        "headline_cap_h": 20,
    },
    {
        "key": "usa",
        "x": 32,
        "y": 604,
        "w": 309,
        "h": 380,
        "art_bg": COLOR_USA_BG,
        "tag": "tag1",
        "headlines": ["h_usa_1", "h_usa_2"],
        "headline_center": False,
        "bodies": ["b_usa_1", "b_usa_2", "b_usa_3"],
        "text_top_pad": 9,
        "headline_body_gap": 11,
        "headline_cap_h": 15,
    },
    {
        "key": "uk",
        "x": 357,
        "y": 604,
        "w": 309,
        "h": 380,
        "art_bg": COLOR_UK_BG,
        "tag": "tag4",
        "headlines": ["h_uk_1", "h_uk_2"],
        "headline_center": False,
        "bodies": ["b_uk_1", "b_uk_2", "b_uk_3"],
        "text_top_pad": 9,
        "headline_body_gap": 11,
        "headline_cap_h": 15,
    },
    {
        "key": "pakistan",
        "x": 682,
        "y": 604,
        "w": 309,
        "h": 380,
        "art_bg": COLOR_PAK_BG,
        "tag": "tag5",
        "headlines": ["h_pak_1", "h_pak_2"],
        "headline_center": False,
        "bodies": ["b_pak_1", "b_pak_2", "b_pak_3"],
        "text_top_pad": 9,
        "headline_body_gap": 11,
        "headline_cap_h": 15,
    },
]

FOOTER_RULE_Y = 994
FOOTER_TEXT_Y = 1002


class Canvas:
    """In-memory RGB24 pixel buffer with software shape primitives and PNG export."""

    def __init__(self, width: int, height: int, bg: tuple[int, int, int] = COLOR_BG) -> None:
        self.width = width
        self.height = height
        self.stride = width * 3
        self.buf = bytearray(bytes(bg) * (width * height))
        self.clip_x0 = 0
        self.clip_y0 = 0
        self.clip_x1 = width
        self.clip_y1 = height

    def set_clip(self, x: int, y: int, w: int, h: int) -> None:
        self.clip_x0 = max(0, x)
        self.clip_y0 = max(0, y)
        self.clip_x1 = min(self.width, x + w)
        self.clip_y1 = min(self.height, y + h)

    def clear_clip(self) -> None:
        self.clip_x0 = 0
        self.clip_y0 = 0
        self.clip_x1 = self.width
        self.clip_y1 = self.height

    def set_pixel(self, x: int, y: int, color: tuple[int, int, int]) -> None:
        if self.clip_x0 <= x < self.clip_x1 and self.clip_y0 <= y < self.clip_y1:
            idx = y * self.stride + x * 3
            self.buf[idx] = color[0]
            self.buf[idx + 1] = color[1]
            self.buf[idx + 2] = color[2]

    def blend_pixel(self, x: int, y: int, color: tuple[int, int, int], alpha: int) -> None:
        if alpha <= 0:
            return
        if not (self.clip_x0 <= x < self.clip_x1 and self.clip_y0 <= y < self.clip_y1):
            return
        idx = y * self.stride + x * 3
        if alpha >= 255:
            self.buf[idx] = color[0]
            self.buf[idx + 1] = color[1]
            self.buf[idx + 2] = color[2]
            return
        inv = 255 - alpha
        buf = self.buf
        buf[idx] = (color[0] * alpha + buf[idx] * inv + 127) // 255
        buf[idx + 1] = (color[1] * alpha + buf[idx + 1] * inv + 127) // 255
        buf[idx + 2] = (color[2] * alpha + buf[idx + 2] * inv + 127) // 255

    def fill_rect(self, x: int, y: int, w: int, h: int, color: tuple[int, int, int]) -> None:
        if w <= 0 or h <= 0:
            return
        x0 = max(self.clip_x0, x)
        y0 = max(self.clip_y0, y)
        x1 = min(self.clip_x1, x + w)
        y1 = min(self.clip_y1, y + h)
        if x0 >= x1 or y0 >= y1:
            return
        row_bytes = bytes(color) * (x1 - x0)
        row_len = len(row_bytes)
        stride = self.stride
        buf = self.buf
        offset_x = x0 * 3
        for py in range(y0, y1):
            start = py * stride + offset_x
            buf[start : start + row_len] = row_bytes

    def _blend_hline(
        self, x0: int, x1: int, y: int, color: tuple[int, int, int], alpha: int
    ) -> None:
        if y < self.clip_y0 or y >= self.clip_y1 or alpha <= 0:
            return
        cx0 = max(self.clip_x0, x0)
        cx1 = min(self.clip_x1, x1)
        if cx0 >= cx1:
            return
        if alpha >= 255:
            self.fill_rect(cx0, y, cx1 - cx0, 1, color)
            return
        r, g, b = color
        inv = 255 - alpha
        buf = self.buf
        base = y * self.stride + cx0 * 3
        end = y * self.stride + cx1 * 3
        for idx in range(base, end, 3):
            buf[idx] = (r * alpha + buf[idx] * inv + 127) // 255
            buf[idx + 1] = (g * alpha + buf[idx + 1] * inv + 127) // 255
            buf[idx + 2] = (b * alpha + buf[idx + 2] * inv + 127) // 255

    def _blend_vline(
        self, x: int, y0: int, y1: int, color: tuple[int, int, int], alpha: int
    ) -> None:
        if x < self.clip_x0 or x >= self.clip_x1 or alpha <= 0:
            return
        cy0 = max(self.clip_y0, y0)
        cy1 = min(self.clip_y1, y1)
        if cy0 >= cy1:
            return
        if alpha >= 255:
            self.fill_rect(x, cy0, 1, cy1 - cy0, color)
            return
        r, g, b = color
        inv = 255 - alpha
        buf = self.buf
        stride = self.stride
        col = x * 3
        for py in range(cy0, cy1):
            idx = py * stride + col
            buf[idx] = (r * alpha + buf[idx] * inv + 127) // 255
            buf[idx + 1] = (g * alpha + buf[idx + 1] * inv + 127) // 255
            buf[idx + 2] = (b * alpha + buf[idx + 2] * inv + 127) // 255

    def stroke_rect(
        self,
        x: int,
        y: int,
        w: int,
        h: int,
        color: tuple[int, int, int],
        width: float = 1.0,
    ) -> None:
        """Draw an inward rectangular border with exact corners.

        Supports fractional widths such as 1.5px by drawing `int(width)` solid
        outer pixel rings plus one inner ring blended at the fractional alpha.
        """
        if w <= 0 or h <= 0 or width <= 0:
            return
        full = int(width)
        frac = width - full

        if full > 0:
            t = min(full, w // 2, h // 2)
            if t == 0:
                self.fill_rect(x, y, w, h, color)
                return
            self.fill_rect(x, y, w, t, color)
            self.fill_rect(x, y + h - t, w, t, color)
            mid_h = h - 2 * t
            if mid_h > 0:
                self.fill_rect(x, y + t, t, mid_h, color)
                self.fill_rect(x + w - t, y + t, t, mid_h, color)

        if frac > 0.0:
            alpha = int(round(frac * 255))
            ix0 = x + full
            iy0 = y + full
            ix1 = x + w - full
            iy1 = y + h - full
            if ix0 < ix1 and iy0 < iy1:
                self._blend_hline(ix0, ix1, iy0, color, alpha)
                if iy1 - 1 > iy0:
                    self._blend_hline(ix0, ix1, iy1 - 1, color, alpha)
                if iy1 - iy0 > 2:
                    self._blend_vline(ix0, iy0 + 1, iy1 - 1, color, alpha)
                    if ix1 - 1 > ix0:
                        self._blend_vline(ix1 - 1, iy0 + 1, iy1 - 1, color, alpha)

    def draw_line(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        color: tuple[int, int, int],
        width: int = 1,
    ) -> None:
        """Draw a straight line segment with thickness `width` (>= 1)."""
        if width <= 0:
            return
        if width == 1:
            if y0 == y1:
                lx = min(x0, x1)
                self.fill_rect(lx, y0, abs(x1 - x0) + 1, 1, color)
                return
            if x0 == x1:
                ty = min(y0, y1)
                self.fill_rect(x0, ty, 1, abs(y1 - y0) + 1, color)
                return
            # Bresenham's line algorithm
            dx = abs(x1 - x0)
            dy = -abs(y1 - y0)
            sx = 1 if x0 < x1 else -1
            sy = 1 if y0 < y1 else -1
            err = dx + dy
            cx, cy = x0, y0
            while True:
                self.set_pixel(cx, cy, color)
                if cx == x1 and cy == y1:
                    break
                e2 = 2 * err
                if e2 >= dy:
                    err += dy
                    cx += sx
                if e2 <= dx:
                    err += dx
                    cy += sy
            return

        # Fast axis-aligned thick lines
        half = width // 2
        if y0 == y1:
            lx = min(x0, x1)
            self.fill_rect(lx, y0 - half, abs(x1 - x0) + 1, width, color)
            return
        if x0 == x1:
            ty = min(y0, y1)
            self.fill_rect(x0 - half, ty, width, abs(y1 - y0) + 1, color)
            return

        # Thick diagonal line via exact point-to-segment distance
        r = width * 0.5
        r2 = r * r
        pad = int(math.ceil(r))
        bx0 = max(self.clip_x0, min(x0, x1) - pad)
        bx1 = min(self.clip_x1 - 1, max(x0, x1) + pad)
        by0 = max(self.clip_y0, min(y0, y1) - pad)
        by1 = min(self.clip_y1 - 1, max(y0, y1) + pad)
        vx = x1 - x0
        vy = y1 - y0
        seg_len2 = vx * vx + vy * vy
        for py in range(by0, by1 + 1):
            for px in range(bx0, bx1 + 1):
                if seg_len2 == 0:
                    dist2 = (px - x0) ** 2 + (py - y0) ** 2
                else:
                    t = ((px - x0) * vx + (py - y0) * vy) / seg_len2
                    if t < 0.0:
                        t = 0.0
                    elif t > 1.0:
                        t = 1.0
                    proj_x = x0 + t * vx
                    proj_y = y0 + t * vy
                    dist2 = (px - proj_x) ** 2 + (py - proj_y) ** 2
                if dist2 <= r2:
                    self.set_pixel(px, py, color)

    def fill_circle(
        self, cx: int, cy: int, radius: int, color: tuple[int, int, int]
    ) -> None:
        """Draw a filled circle centered at (cx, cy) with integer radius."""
        if radius < 0:
            return
        if radius == 0:
            self.set_pixel(cx, cy, color)
            return
        r2 = radius * radius
        y_start = max(self.clip_y0, cy - radius)
        y_end = min(self.clip_y1 - 1, cy + radius)
        for py in range(y_start, y_end + 1):
            dy = py - cy
            rem = r2 - dy * dy
            if rem >= 0:
                dx = math.isqrt(rem)
                self.fill_rect(cx - dx, py, dx * 2 + 1, 1, color)

    def fill_triangle(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        color: tuple[int, int, int],
    ) -> None:
        """Draw a filled triangle using top-left scanline rasterization."""
        min_y = min(y0, y1, y2)
        max_y = max(y0, y1, y2)
        if min_y == max_y:
            return
        iy0 = max(self.clip_y0, int(math.floor(min_y)))
        iy1 = min(self.clip_y1 - 1, int(math.ceil(max_y)))
        edges = ((x0, y0, x1, y1), (x1, y1, x2, y2), (x2, y2, x0, y0))

        for y in range(iy0, iy1 + 1):
            py = y + 0.5
            xs: list[float] = []
            for ax, ay, bx, by in edges:
                if (ay <= py < by) or (by <= py < ay):
                    t = (py - ay) / (by - ay)
                    xs.append(ax + t * (bx - ax))
            if len(xs) >= 2:
                xs.sort()
                lx = int(math.ceil(xs[0] - 0.5))
                rx = int(math.floor(xs[-1] - 0.5))
                if rx >= lx:
                    self.fill_rect(lx, y, rx - lx + 1, 1, color)

    def blit_alpha(
        self,
        x: int,
        y: int,
        w: int,
        h: int,
        alpha_bytes: bytes,
        color: tuple[int, int, int],
    ) -> None:
        """Composite an 8-bit grayscale alpha bitmap onto the canvas in `color`."""
        dst_x0 = max(self.clip_x0, x)
        dst_y0 = max(self.clip_y0, y)
        dst_x1 = min(self.clip_x1, x + w)
        dst_y1 = min(self.clip_y1, y + h)
        if dst_x0 >= dst_x1 or dst_y0 >= dst_y1:
            return

        r, g, b = color
        buf = self.buf
        stride = self.stride
        src_x_start = dst_x0 - x
        span = dst_x1 - dst_x0

        for py in range(dst_y0, dst_y1):
            src_row = (py - y) * w + src_x_start
            dst_idx = py * stride + dst_x0 * 3
            for col in range(span):
                a = alpha_bytes[src_row + col]
                if a:
                    idx = dst_idx + col * 3
                    if a == 255:
                        buf[idx] = r
                        buf[idx + 1] = g
                        buf[idx + 2] = b
                    else:
                        inv = 255 - a
                        buf[idx] = (r * a + buf[idx] * inv + 127) // 255
                        buf[idx + 1] = (g * a + buf[idx + 1] * inv + 127) // 255
                        buf[idx + 2] = (b * a + buf[idx + 2] * inv + 127) // 255

    def to_png_bytes(self) -> bytes:
        """Encode RGB buffer into a deterministic, metadata-free PNG byte string."""
        raw = bytearray((self.stride + 1) * self.height)
        src = self.buf
        stride = self.stride
        row_step = stride + 1
        for y in range(self.height):
            dst_off = y * row_step
            raw[dst_off] = 0  # Filter type 0: None
            src_off = y * stride
            raw[dst_off + 1 : dst_off + row_step] = src[src_off : src_off + stride]

        compressed = zlib.compress(bytes(raw), level=9)

        def make_chunk(chunk_type: bytes, data: bytes) -> bytes:
            crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
            return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)

        ihdr_data = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + make_chunk(b"IHDR", ihdr_data)
            + make_chunk(b"IDAT", compressed)
            + make_chunk(b"IEND", b"")
        )


class TextAtlas:
    """Reader for fonts/atlas.bin and fonts/lines.json using only stdlib."""

    def __init__(self, fonts_dir: str) -> None:
        atlas_path = os.path.join(fonts_dir, "atlas.bin")
        lines_path = os.path.join(fonts_dir, "lines.json")

        with open(lines_path, "r", encoding="utf-8") as f:
            lines_list = json.load(f)
        self.meta: dict[str, dict[str, object]] = {entry["id"]: entry for entry in lines_list}

        with open(atlas_path, "rb") as f:
            data = zlib.decompress(f.read())

        magic, version, count = struct.unpack_from(">4sHH", data, 0)
        if magic != ATLAS_MAGIC or version != ATLAS_VERSION:
            raise ValueError(f"Unsupported atlas header: magic={magic!r}, version={version}")

        pos = 8
        self.bitmaps: dict[str, tuple[int, int, bytes]] = {}
        for _ in range(count):
            (id_len,) = struct.unpack_from(">H", data, pos)
            pos += 2
            line_id = data[pos : pos + id_len].decode("utf-8")
            pos += id_len
            w, h = struct.unpack_from(">HH", data, pos)
            pos += 4
            nbytes = w * h
            pixels = data[pos : pos + nbytes]
            pos += nbytes
            self.bitmaps[line_id] = (w, h, pixels)

        if pos != len(data):
            raise ValueError(f"Trailing bytes in atlas: parsed {pos} of {len(data)}")

        for line_id, info in self.meta.items():
            if line_id not in self.bitmaps:
                raise KeyError(f"Line id missing from atlas.bin: {line_id}")
            bw, bh, _ = self.bitmaps[line_id]
            if bw != info["width"] or bh != info["height"]:
                raise ValueError(
                    f"Dimension mismatch for {line_id}: "
                    f"atlas=({bw}, {bh}), json=({info['width']}, {info['height']})"
                )

    def size(self, line_id: str) -> tuple[int, int]:
        w, h, _ = self.bitmaps[line_id]
        return w, h

    def font_size(self, line_id: str) -> int:
        return int(self.meta[line_id]["size"])

    def draw(
        self,
        canvas: Canvas,
        line_id: str,
        x: int,
        y: int,
        color: tuple[int, int, int],
    ) -> None:
        w, h, pixels = self.bitmaps[line_id]
        canvas.blit_alpha(x, y, w, h, pixels, color)


def panel_art_height(panel: dict[str, object]) -> int:
    return int(round(int(panel["h"]) * 0.7))


def draw_header_frame(canvas: Canvas) -> None:
    hx, hy, hw, hh = HEADER_RECT
    canvas.fill_rect(hx, hy, hw, hh, COLOR_WHITE)
    canvas.stroke_rect(hx, hy, hw, hh, COLOR_BLACK, width=HEADER_BORDER)


def draw_header_text(canvas: Canvas, atlas: TextAtlas) -> None:
    hx, hy, hw, _hh = HEADER_RECT
    title_x = hx + TEXT_PAD_X
    title_y = hy + 12
    _, title_h = atlas.size("title")
    atlas.draw(canvas, "title", title_x, title_y, COLOR_BLACK)

    date_w, _ = atlas.size("date")
    date_x = hx + hw - TEXT_PAD_X - date_w
    date_y = title_y
    atlas.draw(canvas, "date", date_x, date_y, COLOR_BLACK)

    subtitle_y = title_y + title_h + 9
    atlas.draw(canvas, "subtitle", title_x, subtitle_y, COLOR_BLACK)


def draw_ukraine_art(
    canvas: Canvas, px: int, py: int, pw: int, art_h: int
) -> None:
    """Draw the Ukraine panel artwork (night sky, city silhouette, moon/stars, missile trails)."""
    art_bottom = py + art_h

    # 1. Sky (#1B1E33) is already filled across the art area by draw_panel_frame.

    # 2. City silhouette (#2E3352): varying-height rectangles flush along bottom edge.
    buildings = (
        (0, 44, 78),
        (44, 34, 112),
        (78, 42, 66),
        (120, 48, 94),
        (168, 30, 56),
        (198, 44, 116),
        (242, 38, 82),
        (280, 50, 106),
        (330, 32, 64),
        (362, 46, 118),
        (408, 36, 74),
        (444, 42, 98),
        (486, 36, 60),
        (522, 38, 86),
    )
    for rx, bw, bh in buildings:
        canvas.fill_rect(px + rx, art_bottom - bh, bw, bh, COLOR_UKR_CITY)

    # 3. Moon (circle) and small cross stars (#FFC400) in upper-right, clear of top-left red tag.
    canvas.fill_circle(px + 488, py + 60, 24, COLOR_YELLOW)
    stars = (
        (416, 40, 5),
        (444, 106, 4),
        (524, 114, 5),
        (384, 80, 4),
    )
    for rx, ry, arm in stars:
        sx = px + rx
        sy = py + ry
        canvas.fill_rect(sx - arm, sy - 1, arm * 2, 2, COLOR_YELLOW)
        canvas.fill_rect(sx - 1, sy - arm, 2, arm * 2, COLOR_YELLOW)

    # 4. Two slender red (#C8102E) triangles angling downward as missile trails toward the city.
    trails = (
        (px + 84, py + 70, px + 224, py + 196, 10.0),
        (px + 188, py + 30, px + 368, py + 196, 11.0),
    )
    for tx, ty, hx, hy, half_base in trails:
        dx = hx - tx
        dy = hy - ty
        length = math.hypot(dx, dy)
        nx = -dy / length
        ny = dx / length
        bx0 = tx + nx * half_base
        by0 = ty + ny * half_base
        bx1 = tx - nx * half_base
        by1 = ty - ny * half_base
        canvas.fill_triangle(bx0, by0, bx1, by1, float(hx), float(hy), COLOR_RED)


def draw_f1_art(
    canvas: Canvas, px: int, py: int, pw: int, art_h: int
) -> None:
    """Draw the F1 panel artwork (sky, asphalt band, F1 car, checkered flag)."""
    art_bottom = py + art_h
    cx = px + pw // 2

    # 1. Sky (#DCE8F8) is already filled across the art area by draw_panel_frame.

    # 2. Asphalt band (#333333) along bottom edge (46px tall).
    asphalt_h = 46
    road_y = art_bottom - asphalt_h
    canvas.fill_rect(px, road_y, pw, asphalt_h, COLOR_DARK_GRAY)

    # 3. F1 car centered on top of the asphalt band (facing right).
    # Rear wing (horizontal wing blade + rear pylon flush with chassis back)
    canvas.fill_rect(px + 60, road_y - 72, 38, 11, COLOR_RED)
    canvas.fill_rect(px + 68, road_y - 61, 10, 23, COLOR_RED)

    # Slender red body rectangle + low airbox/engine cover + tapered nose
    body_x = px + 68
    body_y = road_y - 38
    body_w = 196
    body_h = 24
    canvas.fill_rect(body_x, body_y, body_w, body_h, COLOR_RED)
    canvas.fill_triangle(
        float(px + 96),
        float(body_y),
        float(px + 178),
        float(body_y - 20),
        float(px + 198),
        float(body_y),
        COLOR_RED,
    )
    nose_x = body_x + body_w
    nose_len = 66
    nose_tip_h = 7
    canvas.fill_rect(nose_x, body_y + body_h - nose_tip_h, nose_len, nose_tip_h, COLOR_RED)
    canvas.fill_triangle(
        float(nose_x),
        float(body_y),
        float(nose_x),
        float(body_y + body_h - nose_tip_h),
        float(nose_x + nose_len),
        float(body_y + body_h - nose_tip_h),
        COLOR_RED,
    )

    # Two black circular wheels resting flush on the asphalt band
    wheel_r = 24
    wheel_cy = road_y - wheel_r
    canvas.fill_circle(px + 116, wheel_cy, wheel_r, COLOR_BLACK)
    canvas.fill_circle(px + 272, wheel_cy, wheel_r, COLOR_BLACK)

    # 4. Black-and-white checkered flag in the upper sky, clear of the top-left red tag.
    cols = 10
    rows = 4
    cell = 18
    flag_w = cols * cell
    flag_h = rows * cell
    flag_x = cx - flag_w // 2
    flag_y = py + 58
    for r in range(rows):
        for c in range(cols):
            color = COLOR_BLACK if (r + c) % 2 == 0 else COLOR_WHITE
            canvas.fill_rect(flag_x + c * cell, flag_y + r * cell, cell, cell, color)
    canvas.stroke_rect(flag_x, flag_y, flag_w, flag_h, COLOR_BLACK, width=1.0)


def draw_usa_art(
    canvas: Canvas, atlas: TextAtlas, px: int, py: int, pw: int, art_h: int
) -> None:
    """Draw the USA execution panel artwork (scales of justice + red EXECUTED stamp)."""
    cx = px + pw // 2

    # 1. Red (#C8102E) stamp-style bordered box with "EXECUTED" at the top, clear of the 1 USA tag.
    stamp_w, stamp_h = atlas.size("stamp")
    pad_x = 16
    pad_y = 9
    box_w = stamp_w + pad_x * 2
    box_h = stamp_h + pad_y * 2
    box_x = cx - box_w // 2
    box_y = py + 44
    canvas.stroke_rect(box_x, box_y, box_w, box_h, COLOR_RED, width=3.0)
    atlas.draw(canvas, "stamp", box_x + pad_x, box_y + pad_y, COLOR_RED)

    # 2. Centered scales of justice (#111111): vertical pillar + base, top crossbar, 2 hanging triangular pans.
    pillar_w = 8
    pillar_top = py + 100
    pillar_bottom = py + 240
    canvas.fill_rect(cx - pillar_w // 2, pillar_top, pillar_w, pillar_bottom - pillar_top, COLOR_BLACK)

    base_w = 88
    base_h = 10
    canvas.fill_rect(cx - base_w // 2, py + 236, base_w, base_h, COLOR_BLACK)

    beam_w = 176
    beam_h = 8
    beam_y = py + 112
    canvas.fill_rect(cx - beam_w // 2, beam_y, beam_w, beam_h, COLOR_BLACK)

    pan_y = py + 186
    pan_half_w = 34
    pan_depth = 24
    attach_y = beam_y + beam_h
    for side in (-1, 1):
        hx = cx + side * 84
        # Thin suspension cords from beam end to pan corners
        canvas.draw_line(hx, attach_y, hx - pan_half_w + 2, pan_y, COLOR_BLACK, width=2)
        canvas.draw_line(hx, attach_y, hx + pan_half_w - 2, pan_y, COLOR_BLACK, width=2)
        # Inverted triangular pan
        canvas.fill_triangle(
            float(hx - pan_half_w),
            float(pan_y),
            float(hx + pan_half_w),
            float(pan_y),
            float(hx),
            float(pan_y + pan_depth),
            COLOR_BLACK,
        )


def draw_uk_art(
    canvas: Canvas, atlas: TextAtlas, px: int, py: int, pw: int, art_h: int
) -> None:
    """Draw the UK AI march panel artwork (3 protesters, poles, placards, AI sign)."""
    art_bottom = py + art_h
    cx = px + pw // 2

    # Three protesters along the bottom edge with raised placards; center placard holds "AI".
    # (center_x, body_w, body_h, head_r, sign_w, sign_h, sign_y, has_ai_text)
    protesters = (
        (px + 60, 52, 66, 14, 72, 44, py + 74, False),
        (cx, 54, 72, 15, 80, 48, py + 54, True),
        (px + 248, 52, 66, 14, 72, 44, py + 74, False),
    )
    pole_w = 5
    for mx, body_w, body_h, head_r, sign_w, sign_h, sign_y, has_ai_text in protesters:
        body_y = art_bottom - body_h
        head_cy = body_y - head_r - 3

        # Pole connecting placard bottom to protester's right shoulder (cleanly clear of head and outer edge)
        pole_x = mx + head_r + 4
        pole_top = sign_y + sign_h
        canvas.fill_rect(pole_x, pole_top, pole_w, (body_y + 4) - pole_top, COLOR_DARK_GRAY)

        # Human silhouette (#333333): circular head + rectangular body flush at art_bottom
        canvas.fill_rect(mx - body_w // 2, body_y, body_w, body_h, COLOR_DARK_GRAY)
        canvas.fill_circle(mx, head_cy, head_r, COLOR_DARK_GRAY)

        # Placard: white rectangle with solid black border
        sign_x = mx - sign_w // 2
        canvas.fill_rect(sign_x, sign_y, sign_w, sign_h, COLOR_WHITE)
        canvas.stroke_rect(sign_x, sign_y, sign_w, sign_h, COLOR_BLACK, width=2.0)

        if has_ai_text:
            ai_w, ai_h = atlas.size("ai_sign")
            ai_x = sign_x + (sign_w - ai_w) // 2
            ai_y = sign_y + (sign_h - ai_h) // 2
            atlas.draw(canvas, "ai_sign", ai_x, ai_y, COLOR_BLACK)


def draw_pakistan_art(
    canvas: Canvas, atlas: TextAtlas, px: int, py: int, pw: int, art_h: int
) -> None:
    """Draw the Pakistan mine siege panel artwork (brown mountain, mine entrance, 8 KILLED tag)."""
    art_bottom = py + art_h
    cx = px + pw // 2

    # 1. Large brown (#8A6A45) mountain triangle in the center back, flush with art_bottom.
    canvas.fill_triangle(
        float(px + 18),
        float(art_bottom),
        float(cx),
        float(py + 48),
        float(px + pw - 18),
        float(art_bottom),
        COLOR_BROWN,
    )

    # 2. Mine entrance at the foot of the mountain: solid black rectangle flush with art_bottom.
    ent_w = 60
    ent_h = 76
    ent_x = cx - ent_w // 2
    ent_y = art_bottom - ent_h
    canvas.fill_rect(ent_x, ent_y, ent_w, ent_h, COLOR_BLACK)

    # 3. Red (#C8102E) tag beside the mine entrance with white "8 KILLED" text.
    tag_w, tag_h = atlas.size("mine_tag")
    pad_x = 8
    pad_y = 6
    box_w = tag_w + pad_x * 2
    box_h = tag_h + pad_y * 2
    box_x = ent_x + ent_w + 14
    box_y = py + 214
    canvas.fill_rect(box_x, box_y, box_w, box_h, COLOR_RED)
    atlas.draw(canvas, "mine_tag", box_x + pad_x, box_y + pad_y, COLOR_WHITE)


def draw_panel_art(
    canvas: Canvas,
    atlas: TextAtlas,
    panel: dict[str, object],
    px: int,
    py: int,
    pw: int,
    art_h: int,
) -> None:
    """Draw artwork clipped strictly to the panel's top-70% art area."""
    key = str(panel["key"])
    canvas.set_clip(px, py, pw, art_h)
    try:
        if key == "ukraine":
            draw_ukraine_art(canvas, px, py, pw, art_h)
        elif key == "f1":
            draw_f1_art(canvas, px, py, pw, art_h)
        elif key == "usa":
            draw_usa_art(canvas, atlas, px, py, pw, art_h)
        elif key == "uk":
            draw_uk_art(canvas, atlas, px, py, pw, art_h)
        elif key == "pakistan":
            draw_pakistan_art(canvas, atlas, px, py, pw, art_h)
    finally:
        canvas.clear_clip()


def draw_panel_frame(canvas: Canvas, atlas: TextAtlas, panel: dict[str, object]) -> None:
    px = int(panel["x"])
    py = int(panel["y"])
    pw = int(panel["w"])
    ph = int(panel["h"])
    art_h = panel_art_height(panel)
    art_bg = panel["art_bg"]

    # White panel base, top 70% art area fill, panel artwork, 1px black divider, 1.5px black border
    canvas.fill_rect(px, py, pw, ph, COLOR_WHITE)
    canvas.fill_rect(px, py, pw, art_h, art_bg)
    draw_panel_art(canvas, atlas, panel, px, py, pw, art_h)
    canvas.draw_line(px, py + art_h, px + pw - 1, py + art_h, COLOR_BLACK, width=1)
    canvas.stroke_rect(px, py, pw, ph, COLOR_BLACK, width=PANEL_BORDER)


def draw_panel_tag_and_text(
    canvas: Canvas, atlas: TextAtlas, panel: dict[str, object]
) -> None:
    px = int(panel["x"])
    py = int(panel["y"])
    pw = int(panel["w"])
    art_h = panel_art_height(panel)

    # Top-left red tag box with white label
    tag_id = str(panel["tag"])
    tag_w, tag_h = atlas.size(tag_id)
    box_x = px + TAG_INSET_X
    box_y = py + TAG_INSET_Y
    box_w = tag_w + TAG_PAD_X * 2
    box_h = tag_h + TAG_PAD_Y * 2
    canvas.fill_rect(box_x, box_y, box_w, box_h, COLOR_RED)
    atlas.draw(canvas, tag_id, box_x + TAG_PAD_X, box_y + TAG_PAD_Y, COLOR_WHITE)

    # Text area (below the 1px divider line)
    text_top = py + art_h + 1
    y_cursor = text_top + int(panel["text_top_pad"])

    headlines: list[str] = panel["headlines"]
    headline_center = bool(panel["headline_center"])
    h_step = int(round(atlas.font_size(headlines[0]) * 1.2))
    h_cap_h = int(panel["headline_cap_h"])

    for idx, hid in enumerate(headlines):
        lw, _ = atlas.size(hid)
        if headline_center:
            lx = px + (pw - lw) // 2
        else:
            lx = px + TEXT_PAD_X
        ly = y_cursor + idx * h_step
        atlas.draw(canvas, hid, lx, ly, COLOR_BLACK)

    last_headline_top = y_cursor + (len(headlines) - 1) * h_step
    body_start_y = last_headline_top + h_cap_h + int(panel["headline_body_gap"])

    bodies: list[str] = panel["bodies"]
    b_step = int(round(atlas.font_size(bodies[0]) * 1.2))
    for idx, bid in enumerate(bodies):
        lx = px + TEXT_PAD_X
        ly = body_start_y + idx * b_step
        atlas.draw(canvas, bid, lx, ly, COLOR_DARK_GRAY)


def draw_footer_frame(canvas: Canvas) -> None:
    canvas.draw_line(MARGIN, FOOTER_RULE_Y, WIDTH - MARGIN - 1, FOOTER_RULE_Y, COLOR_DARK_GRAY, width=1)


def draw_footer_text(canvas: Canvas, atlas: TextAtlas) -> None:
    atlas.draw(canvas, "footer", MARGIN, FOOTER_TEXT_Y, COLOR_DARK_GRAY)


def render_image(fonts_dir: str) -> bytes:
    atlas = TextAtlas(fonts_dir)
    canvas = Canvas(WIDTH, HEIGHT, bg=COLOR_BG)

    # Drawing order: background -> header -> lead -> right -> bottom 3 -> footer -> text last
    draw_header_frame(canvas)
    for panel in PANELS:
        draw_panel_frame(canvas, atlas, panel)
    draw_footer_frame(canvas)

    # Text & tags pass
    draw_header_text(canvas, atlas)
    for panel in PANELS:
        draw_panel_tag_and_text(canvas, atlas, panel)
    draw_footer_text(canvas, atlas)

    return canvas.to_png_bytes()


def write_output(png_bytes: bytes) -> str:
    """Write entry.png to OUTPUT_DIR, /output, or ./output without failing on unwritable /output."""
    candidates: list[tuple[str, bool]] = []
    env_dir = os.environ.get("OUTPUT_DIR", "").strip()
    if env_dir:
        candidates.append((env_dir, True))

    # On POSIX, try /output (creating it if permitted).
    # On Windows, avoid creating a stray C:\output unless it already exists.
    if os.name != "nt":
        candidates.append(("/output", True))
    elif os.path.isdir("/output"):
        candidates.append(("/output", False))

    candidates.append((os.path.join(os.getcwd(), "output"), True))

    last_err: OSError | None = None
    for directory, allow_mkdir in candidates:
        try:
            if allow_mkdir:
                os.makedirs(directory, exist_ok=True)
            out_path = os.path.join(directory, "entry.png")
            with open(out_path, "wb") as f:
                f.write(png_bytes)
            return out_path
        except OSError as exc:
            last_err = exc
            continue

    raise RuntimeError(f"Failed to write entry.png to any candidate directory: {last_err}")


def main() -> int:
    root_dir = os.path.dirname(os.path.abspath(__file__))
    fonts_dir = os.path.join(root_dir, "fonts")
    png_bytes = render_image(fonts_dir)
    out_path = write_output(png_bytes)
    print(f"Wrote {out_path} ({len(png_bytes)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
