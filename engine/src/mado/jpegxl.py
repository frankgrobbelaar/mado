"""libjxl, JPEG XL's own library, which Mado downloads the first time the owner shrinks pictures
exactly (downloads.json; docs/stack/jpegxl.md), used through its DLL with ctypes: a JPEG made
into a JPEG XL that keeps every bit of it, and the very JPEG rebuilt from one, byte for byte.

Mado reads a JPEG XL by rebuilding the JPEG inside it, which Pillow then reads as any JPEG: its
pixels, EXIF and colour profile are the JPEG's own (mado/pictures.py). A JPEG XL made another way
(no JPEG inside) isn't one Mado reads.

Its DLL rather than its programs (cjxl, djxl): those take a file's name in the PC's old code page,
so a picture in a folder named in Japanese wouldn't open, and each picture would start a process.
Everything stays in memory: nothing is written anywhere but where the caller writes it.
"""

import ctypes
import io
import logging
import os
import sys
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Generator
from contextlib import contextmanager
from ctypes import POINTER, c_int, c_size_t, c_ubyte, c_uint32, c_void_p
from pathlib import Path
from typing import IO, Any, BinaryIO

from PIL import Image, JpegImagePlugin

log = logging.getLogger(__name__)

DLL = "jxl.dll"
THREADS = "jxl_threads.dll"
EFFORT = 7  # libjxl's own default: measured in docs/stack/jpegxl.md

# decode.h's JxlDecoderStatus and events, encode.h's JxlEncoderStatus and settings (0.13).
_DEC_SUCCESS, _DEC_ERROR, _DEC_NEED_MORE_INPUT = 0, 1, 2
_DEC_NEED_IMAGE_OUT_BUFFER, _DEC_JPEG_NEED_MORE_OUTPUT = 5, 6
_DEC_FULL_IMAGE, _DEC_JPEG_RECONSTRUCTION = 0x1000, 0x2000
_ENC_SUCCESS, _ENC_ERROR, _ENC_NEED_MORE_OUTPUT = 0, 1, 2
_ENC_EFFORT = 0
_ENC_ERRORS = {
    2: "there wasn't memory enough",
    3: "it holds parts a JPEG XL can't keep exactly",
    4: "it isn't a JPEG libjxl can read",
    0x80: "it's made in a way libjxl doesn't take (arithmetic coding, or its colours as CMYK)",
}
_DLL_FOLDERS: list[object] = []  # the bundle's own folder, kept added for the engine's life
_SIGNATURES = (b"\xff\x0a", b"\x00\x00\x00\x0cJXL \r\n\x87\n")  # a bare codestream, a container


class JpegXLError(Exception):
    """A JPEG libjxl couldn't make into a JPEG XL, or a JPEG XL it couldn't read, and why."""


class JpegXLBrokenError(Exception):
    """The libjxl Mado found won't load: it's fetched again."""


def is_jpegxl(prefix: bytes) -> bool:
    """Whether a file's first bytes are a JPEG XL's."""
    return prefix.startswith(_SIGNATURES)


