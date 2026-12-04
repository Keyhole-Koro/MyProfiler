"""Pictures of the screen: the PNGs myemu writes, cut down and kept small.

myemu writes 8-bit RGB PNGs with each row unfiltered and the data stored, not
compressed (MyEmulator src/machine/png.rs), so a screen is 9 MB. `crop` reads
one, and `write` writes a part of it with every row filtered against the row
above and deflated, which is a few dozen kilobytes for a window.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class Picture:
    width: int
    height: int
    rows: list[bytes]  # RGB, 3 bytes a pixel


def read(path: Path) -> Picture:
    """An 8-bit RGB PNG whose rows are unfiltered, as myemu writes them, or
    filtered against the row above, as `encode` writes them."""
    data = Path(path).read_bytes()
    if not data.startswith(SIGNATURE):
        raise ValueError(f"{path}: not a PNG")
    position = len(SIGNATURE)
    header = None
    compressed = bytearray()
    while position < len(data):
        length, kind = struct.unpack(">I4s", data[position:position + 8])
        body = data[position + 8:position + 8 + length]
        position += 12 + length
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            compressed += body
        elif kind == b"IEND":
            break
    if header is None:
        raise ValueError(f"{path}: no IHDR")
    width, height, depth, color, _, _, interlace = header
    if (depth, color, interlace) != (8, 2, 0):
        raise ValueError(f"{path}: only 8-bit RGB without interlacing is read")
    raw = zlib.decompress(bytes(compressed))
    stride = width * 3 + 1
    rows = []
    previous = bytes(width * 3)
    for y in range(height):
        row = raw[y * stride:(y + 1) * stride]
        if row[0] == 0:
            pixels = bytes(row[1:])
        elif row[0] == 2:
            pixels = bytes((a + b) & 0xFF for a, b in zip(row[1:], previous))
        else:
            raise ValueError(f"{path}: row {y} uses filter {row[0]}")
        rows.append(pixels)
        previous = pixels
    return Picture(width, height, rows)


def crop(picture: Picture, x: int, y: int, width: int, height: int) -> Picture:
    """The rectangle at (x, y), cut at the picture's edges."""
    left, right = max(0, x), min(picture.width, x + width)
    top, bottom = max(0, y), min(picture.height, y + height)
    rows = [row[left * 3:right * 3] for row in picture.rows[top:bottom]]
    return Picture(max(0, right - left), max(0, bottom - top), rows)


def encode(picture: Picture) -> bytes:
    """A PNG of `picture`, each row filtered against the one above (Up)."""
    raw = bytearray()
    previous = bytes(picture.width * 3)
    for row in picture.rows:
        raw.append(2)
        raw += bytes((a - b) & 0xFF for a, b in zip(row, previous))
        previous = row

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", picture.width, picture.height, 8, 2, 0, 0, 0)
    return (SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


def write(picture: Picture, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encode(picture))
