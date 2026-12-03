"""Writes the .exe icon and Windows version details for build_exe.bat.

Uses the standard library only. The icon is the same drawing as
static/logo.svg (64 x 64 units), rendered with 4 x 4 supersampling.

    python tools/make_build_assets.py OUTPUT_FOLDER
"""

import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from phin import APP_AUTHOR, APP_NAME, APP_VERSION  # noqa: E402

ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
SAMPLES = 4

BLUE = (0x1F, 0x4E, 0x79)
WHITE = (0xFF, 0xFF, 0xFF)
GOLD = (0xF2, 0xA9, 0x00)


def in_rounded_rect(x, y, left, top, right, bottom, radius):
    if not (left <= x <= right and top <= y <= bottom):
        return False
    cx = min(max(x, left + radius), right - radius)
    cy = min(max(y, top + radius), bottom - radius)
    return (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2


def in_triangle(x, y, a, b, c):
    def side(p, q):
        return (x - q[0]) * (p[1] - q[1]) - (p[0] - q[0]) * (y - q[1])
    d1, d2, d3 = side(a, b), side(b, c), side(c, a)
    negative = d1 < 0 or d2 < 0 or d3 < 0
    positive = d1 > 0 or d2 > 0 or d3 > 0
    return not (negative and positive)


def near_segment(x, y, a, b, half_width):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy)))
    px, py = a[0] + t * dx, a[1] + t * dy
    return (x - px) ** 2 + (y - py) ** 2 <= half_width ** 2


def colour_at(x, y):
    """Colour of the logo at (x, y) in 64-unit space, or None if transparent."""
    if not in_rounded_rect(x, y, 0, 0, 64, 64, 14):
        return None
    tick = ((22, 30.5), (29, 37.5), (42, 23.5))
    if near_segment(x, y, tick[0], tick[1], 2.5) or near_segment(x, y, tick[1], tick[2], 2.5):
        return GOLD
    if in_rounded_rect(x, y, 8, 14, 56, 46, 6) or in_triangle(x, y, (20, 45), (30, 45), (20, 54)):
        return WHITE
    return BLUE


def render(size):
    """RGBA rows for one icon size."""
    scale = 64 / size
    rows = []
    for py in range(size):
        row = bytearray()
        for px in range(size):
            r = g = b = hits = 0
            for sy in range(SAMPLES):
                for sx in range(SAMPLES):
                    colour = colour_at((px + (sx + 0.5) / SAMPLES) * scale,
                                       (py + (sy + 0.5) / SAMPLES) * scale)
                    if colour:
                        r, g, b, hits = r + colour[0], g + colour[1], b + colour[2], hits + 1
            if hits:
                row += bytes((r // hits, g // hits, b // hits, 255 * hits // SAMPLES ** 2))
            else:
                row += b"\0\0\0\0"
        rows.append(bytes(row))
    return rows


def png(size):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\0" + row for row in render(size))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def write_icon(path):
    images = [png(size) for size in ICON_SIZES]
    offset = 6 + 16 * len(images)
    header = struct.pack("<HHH", 0, 1, len(images))
    entries = b""
    for size, data in zip(ICON_SIZES, images):
        side = size if size < 256 else 0  # 0 means 256 in the ICO format
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    path.write_bytes(header + entries + b"".join(images))


def write_version_info(path):
    numbers = tuple(int(part) for part in APP_VERSION.split(".")) + (0,)
    numbers = numbers[:4]
    strings = {
        "CompanyName": APP_AUTHOR,
        "FileDescription": APP_NAME,
        "FileVersion": APP_VERSION,
        "InternalName": APP_NAME,
        "LegalCopyright": f"Built by {APP_AUTHOR}",
        "OriginalFilename": f"{APP_NAME}.exe",
        "ProductName": APP_NAME,
        "ProductVersion": APP_VERSION,
        "Comments": f"Author: {APP_AUTHOR}",
    }
    entries = ",\n          ".join(f"StringStruct({key!r}, {value!r})" for key, value in strings.items())
    path.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([
      StringTable('080904b0', [
          {entries}
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [2057, 1200])])
  ]
)
""", encoding="utf-8")


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "build")
    out.mkdir(parents=True, exist_ok=True)
    write_icon(out / "app.ico")
    write_version_info(out / "version_info.txt")
    print(f"Wrote {out / 'app.ico'} and {out / 'version_info.txt'}")


if __name__ == "__main__":
    main()
