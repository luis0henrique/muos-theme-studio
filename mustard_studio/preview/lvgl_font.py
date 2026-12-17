"""Decoder for LVGL binary fonts (``.bin``) as used by MustardOS themes.

Port of LVGL 8 ``src/font/lv_font_loader.c`` and the bitmap decompressor in
``src/font/lv_font_fmt_txt.c`` (vendored in the MustardOS frontend).  The
result is pure Python data: per-glyph metrics plus an 8-bit alpha bitmap.
"""
from __future__ import annotations

import bisect
import struct
from dataclasses import dataclass, field


class LvglFontError(Exception):
    pass


@dataclass
class Glyph:
    adv_w: int          # advance in 1/16 px units
    ofs_x: int
    ofs_y: int
    box_w: int
    box_h: int
    bitmap_index: int


@dataclass
class Cmap:
    range_start: int
    range_length: int
    glyph_id_start: int
    type: int
    unicode_list: list[int] = field(default_factory=list)
    glyph_id_ofs_list: list[int] = field(default_factory=list)


class _BitReader:
    """MSB-first bit iterator matching LVGL's read_bits()."""

    def __init__(self, data: bytes, pos: int):
        self.data, self.pos, self.bit_pos, self.byte = data, pos, -1, 0

    def read(self, n: int) -> int:
        value = 0
        while n:
            n -= 1
            self.byte = (self.byte << 1) & 0xFF
            self.bit_pos -= 1
            if self.bit_pos < 0:
                self.bit_pos = 7
                self.byte = self.data[self.pos]
                self.pos += 1
            bit = 1 if self.byte & 0x80 else 0
            value |= bit << n
        return value

    def read_signed(self, n: int) -> int:
        v = self.read(n)
        if n and v & (1 << (n - 1)):
            v -= 1 << n
        return v


