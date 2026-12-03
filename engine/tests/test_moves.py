"""Renaming files as one: never over another file, and all of them or none. And whether another
app is writing to a file."""

import ctypes
import sys
from pathlib import Path
from typing import Any

import pytest

from mado.moves import MovesError, being_written, denied, in_use, rename_together, taken


def _files(folder: Path, *names: str) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    made = [folder / name for name in names]
    for each in made:
        each.write_text(each.name, encoding="utf-8")
    return made


def test_files_are_renamed_together(tmp_path: Path):
    raw, xmp = _files(tmp_path, "IMG_4821.CR3", "IMG_4821.xmp")

    rename_together([(raw, tmp_path / "2026-11-14 18.42.07.cr3"), (xmp, tmp_path / "x.xmp")])

    assert sorted(each.name for each in tmp_path.iterdir()) == ["2026-11-14 18.42.07.cr3", "x.xmp"]
    assert (tmp_path / "2026-11-14 18.42.07.cr3").read_text(encoding="utf-8") == "IMG_4821.CR3"


def test_a_file_is_never_renamed_over_another_and_those_renamed_before_it_go_back(tmp_path: Path):
    raw, xmp, theirs = _files(tmp_path, "IMG_4821.CR3", "IMG_4821.xmp", "x.xmp")

    with pytest.raises(MovesError) as caught:
        rename_together([(raw, tmp_path / "x.cr3"), (xmp, theirs)])

    assert caught.value.back
    assert taken(caught.value.error)
    assert caught.value.source == xmp
    assert sorted(each.name for each in tmp_path.iterdir()) == [
        "IMG_4821.CR3",
        "IMG_4821.xmp",
        "x.xmp",
    ]
    assert theirs.read_text(encoding="utf-8") == "x.xmp"  # never written over


def test_a_file_open_in_another_app_isnt_renamed(tmp_path: Path):
    (picture,) = _files(tmp_path, "IMG_4821.JPG")

    with picture.open("rb"), pytest.raises(MovesError) as caught:
        rename_together([(picture, tmp_path / "2026-11-14 18.42.07.jpg")])

    assert in_use(caught.value.error)
    assert not denied(caught.value.error)
    assert picture.is_file()


def test_putting_back_tries_every_file_though_one_wont_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    first, second, third, theirs = _files(tmp_path, "a.jpg", "b.jpg", "c.jpg", "taken.jpg")
    real = Path.rename

    def rename(self: Path, target: Path) -> Path:
        if self.name == "b2.jpg":
            raise PermissionError(13, "The process cannot access the file")
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(MovesError) as caught:
        rename_together(
            [(first, tmp_path / "a2.jpg"), (second, tmp_path / "b2.jpg"), (third, theirs)]
        )

    assert not caught.value.back
    assert first.is_file()  # put back, though the one after it wouldn't go


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own rules for sharing a file")
def test_a_file_open_to_write_is_being_written_and_one_open_to_rename_isnt(tmp_path: Path):
    (picture,) = _files(tmp_path, "IMG_4821.JPG")
    assert not being_written(picture)

    with picture.open("ab"):  # a copier's or an editor's own handle, writing
        assert being_written(picture)

    # An app putting its new file in this one's place (File Explorer, an editor saving) holds it
    # open to rename or delete it, not to write: Mado's asking lets it, so it never stops a save.
    kernel: Any = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    delete, share_all, open_existing = 0x10000, 0x7, 3
    handle = kernel.CreateFileW(str(picture), delete, share_all, None, open_existing, 0, None)
    assert handle not in (None, ctypes.c_void_p(-1).value), ctypes.get_last_error()
    try:
        assert not being_written(picture)
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))