class JpegXL:
    """One loaded libjxl, shared by every thread: each picture gets an encoder or decoder of its
    own, and a pool of threads of its own."""

    def __init__(self, folder: Path) -> None:
        if getattr(sys, "frozen", False):  # its C++ runtime is the engine's own, in its bundle
            bundle: Any = getattr(sys, "_MEIPASS", None)
            if isinstance(bundle, str) and not _DLL_FOLDERS:
                _DLL_FOLDERS.append(os.add_dll_directory(bundle))
        try:
            self._dll: Any = ctypes.CDLL(str(folder / DLL))
            self._threads: Any = ctypes.CDLL(str(folder / THREADS))
        except OSError as error:
            raise JpegXLBrokenError(
                f"Mado's JPEG XL library wouldn't load ({error}). Mado fetches it again."
            ) from None
        self._declare()
        number = int(self._dll.JxlDecoderVersion())
        self.version = f"{number // 1_000_000}.{number // 1000 % 1000}.{number % 1000}"
        self._runner = ctypes.cast(self._threads.JxlThreadParallelRunner, c_void_p)
        self._workers = max(
            1, min(int(self._threads.JxlThreadParallelRunnerDefaultNumWorkerThreads()), 6)
        )

    def _declare(self) -> None:
        dll, threads = self._dll, self._threads
        dll.JxlDecoderVersion.restype = c_uint32
        dll.JxlDecoderCreate.restype = c_void_p
        dll.JxlDecoderCreate.argtypes = [c_void_p]
        dll.JxlDecoderDestroy.argtypes = [c_void_p]
        dll.JxlDecoderSubscribeEvents.argtypes = [c_void_p, c_int]
        dll.JxlDecoderSetInput.argtypes = [c_void_p, c_void_p, c_size_t]
        dll.JxlDecoderCloseInput.argtypes = [c_void_p]
        dll.JxlDecoderProcessInput.argtypes = [c_void_p]
        dll.JxlDecoderProcessInput.restype = c_int
        dll.JxlDecoderSetJPEGBuffer.argtypes = [c_void_p, c_void_p, c_size_t]
        dll.JxlDecoderReleaseJPEGBuffer.argtypes = [c_void_p]
        dll.JxlDecoderReleaseJPEGBuffer.restype = c_size_t
        dll.JxlEncoderCreate.restype = c_void_p
        dll.JxlEncoderCreate.argtypes = [c_void_p]
        dll.JxlEncoderDestroy.argtypes = [c_void_p]
        dll.JxlEncoderSetParallelRunner.argtypes = [c_void_p, c_void_p, c_void_p]
        dll.JxlEncoderUseContainer.argtypes = [c_void_p, c_int]
        dll.JxlEncoderStoreJPEGMetadata.argtypes = [c_void_p, c_int]
        dll.JxlEncoderFrameSettingsCreate.restype = c_void_p
        dll.JxlEncoderFrameSettingsCreate.argtypes = [c_void_p, c_void_p]
        dll.JxlEncoderFrameSettingsSetOption.argtypes = [c_void_p, c_int, ctypes.c_int64]
        dll.JxlEncoderAddJPEGFrame.argtypes = [c_void_p, c_void_p, c_size_t]
        dll.JxlEncoderAddJPEGFrame.restype = c_int
        dll.JxlEncoderCloseInput.argtypes = [c_void_p]
        dll.JxlEncoderProcessOutput.argtypes = [
            c_void_p,
            POINTER(POINTER(c_ubyte)),
            POINTER(c_size_t),
        ]
        dll.JxlEncoderProcessOutput.restype = c_int
        dll.JxlEncoderGetError.argtypes = [c_void_p]
        dll.JxlEncoderGetError.restype = c_int
        threads.JxlThreadParallelRunnerCreate.restype = c_void_p
        threads.JxlThreadParallelRunnerCreate.argtypes = [c_void_p, c_size_t]
        threads.JxlThreadParallelRunnerDestroy.argtypes = [c_void_p]
        threads.JxlThreadParallelRunnerDefaultNumWorkerThreads.restype = c_size_t

    def from_jpeg(self, jpeg: bytes, *, effort: int = EFFORT) -> bytes:
        """A JPEG made into a JPEG XL that keeps every bit of it, so the very JPEG can be rebuilt
        from it. Raises JpegXLError, saying why, for a JPEG libjxl can't keep exactly."""
        dll = self._dll
        encoder = dll.JxlEncoderCreate(None)
        runner = self._threads.JxlThreadParallelRunnerCreate(None, self._workers)
        try:
            dll.JxlEncoderSetParallelRunner(encoder, self._runner, runner)
            dll.JxlEncoderUseContainer(encoder, 1)
            dll.JxlEncoderStoreJPEGMetadata(encoder, 1)
            settings = dll.JxlEncoderFrameSettingsCreate(encoder, None)
            dll.JxlEncoderFrameSettingsSetOption(settings, _ENC_EFFORT, effort)
            source = ctypes.create_string_buffer(jpeg, len(jpeg))
            if dll.JxlEncoderAddJPEGFrame(settings, source, len(jpeg)) != _ENC_SUCCESS:
                raise JpegXLError(self._encoder_error(encoder))
            dll.JxlEncoderCloseInput(encoder)
            size = max(1 << 16, len(jpeg))
            out = (c_ubyte * size)()
            written = 0
            while True:
                at = ctypes.cast(ctypes.byref(out, written), POINTER(c_ubyte))
                room = c_size_t(size - written)
                status = dll.JxlEncoderProcessOutput(encoder, ctypes.byref(at), ctypes.byref(room))
                written = size - room.value
                if status == _ENC_SUCCESS:
                    return bytes(out[:written])
                if status != _ENC_NEED_MORE_OUTPUT:
                    raise JpegXLError(self._encoder_error(encoder))
                bigger = (c_ubyte * (size * 2))()
                ctypes.memmove(bigger, out, written)
                out, size = bigger, size * 2
        finally:
            self._threads.JxlThreadParallelRunnerDestroy(runner)
            dll.JxlEncoderDestroy(encoder)

    def to_jpeg(self, data: bytes) -> bytes | None:
        """The JPEG a JPEG XL keeps, rebuilt byte for byte; None when it keeps none (made from
        pixels, not from a JPEG). Raises JpegXLError for a JPEG XL that's damaged or cut short."""
        dll = self._dll
        decoder = dll.JxlDecoderCreate(None)
        try:
            dll.JxlDecoderSubscribeEvents(decoder, _DEC_JPEG_RECONSTRUCTION | _DEC_FULL_IMAGE)
            source = ctypes.create_string_buffer(data, len(data))
            dll.JxlDecoderSetInput(decoder, source, len(data))
            dll.JxlDecoderCloseInput(decoder)
            size = max(1 << 16, len(data) * 2)
            out = (c_ubyte * size)()
            written = 0
            rebuilding = False
            while True:
                status = dll.JxlDecoderProcessInput(decoder)
                if status == _DEC_JPEG_RECONSTRUCTION:
                    rebuilding = True
                    dll.JxlDecoderSetJPEGBuffer(decoder, out, size)
                elif status == _DEC_JPEG_NEED_MORE_OUTPUT:
                    written = size - dll.JxlDecoderReleaseJPEGBuffer(decoder)
                    bigger = (c_ubyte * (size * 2))()
                    ctypes.memmove(bigger, out, written)
                    out, size = bigger, size * 2
                    dll.JxlDecoderSetJPEGBuffer(decoder, ctypes.byref(out, written), size - written)
                elif status == _DEC_FULL_IMAGE:
                    if not rebuilding:
                        return None
                    written = size - dll.JxlDecoderReleaseJPEGBuffer(decoder)
                    return bytes(out[:written])
                elif status == _DEC_NEED_IMAGE_OUT_BUFFER:
                    return None  # no JPEG inside: its pixels alone
                elif status == _DEC_SUCCESS:
                    return None
                elif status == _DEC_NEED_MORE_INPUT:
                    raise JpegXLError("the file is cut short")
                else:
                    raise JpegXLError("the file is damaged")
        finally:
            dll.JxlDecoderDestroy(decoder)

    def _encoder_error(self, encoder: int) -> str:
        code = int(self._dll.JxlEncoderGetError(encoder))
        return _ENC_ERRORS.get(code, "libjxl couldn't make it")


