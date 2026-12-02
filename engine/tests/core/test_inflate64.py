"""Deflate64, which libjxl's Windows builds come packed in (mado/core/inflate64.py): Deflate's
streams read the same, and Deflate64's own long lengths and far distances, written bit by bit."""

import zlib

import numpy as np
import pytest

from mado.core.inflate64 import Inflate64Error, inflate64


class _Writer:
    """Bits written the lowest first, as Deflate packs them; Huffman codes their highest first."""

    def __init__(self) -> None:
        self.bits: list[int] = []

    def value(self, value: int, count: int) -> None:
        self.bits.extend((value >> at) & 1 for at in range(count))

    def code(self, code: int, count: int) -> None:
        self.bits.extend((code >> at) & 1 for at in reversed(range(count)))

    def literal(self, byte: int) -> None:  # the fixed code's literals
        if byte < 144:
            self.code(0b00110000 + byte, 8)
        else:
            self.code(0b110010000 + byte - 144, 9)

    def length(self, symbol: int) -> None:  # 256 to 287
        if symbol < 280:
            self.code(symbol - 256, 7)
        else:
            self.code(0b11000000 + symbol - 280, 8)

    def done(self) -> bytes:
        padded = self.bits + [0] * (-len(self.bits) % 8)
        return bytes(
            sum(bit << at for at, bit in enumerate(padded[start : start + 8]))
            for start in range(0, len(padded), 8)
        )


def _words(seed: int, count: int) -> bytes:
    """Made-up text of short words in a random order: Deflate finds short repeats in it, never
    one as long as 258 bytes (where Deflate and Deflate64 part)."""
    picks = np.random.default_rng(seed).integers(0, 10, count)
    words = ["sky", "hill", "sun", "lake", "boat", "pier", "tide", "dusk", "sail", "reed"]
    return " ".join(words[int(each)] for each in picks.tolist()).encode()


def test_deflates_streams_read_the_same() -> None:
    for level in (1, 6, 9):
        data = _words(level, 20_000) + bytes(range(256))
        packer = zlib.compressobj(level, zlib.DEFLATED, -15)
        packed = packer.compress(data) + packer.flush()
        assert inflate64(packed, len(data)) == data


def test_stored_blocks_read_as_they_are() -> None:
    data = np.random.default_rng(3).integers(0, 256, 70_000, dtype=np.uint8).tobytes()
    packer = zlib.compressobj(0, zlib.DEFLATED, -15)
    packed = packer.compress(data) + packer.flush()
    assert inflate64(packed) == data


def test_deflate64s_long_lengths_and_far_distances() -> None:
    writer = _Writer()
    writer.value(1, 1)  # the last block
    writer.value(1, 2)  # fixed codes
    for byte in b"abc":
        writer.literal(byte)
    writer.length(285)  # Deflate64: 3 more than its 16 extra bits
    writer.value(297, 16)  # 300 bytes
    writer.code(2, 5)  # distance 3
    far = np.random.default_rng(5).integers(0, 256, 33_000, dtype=np.uint8).tobytes()
    for byte in far:
        writer.literal(byte)
    writer.length(264)  # 10 bytes
    writer.code(30, 5)  # Deflate64's: from 32,769
    writer.value(33_303 - 32_769, 14)  # back to the start of what was written
    writer.length(256)
    expected = b"abc" + (b"abc" * 100) + far
    expected += expected[len(expected) - 33_303 : len(expected) - 33_303 + 10]

    assert inflate64(writer.done(), len(expected)) == expected


def test_what_isnt_deflate64_is_refused() -> None:
    packer = zlib.compressobj(6, zlib.DEFLATED, -15)
    data = _words(1, 5000)
    packed = packer.compress(data) + packer.flush()
    with pytest.raises(Inflate64Error):
        inflate64(packed[: len(packed) // 2], len(data))  # cut short
    with pytest.raises(Inflate64Error):
        inflate64(packed, len(data) + 1)  # less than the zip says
    with pytest.raises(Inflate64Error):
        inflate64(bytes([0b111]))  # a block of a kind there isn't


def test_a_stored_block_after_a_compressed_one() -> None:
    noise = np.random.default_rng(9).integers(0, 256, 40_000, dtype=np.uint8).tobytes()
    for count in range(1000, 1600, 37):  # where a block ends in its last byte varies
        first, then = _words(count, count), _words(count + 1, count)  # no long match between
        for flush in (zlib.Z_SYNC_FLUSH, zlib.Z_FULL_FLUSH):
            packer = zlib.compressobj(6, zlib.DEFLATED, -15)
            packed = packer.compress(first) + packer.flush(flush)  # an empty stored block
            packed += packer.compress(then) + packer.flush()
            assert inflate64(packed, len(first) + len(then)) == first + then
        packer = zlib.compressobj(6, zlib.DEFLATED, -15)
        packed = packer.compress(first + noise) + packer.flush()  # noise is stored as it is
        assert inflate64(packed, len(first) + len(noise)) == first + noise