class LvglFont:
    def __init__(self, data: bytes):
        self.data = data
        self._parse()
        self._alpha_cache: dict[int, bytes | None] = {}

    # ---------------------------------------------------------------- loading
    def _label(self, start: int, label: bytes) -> int:
        length, tag = struct.unpack_from("<I4s", self.data, start)
        if tag != label:
            raise LvglFontError(f"Expected '{label.decode()}' table at {start}")
        return length

    def _parse(self) -> None:
        d = self.data
        if len(d) < 8:
            raise LvglFontError("File too small")
        header_len = self._label(0, b"head")
        (self.version, self.tables_count, self.font_size, self.ascent, self.descent, self.typo_ascent,
         self.typo_descent, self.typo_line_gap, self.min_y, self.max_y, self.default_advance_width,
         self.kerning_scale, self.index_to_loc_format, self.glyph_id_format, self.advance_width_format,
         self.bpp, self.xy_bits, self.wh_bits, self.advance_width_bits, self.compression_id,
         self.subpixels_mode, _pad, self.underline_position, self.underline_thickness) = \
            struct.unpack_from("<IHHHhHhHhhHHBBBBBBBBBBhH", d, 8)
        self.base_line = -self.descent
        self.line_height = self.ascent - self.descent
        # cmaps
        cmaps_start = header_len
        cmaps_len = self._label(cmaps_start, b"cmap")
        (count,) = struct.unpack_from("<I", d, cmaps_start + 8)
        self.cmaps: list[Cmap] = []
        pos = cmaps_start + 12
        for _ in range(count):
            (data_offset, range_start, range_length, gid_start, entries, fmt, _p) = \
                struct.unpack_from("<IIHHHBB", d, pos)
            pos += 16
            cm = Cmap(range_start, range_length, gid_start, fmt)
            p2 = cmaps_start + data_offset
            if fmt == 0:      # FORMAT0_FULL
                cm.glyph_id_ofs_list = list(d[p2:p2 + entries])
            elif fmt in (1, 3):  # SPARSE_FULL / SPARSE_TINY
                cm.unicode_list = list(struct.unpack_from(f"<{entries}H", d, p2))
                if fmt == 1:
                    cm.glyph_id_ofs_list = list(struct.unpack_from(f"<{entries}H", d, p2 + 2 * entries))
            elif fmt != 2:
                raise LvglFontError(f"Unknown cmap format {fmt}")
            self.cmaps.append(cm)
        # loca
        loca_start = cmaps_start + cmaps_len
        loca_len = self._label(loca_start, b"loca")
        (loca_count,) = struct.unpack_from("<I", d, loca_start + 8)
        if self.index_to_loc_format == 0:
            offsets = list(struct.unpack_from(f"<{loca_count}H", d, loca_start + 12))
        elif self.index_to_loc_format == 1:
            offsets = list(struct.unpack_from(f"<{loca_count}I", d, loca_start + 12))
        else:
            raise LvglFontError("Unknown index_to_loc_format")
        # glyf
        glyf_start = loca_start + loca_len
        glyf_len = self._label(glyf_start, b"glyf")
        self.glyphs: list[Glyph] = []
        bitmap = bytearray()
        nbits = self.advance_width_bits + 2 * self.xy_bits + 2 * self.wh_bits
        for i in range(loca_count):
            it = _BitReader(d, glyf_start + offsets[i])
            adv = self.default_advance_width if self.advance_width_bits == 0 else it.read(self.advance_width_bits)
            if self.advance_width_format == 0:
                adv *= 16
            ofs_x = it.read_signed(self.xy_bits)
            ofs_y = it.read_signed(self.xy_bits)
            box_w = it.read(self.wh_bits)
            box_h = it.read(self.wh_bits)
            nxt = offsets[i + 1] if i < loca_count - 1 else glyf_len
            bmp_size = nxt - offsets[i] - nbits // 8
            if i == 0:
                adv = ofs_x = ofs_y = box_w = box_h = 0
            g = Glyph(adv, ofs_x, ofs_y, box_w, box_h, len(bitmap))
            if i > 0 and box_w * box_h:
                if nbits % 8 == 0:
                    start = glyf_start + offsets[i] + nbits // 8
                    bitmap += d[start:start + bmp_size]
                elif bmp_size > 0:
                    # the bitmap starts k bits into a byte: shift the whole run left by k in one go
                    # (same result as reading it bit by bit, which took most of the open time)
                    k = nbits % 8
                    start = glyf_start + offsets[i] + nbits // 8
                    n = int.from_bytes(d[start:start + bmp_size], "big") << k
                    bitmap += (n & ((1 << (8 * bmp_size)) - 1)).to_bytes(bmp_size, "big")
                else:
                    chunk = bytearray(it.read(8) for _ in range(bmp_size - 1))
                    last = it.read(8 - nbits % 8) << (nbits % 8)
                    chunk.append(last & 0xFF)
                    bitmap += chunk
            self.glyphs.append(g)
        self.bitmap = bytes(bitmap)
        self.kern = None  # kerning ignored (documented); LVGL themes rarely use it
        self._kern_start = glyf_start + glyf_len

    # ---------------------------------------------------------------- lookups
    def glyph_id(self, cp: int) -> int:
        if cp == 0:
            return 0
        for cm in self.cmaps:
            rcp = cp - cm.range_start
            if rcp < 0 or rcp > cm.range_length:
                continue
            if cm.type == 2:
                return cm.glyph_id_start + rcp
            if cm.type == 0:
                if rcp < len(cm.glyph_id_ofs_list):
                    return cm.glyph_id_start + cm.glyph_id_ofs_list[rcp]
                continue
            i = bisect.bisect_left(cm.unicode_list, rcp)
            if i < len(cm.unicode_list) and cm.unicode_list[i] == rcp:
                if cm.type == 3:
                    return cm.glyph_id_start + i
                return cm.glyph_id_start + cm.glyph_id_ofs_list[i]
        return 0

    def advance(self, cp: int) -> int:
        tab = cp == 9
        gid = self.glyph_id(32 if tab else cp)
        if not gid:
            return 0
        adv = self.glyphs[gid].adv_w * (2 if tab else 1)
        return (adv + 8) >> 4

    def text_width(self, text: str, letter_space: int = 0) -> int:
        w = 0
        for ch in text:
            w += self.advance(ord(ch)) + letter_space
        return max(0, w - letter_space) if text else 0

    def glyph(self, cp: int) -> Glyph | None:
        gid = self.glyph_id(cp)
        return self.glyphs[gid] if gid else None

    def alpha_bitmap(self, cp: int) -> tuple[Glyph, bytes] | None:
        """Return the glyph and an 8-bit alpha buffer of box_w*box_h bytes."""
        gid = self.glyph_id(cp)
        if not gid:
            return None
        g = self.glyphs[gid]
        if gid in self._alpha_cache:
            buf = self._alpha_cache[gid]
            return (g, buf) if buf is not None else None
        if g.box_w * g.box_h == 0:
            self._alpha_cache[gid] = None
            return None
        n = g.box_w * g.box_h
        src = self.bitmap[g.bitmap_index:]
        if self.compression_id == 0:
            values = _unpack_bits(src, n, self.bpp)
            bpp = self.bpp
        else:
            values = _decompress(src, g.box_w, g.box_h, self.bpp, prefilter=self.compression_id == 1)
            bpp = 4 if self.bpp == 3 else self.bpp
            if self.bpp == 3:
                values = [_BPP3_TO_4[v] for v in values]
        maxv = (1 << bpp) - 1
        buf = bytes((v * 255) // maxv for v in values)
        self._alpha_cache[gid] = buf
        return g, buf


_BPP3_TO_4 = [0, 2, 4, 6, 9, 11, 13, 15]


def _unpack_bits(src: bytes, n: int, bpp: int) -> list[int]:
    out = []
    bit = 0
    mask = (1 << bpp) - 1
    for _ in range(n):
        byte_pos, off = divmod(bit, 8)
        if off + bpp <= 8:
            v = (src[byte_pos] >> (8 - off - bpp)) & mask
        else:
            v16 = (src[byte_pos] << 8) | (src[byte_pos + 1] if byte_pos + 1 < len(src) else 0)
            v = (v16 >> (16 - off - bpp)) & mask
        out.append(v)
        bit += bpp
    return out


def _get_bits(src: bytes, bit_pos: int, length: int) -> int:
    byte_pos, off = divmod(bit_pos, 8)
    mask = (1 << length) - 1
    if off + length >= 8:
        b1 = src[byte_pos + 1] if byte_pos + 1 < len(src) else 0
        v16 = (src[byte_pos] << 8) + b1
        return (v16 >> (16 - off - length)) & mask
    return (src[byte_pos] >> (8 - off - length)) & mask


def _decompress(src: bytes, w: int, h: int, bpp: int, prefilter: bool) -> list[int]:
    """LVGL RLE decompression (rle_next) with optional XOR line prefilter."""
    state = {"rdp": 0, "prev": 0, "cnt": 0, "st": 0}  # st: 0 single, 1 repeat, 2 counter

    def nxt() -> int:
        ret = 0
        if state["st"] == 0:
            ret = _get_bits(src, state["rdp"], bpp)
            if state["rdp"] != 0 and state["prev"] == ret:
                state["cnt"] = 0
                state["st"] = 1
            state["prev"] = ret
            state["rdp"] += bpp
        elif state["st"] == 1:
            v = _get_bits(src, state["rdp"], 1)
            state["cnt"] += 1
            state["rdp"] += 1
            if v == 1:
                ret = state["prev"]
                if state["cnt"] == 11:
                    state["cnt"] = _get_bits(src, state["rdp"], 6)
                    state["rdp"] += 6
                    if state["cnt"] != 0:
                        state["st"] = 2
                    else:
                        ret = _get_bits(src, state["rdp"], bpp)
                        state["prev"] = ret
                        state["rdp"] += bpp
                        state["st"] = 0
            else:
                ret = _get_bits(src, state["rdp"], bpp)
                state["prev"] = ret
                state["rdp"] += bpp
                state["st"] = 0
        else:
            ret = state["prev"]
            state["cnt"] -= 1
            if state["cnt"] == 0:
                ret = _get_bits(src, state["rdp"], bpp)
                state["prev"] = ret
                state["rdp"] += bpp
                state["st"] = 0
        return ret

    out: list[int] = []
    line1 = [nxt() for _ in range(w)]
    out.extend(line1)
    for _ in range(1, h):
        line2 = [nxt() for _ in range(w)]
        if prefilter:
            line1 = [a ^ b for a, b in zip(line2, line1)]
        else:
            line1 = line2
        out.extend(line1)
    return out