class NeedsJpegXLError(OSError):
    """A JPEG XL can't be read, or a JPEG made into one, till Mado's JPEG XL library is there:
    it's on its way. An OSError, so whatever opens a picture and catches a file it can't read
    takes it as one (mado/pictures.py says it in these words)."""

    def __init__(self) -> None:
        super().__init__(
            "Mado is getting its JPEG XL library, a small download it fetches the first time it "
            "needs it. The picture opens once it's here."
        )


class Tools:
    """libjxl as the engine has it: loaded once it's downloaded, fetched the first time it's
    needed. While it isn't there, asking for it starts the download (again after a minute when
    the last try failed) and raises NeedsJpegXLError."""

    def __init__(
        self,
        folder: Callable[[], Path | None],
        fetch: Callable[[], None] = lambda: None,
        broken: Callable[[], None] = lambda: None,
        *,
        retry_after: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._folder = folder
        self._fetch = fetch
        self._broken = broken
        self._retry_after = retry_after
        self._clock = clock
        self._lock = threading.Lock()
        self._loaded: tuple[Path, JpegXL] | None = None
        self._asked_at: float | None = None

    def library(self) -> JpegXL:
        """The loaded libjxl. Raises NeedsJpegXLError while it isn't there, starting to fetch it,
        or when the one there won't load, which goes back to be fetched again."""
        folder = self._folder()
        if folder is None or not (folder / DLL).is_file():
            self._ask()
            raise NeedsJpegXLError
        with self._lock:
            if self._loaded is not None and self._loaded[0] == folder:
                return self._loaded[1]
            try:
                loaded = JpegXL(folder)
            except JpegXLBrokenError:
                log.exception("Mado's JPEG XL library won't do, so it's to be fetched again")
            else:
                self._loaded = (folder, loaded)
                return loaded
        self._broken()
        self._ask()
        raise NeedsJpegXLError

    def ready(self) -> bool:
        """Whether libjxl is there, without asking for it."""
        folder = self._folder()
        return folder is not None and (folder / DLL).is_file()

    def ask(self) -> None:
        """Asks for libjxl while it isn't there, as shrinking exactly would."""
        if not self.ready():
            self._ask()

    def _ask(self) -> None:
        now = self._clock()
        with self._lock:
            if self._asked_at is not None and now - self._asked_at < self._retry_after:
                return
            self._asked_at = now
        try:
            self._fetch()
        except Exception:  # fetching is the tools' business: what waits for it says so
            log.exception("Mado couldn't start fetching its JPEG XL library")


# Reading a JPEG XL anywhere a picture is opened: Pillow is taught the format, its picture the JPEG
# inside it, rebuilt, so the scan, the copies, every tool and Save read it as they read a JPEG.

FORMAT = "JPEG XL"
_KEPT_BYTES = 96 << 20  # rebuilt JPEGs kept for the reads that follow: facts, gain map, copies
_installed: list[Tools] = []


class _Rebuilt:
    """The JPEGs rebuilt last, by the file's path, size and time, so reading one picture's facts,
    its gain map and its copies one after another rebuilds it once."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._kept: OrderedDict[tuple[str, int, int], bytes] = OrderedDict()

    def get(self, key: tuple[str, int, int]) -> bytes | None:
        with self._lock:
            found = self._kept.get(key)
            if found is not None:
                self._kept.move_to_end(key)
            return found

    def keep(self, key: tuple[str, int, int], jpeg: bytes) -> None:
        with self._lock:
            self._kept[key] = jpeg
            while (
                sum(len(each) for each in self._kept.values()) > _KEPT_BYTES and len(self._kept) > 1
            ):
                self._kept.popitem(last=False)


_REBUILT = _Rebuilt()


def install(tools: Tools) -> None:
    """Mado's JPEG XL library, for every picture opened from now on (the engine's, as it
    starts; a test's own)."""
    _installed[:] = [tools]


class NotFromJpegError(OSError):
    """A JPEG XL made from pixels, with no JPEG inside: not one Mado reads."""

    def __init__(self) -> None:
        super().__init__(
            "It's a JPEG XL made another way than from a JPEG, which Mado doesn't read: Mado "
            "reads the JPEG XL files it makes from JPEGs."
        )


def jpeg_of(path: Path) -> bytes:
    """The JPEG a JPEG XL keeps, rebuilt byte for byte. Raises NeedsJpegXLError while Mado's
    library isn't there, NotFromJpegError for one with no JPEG inside, and OSError for one that
    won't read."""
    stat = path.stat()
    key = (str(path).casefold(), stat.st_size, stat.st_mtime_ns)
    if (found := _REBUILT.get(key)) is not None:
        return found
    jpeg = _rebuilt(path.read_bytes())
    _REBUILT.keep(key, jpeg)
    return jpeg


def _rebuilt(data: bytes) -> bytes:
    if not _installed:
        raise NeedsJpegXLError
    try:
        jpeg = _installed[0].library().to_jpeg(data)
    except JpegXLError as error:
        raise OSError(f"The JPEG XL is damaged or was only half copied: {error}") from None
    if jpeg is None:
        raise NotFromJpegError
    return jpeg


@contextmanager
def opened(path: Path) -> Generator[BinaryIO]:
    """A picture's file to read its bytes from: a JPEG XL's the JPEG inside it, rebuilt."""
    with path.open("rb") as file:
        if not is_jpegxl(file.read(12)):
            file.seek(0)
            yield file
            return
    yield io.BytesIO(jpeg_of(path))


class JpegXLImageFile(JpegImagePlugin.JpegImageFile):
    """A JPEG XL as Pillow opens it: the JPEG inside it, every bit as it was."""

    format = "JXL"
    format_description = "JPEG XL (a JPEG kept exactly)"


def _open(fp: IO[bytes], filename: str | bytes) -> JpegXLImageFile:
    name = filename.decode() if isinstance(filename, bytes) else filename
    if name:  # Pillow opened the file itself, from its path: it reads it no more
        fp.close()
        jpeg = jpeg_of(Path(name))
    else:
        fp.seek(0)
        jpeg = _rebuilt(fp.read())
    return JpegXLImageFile(io.BytesIO(jpeg))


Image.register_open("JXL", _open, is_jpegxl)
Image.register_extension("JXL", ".jxl")
Image.register_mime("JXL", "image/jxl")
