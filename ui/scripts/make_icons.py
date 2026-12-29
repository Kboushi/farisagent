#!/usr/bin/env python3
"""Generate PWA icons for FarisAgent UI with no external dependencies."""
import struct
import zlib
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parents[1] / "src" / "faris_ui" / "static" / "icons"

TOP = (12, 140, 255)
BOTTOM = (0, 88, 201)
SS = 4


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def write_png(path: Path, size: int, rows: list) -> None:
    raw = b"".join(b"\x00" + bytes(row) for row in rows)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, 9))
        + _chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def render(size: int, maskable: bool) -> list:
    glyph_h = 0.42 * size if maskable else 0.50 * size
    glyph_w = 0.72 * glyph_h
    stroke = 0.22 * glyph_h
    x0 = (size - glyph_w) / 2.0
    y0 = (size - glyph_h) / 2.0
    bars = [
        (x0, y0, glyph_w, stroke),
        (x0, y0, stroke, glyph_h),
        (x0, y0 + (glyph_h - stroke) / 2.0, glyph_w * 0.78, stroke),
    ]

    radius = 0.0 if maskable else 0.225 * size

    def inside_rounded(px: float, py: float) -> bool:
        if px < 0 or py < 0 or px >= size or py >= size:
            return False
        if radius <= 0:
            return True
        cx = min(max(px, radius), size - radius)
        cy = min(max(py, radius), size - radius)
        return (px - cx) ** 2 + (py - cy) ** 2 <= radius * radius

    def in_glyph(px: float, py: float) -> bool:
        for bx, by, bw, bh in bars:
            if bx <= px < bx + bw and by <= py < by + bh:
                return True
        return False

    rows = []
    step = 1.0 / SS
    for y in range(size):
        row = bytearray()
        for x in range(size):
            r_sum = g_sum = b_sum = a_sum = 0.0
            for sy in range(SS):
                py = y + (sy + 0.5) * step
                t = py / size
                bg_r = TOP[0] + (BOTTOM[0] - TOP[0]) * t
                bg_g = TOP[1] + (BOTTOM[1] - TOP[1]) * t
                bg_b = TOP[2] + (BOTTOM[2] - TOP[2]) * t
                for sx in range(SS):
                    px = x + (sx + 0.5) * step
                    if not inside_rounded(px, py):
                        continue
                    if in_glyph(px, py):
                        r, g, b = 255.0, 255.0, 255.0
                    else:
                        r, g, b = bg_r, bg_g, bg_b
                    r_sum += r
                    g_sum += g
                    b_sum += b
                    a_sum += 255.0
            total = SS * SS
            if a_sum == 0:
                row.extend((0, 0, 0, 0))
            else:
                coverage = a_sum / (total * 255.0)
                alpha = int(round(coverage * 255))
                row.extend((
                    int(round(r_sum / total / coverage)),
                    int(round(g_sum / total / coverage)),
                    int(round(b_sum / total / coverage)),
                    alpha,
                ))
        rows.append(row)
    return rows


def main() -> None:
    targets = [
        ("icon-512.png", 512, False),
        ("icon-192.png", 192, False),
        ("icon-maskable-512.png", 512, True),
        ("apple-touch-icon.png", 180, True),
    ]
    for name, size, maskable in targets:
        path = OUT_DIR / name
        write_png(path, size, render(size, maskable))
        print(f"wrote {path} ({path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
