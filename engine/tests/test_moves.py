"""Renaming files as one: never over another file, and all of them or none."""

from pathlib import Path

import pytest

from mado.moves import MovesError, denied, in_use, rename_together, taken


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
