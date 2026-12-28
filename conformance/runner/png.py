"""Minimal PNG reader for 160x144 acid2 reference images."""

from __future__ import annotations

import struct
import zlib


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _unpack_samples(row: bytes, width: int, bit_depth: int) -> list[int]:
    if bit_depth == 8:
        return list(row[:width])
    mask = (1 << bit_depth) - 1
    samples = []
    bit = 0
    for _ in range(width):
        byte = row[bit // 8]
        shift = 8 - bit_depth - (bit % 8)
        samples.append((byte >> shift) & mask)
        bit += bit_depth
    return samples


def read_png_rgb(path: str) -> bytes:
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a PNG")
    pos = 8
    width = height = bit_depth = color_type = None
    palette = b""
    idat = bytearray()
    while pos < len(data):
        if pos + 12 > len(data):
            raise ValueError(f"{path}: truncated PNG chunk header")
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        if pos + 12 + length > len(data):
            raise ValueError(f"{path}: truncated PNG chunk")
        ctype = data[pos + 4 : pos + 8]
        chunk = data[pos + 8 : pos + 8 + length]
        stored_crc = struct.unpack(">I", data[pos + 8 + length : pos + 12 + length])[0]
        if zlib.crc32(ctype + chunk) & 0xFFFFFFFF != stored_crc:
            raise ValueError(f"{path}: PNG chunk CRC mismatch")
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, comp, filt, inter = struct.unpack(
                ">IIBBBBB", chunk
            )
            if comp != 0 or filt != 0 or inter != 0:
                raise ValueError(f"{path}: unsupported PNG encoding")
            if bit_depth not in (1, 2, 4, 8):
                raise ValueError(f"{path}: unsupported bit depth {bit_depth}")
        elif ctype == b"PLTE":
            palette = chunk
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if width is None or height is None or color_type is None or bit_depth is None:
        raise ValueError(f"{path}: missing IHDR")
    raw = zlib.decompress(bytes(idat))
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    stride = (width * channels * bit_depth + 7) // 8
    bpp = max(1, (channels * bit_depth + 7) // 8)
    rows = []
    prev = bytearray(stride)
    i = 0
    for _ in range(height):
        filter_type = raw[i]
        i += 1
        row = bytearray(raw[i : i + stride])
        i += stride
        if filter_type == 1:
            for x in range(stride):
                left = row[x - bpp] if x >= bpp else 0
                row[x] = (row[x] + left) & 255
        elif filter_type == 2:
            for x in range(stride):
                row[x] = (row[x] + prev[x]) & 255
        elif filter_type == 3:
            for x in range(stride):
                left = row[x - bpp] if x >= bpp else 0
                row[x] = (row[x] + ((left + prev[x]) // 2)) & 255
        elif filter_type == 4:
            for x in range(stride):
                left = row[x - bpp] if x >= bpp else 0
                up = prev[x]
                ul = prev[x - bpp] if x >= bpp else 0
                row[x] = (row[x] + _paeth(left, up, ul)) & 255
        elif filter_type != 0:
            raise ValueError(f"{path}: unknown PNG filter {filter_type}")
        rows.append(row)
        prev = row
    rgb = bytearray()
    scale = 255 // ((1 << bit_depth) - 1) if color_type == 0 and bit_depth < 8 else 1
    for row in rows:
        if color_type == 0:
            for g in _unpack_samples(row, width, bit_depth):
                v = g * scale if bit_depth < 8 else g
                rgb.extend((v, v, v))
        elif color_type == 2:
            rgb.extend(row)
        elif color_type == 3:
            for idx in _unpack_samples(row, width, bit_depth):
                base = idx * 3
                rgb.extend(palette[base : base + 3])
        elif color_type == 4:
            for x in range(0, len(row), 2):
                g = row[x]
                rgb.extend((g, g, g))
        elif color_type == 6:
            for x in range(0, len(row), 4):
                rgb.extend(row[x : x + 3])
        else:
            raise ValueError(f"{path}: unsupported color type {color_type}")
    if width != 160 or height != 144:
        raise ValueError(f"{path}: expected 160x144, got {width}x{height}")
    return bytes(rgb)


def differing_pixels(a: bytes, b: bytes) -> int:
    if len(a) != 160 * 144 * 3 or len(b) != 160 * 144 * 3:
        raise ValueError("framebuffer size mismatch")
    diffs = 0
    for i in range(0, len(a), 3):
        if a[i : i + 3] != b[i : i + 3]:
            diffs += 1
    return diffs
