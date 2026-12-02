"""Deflate64, the zip method (9) Windows' own zip folders and 7-Zip write for big files, which
Python's zipfile can't read: libjxl's Windows builds come in it (docs/stack/jpegxl.md). Pure:
compressed bytes in, the file's bytes out.

Deflate64 is Deflate with a 64 KB window: length code 285 takes 16 extra bits from a base of 3
(Deflate's is a plain 258), and distance codes 30 and 31 reach back 32,769 to 65,536 bytes. A
Huffman code is looked up 9 bits at a time, and a longer one a bit at a time by its canonical
counts. Written from the format's description (RFC 1951, and PKWARE's note on Deflate64).
"""

from collections.abc import Sequence

_LENGTH_BASE = (
    3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115,
    131, 163, 195, 227, 3,
)  # fmt: skip
_LENGTH_EXTRA = (
    0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 16,
)  # fmt: skip
_DISTANCE_BASE = (
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537,
    2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577, 32769, 49153,
)  # fmt: skip
_DISTANCE_EXTRA = (
    0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12,
    13, 13, 14, 14,
)  # fmt: skip
_ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)
_FAST = 9  # bits looked up at once
_LONG = -1  # a code longer than _FAST bits: decoded bit by bit


class Inflate64Error(ValueError):
    """Bytes that aren't Deflate64, or are cut short."""


class _Code:
    """A canonical Huffman code: a table of its codes up to _FAST bits long (each entry the
    symbol and its length, or _LONG), and the counts and symbols for the longer ones."""

    def __init__(self, lengths: Sequence[int]) -> None:
        counts = [0] * 16
        for length in lengths:
            counts[length] += 1
        counts[0] = 0
        left = 1
        for length in range(1, 16):
            left = (left << 1) - counts[length]
            if left < 0:
                raise Inflate64Error("A Huffman code with more codes than its lengths allow.")
        offsets = [0] * 16
        for length in range(1, 15):
            offsets[length + 1] = offsets[length] + counts[length]
        symbols = [0] * len(lengths)
        for symbol, length in enumerate(lengths):
            if length:
                symbols[offsets[length]] = symbol
                offsets[length] += 1
        self.counts = counts
        self.symbols = symbols
        table: list[tuple[int, int]] = [(_LONG, 0)] * (1 << _FAST)
        code = 0
        at = 0
        for length in range(1, 16):
            for _ in range(counts[length]):
                if length <= _FAST:
                    reversed_ = int(f"{code:0{length}b}"[::-1], 2)
                    entry = (symbols[at], length)
                    for high in range(0, 1 << _FAST, 1 << length):
                        table[reversed_ | high] = entry
                code += 1
                at += 1
            code <<= 1
        self.table = table


