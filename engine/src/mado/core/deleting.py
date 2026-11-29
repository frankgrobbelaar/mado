"""Deleting pictures (docs/stack/deleting.md): which files go together when the owner deletes
pictures, and checking a picture just before it goes. Pure: mado/deleting.py reads the library
and its folders, and moves the files into quarantine.

- A picture goes with the files a camera or an app left beside it under its name (sidecars:
  XMP, AAE, a Live Photo's MOV, PP3, DOP), found as renaming finds them (mado/core/renaming.py):
  one named after its whole name goes with it; one named after the name before the extension goes
  only when every picture of that name goes, as it belongs to all of them.
- A camera's RAW and its JPEG of one moment are two pictures, as the Library shows them: deleting
  one asks about the other, and only what was asked for goes unless the owner says both.
- Pictures that go together (a RAW and its JPEG both asked for) go as one, all or none, and come
  back as one.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from mado.core.renaming import Shot, Sidecar, units


@dataclass(frozen=True)
class Going:
    """Pictures that go together, the RAW first, with the files beside them that go with them,
    each named with the picture whose line of History it goes in."""

    shots: tuple[Shot, ...]
    sidecars: tuple[Sidecar, ...] = ()

    @property
    def name(self) -> str:
        return self.shots[0].name

    @property
    def pictures(self) -> int:
        return len(self.shots)


@dataclass(frozen=True)
class Choice:
    """What deleting the pictures asked for takes from one folder: those alone, or with the
    pictures of the same moment beside them (a camera's RAW and its JPEG), which `partners`
    names."""

    alone: tuple[Going, ...]
    together: tuple[Going, ...]
    partners: tuple[Shot, ...]


def going(shots: Sequence[Shot], names: Collection[str], asked: Collection[int]) -> Choice:
    """What deleting the pictures `asked` for (by number) takes from a folder, given the
    library's pictures there (`shots`) and every file there now (`names`)."""
    wanted = set(asked)
    alone: list[Going] = []
    together: list[Going] = []
    partners: list[Shot] = []
    for unit in units(shots, names):
        mine = tuple(shot for shot in unit.shots if shot.id in wanted)
        if not mine:
            continue
        together.append(Going(unit.shots, unit.sidecars))
        if len(mine) == len(unit.shots):
            alone.append(Going(unit.shots, unit.sidecars))
            continue
        ids = {shot.id for shot in mine}
        # A file named after one picture's whole name is that picture's; one named after the
        # name they share stays with the picture that stays.
        own = tuple(each for each in unit.sidecars if each.whole and each.shot in ids)
        alone.append(Going(mine, own))
        partners.extend(shot for shot in unit.shots if shot.id not in ids)
    return Choice(tuple(alone), tuple(together), tuple(partners))


@dataclass(frozen=True)
class Now:
    """A picture (or a file beside it) just before it goes, beside what the owner was shown."""

    connected: bool = True  # its drive is connected
    recorded: bool = True  # the library has it where it was shown, not deleted since
    there: bool = True  # its file is there
    same: bool = True  # its size and time are as shown
    queued: bool = False  # it's waiting in the queue to be made
    in_use: bool = False  # it's open in another app


def problem(name: str, now: Now, *, drive: str) -> str | None:
    """Why a picture (or a file beside it) can't go now, in a sentence saying what Mado did;
    None when it can."""
    if not now.connected:
        return f"{name} is on {drive}, which isn't connected, so Mado left it as it is."
    if not now.recorded:
        return f"{name} was moved, renamed or deleted since you chose it, so Mado left it as it is."
    if not now.there:
        return f"{name} isn't there any more: it was moved, renamed or deleted since you chose it."
    if not now.same:
        return (
            f"{name} changed since you chose to delete it, so Mado left it as it is. Look at it "
            "again, then delete it if you still want to."
        )
    if now.queued:
        return (
            f"{name} is waiting in the queue, so Mado left it as it is: delete it once it's made, "
            "or take it out of the queue first."
        )
    if now.in_use:
        return (
            f"{name} is open in another app, so Mado left it as it is. Close it there, then "
            "delete it again."
        )
    return None


def with_partners(said: str, others: Sequence[str]) -> str:
    """A unit's problem, said of one of its files, with the rest of it, which stays too."""
    if not others:
        return said
    if len(others) == 1:
        return f"{said} {others[0]} stayed too: they go together."
    rest = ", ".join(others[:-1])
    return f"{said} {rest} and {others[-1]} stayed too: they go together."