class _Bits:
    """The compressed bytes, read a bit at a time, the lowest first."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.at = 0
        self.buffer = 0
        self.count = 0

    def need(self, count: int) -> None:
        data = self.data
        while self.count < count:
            if self.at < len(data):
                self.buffer |= data[self.at] << self.count
                self.at += 1
            elif self.count == 0 or count > self.count + 32:
                raise Inflate64Error("The compressed file is cut short.")
            else:  # nothing more to read: past the end reads as nought, checked by its use
                self.at += 1
                if self.at > len(data) + 8:
                    raise Inflate64Error("The compressed file is cut short.")
            self.count += 8

    def take(self, count: int) -> int:
        if count == 0:
            return 0
        self.need(count)
        value = self.buffer & ((1 << count) - 1)
        self.buffer >>= count
        self.count -= count
        return value

    def symbol(self, code: _Code) -> int:
        self.need(16)
        found, length = code.table[self.buffer & ((1 << _FAST) - 1)]
        if found != _LONG:
            self.buffer >>= length
            self.count -= length
            return found
        value = 0
        first = 0
        index = 0
        for length in range(1, 16):
            value |= self.buffer & 1
            self.buffer >>= 1
            self.count -= 1
            count = code.counts[length]
            if value - first < count:
                return code.symbols[index + value - first]
            index += count
            first = (first + count) << 1
            value <<= 1
        raise Inflate64Error("A Huffman code that isn't in its table.")


_FIXED_LITERALS = _Code([8] * 144 + [9] * 112 + [7] * 24 + [8] * 8)
_FIXED_DISTANCES = _Code([5] * 32)


def inflate64(data: bytes, size: int | None = None) -> bytes:
    """The bytes a Deflate64 stream holds; `size`, when given, is what the zip says they come
    to (more is refused, as is a stream cut short)."""
    bits = _Bits(data)
    out = bytearray()
    while True:
        last = bits.take(1)
        kind = bits.take(2)
        if kind == 0:
            _stored(bits, out)
        elif kind == 1:
            _block(bits, out, _FIXED_LITERALS, _FIXED_DISTANCES, size)
        elif kind == 2:
            literals, distances = _dynamic(bits)
            _block(bits, out, literals, distances, size)
        else:
            raise Inflate64Error("A block of a kind Deflate64 doesn't have.")
        if size is not None and len(out) > size:
            raise Inflate64Error("The compressed file holds more than the zip says.")
        if last:
            break
    if size is not None and len(out) != size:
        raise Inflate64Error("The compressed file holds less than the zip says.")
    return bytes(out)


def _stored(bits: _Bits, out: bytearray) -> None:
    # To the next whole byte: the bits left of the one begun go, and the whole bytes read ahead
    # (a Huffman code is looked up 16 bits at a time) are read again from where they were.
    bits.count -= bits.count % 8
    at = bits.at - bits.count // 8
    bits.buffer = 0
    bits.count = 0
    data = bits.data
    if at + 4 > len(data):
        raise Inflate64Error("The compressed file is cut short.")
    length = data[at] | data[at + 1] << 8
    if length ^ 0xFFFF != (data[at + 2] | data[at + 3] << 8):
        raise Inflate64Error("A stored block whose length doesn't check.")
    at += 4
    if at + length > len(data):
        raise Inflate64Error("The compressed file is cut short.")
    out += data[at : at + length]
    bits.at = at + length


def _dynamic(bits: _Bits) -> tuple[_Code, _Code]:
    literal_count = bits.take(5) + 257
    distance_count = bits.take(5) + 1
    code_count = bits.take(4) + 4
    if literal_count > 286:
        raise Inflate64Error("A block with more literal codes than Deflate64 has.")
    lengths = [0] * 19
    for index in range(code_count):
        lengths[_ORDER[index]] = bits.take(3)
    lengths_code = _Code(lengths)
    wanted = literal_count + distance_count
    both: list[int] = []
    while len(both) < wanted:
        symbol = bits.symbol(lengths_code)
        if symbol < 16:
            both.append(symbol)
            continue
        if symbol == 16:
            if not both:
                raise Inflate64Error("A repeat with nothing before it.")
            both += [both[-1]] * (3 + bits.take(2))
        elif symbol == 17:
            both += [0] * (3 + bits.take(3))
        else:
            both += [0] * (11 + bits.take(7))
    if len(both) > wanted:
        raise Inflate64Error("Code lengths that run past their count.")
    if both[256] == 0:
        raise Inflate64Error("A block with no code for its end.")
    return _Code(both[:literal_count]), _Code(both[literal_count:])


def _block(
    bits: _Bits, out: bytearray, literals: _Code, distances: _Code, size: int | None
) -> None:
    limit = size if size is not None else -1
    while True:
        symbol = bits.symbol(literals)
        if symbol < 256:
            out.append(symbol)
            continue
        if symbol == 256:
            return
        symbol -= 257
        if symbol >= 29:
            raise Inflate64Error("A length code Deflate64 doesn't have.")
        length = _LENGTH_BASE[symbol] + bits.take(_LENGTH_EXTRA[symbol])
        code = bits.symbol(distances)
        distance = _DISTANCE_BASE[code] + bits.take(_DISTANCE_EXTRA[code])
        if distance > len(out):
            raise Inflate64Error("A copy from before the file's start.")
        start = len(out) - distance
        if length <= distance:
            out += out[start : start + length]
        else:  # the copy overlaps what it makes: its pattern repeats
            pattern = out[start:]
            out += (pattern * (length // distance + 1))[:length]
        if 0 <= limit < len(out):
            raise Inflate64Error("The compressed file holds more than the zip says.")
