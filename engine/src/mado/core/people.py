"""People, the pure half (mado/people.py keeps them; docs/stack/people.md): faces found again in a
changed picture matched to those found before, new faces placed with the people they're like,
who the People page shows, and a person's name in a search.

Grouping on a library of tens of thousands of faces mustn't run people together. Joining a face to
another face whenever two pass SFace's bar (0.363) would: a chain of faces each a little like the
next joins strangers end to end. So a face is compared with each person's middle (their faces'
numbers added up and made one long), never with their faces one by one, and joins the person whose
middle it's likest, from JOIN, a little stricter than SFace's bar as a wrong join costs the owner
more than a face left over (joining two people is one choice; taking faces out is one at a time). A
person's middle is steadier than any face of theirs (a face of theirs is likelier to it than to
another of their faces), and a stranger is far from it, so a big library doesn't blur it. A face
like no one's waits on its own. A person starts only when a new face has SEED faces waiting on
their own, each at least START like it (a star round it, never a chain), each in a picture of its
own; then the faces waiting that are like their middle join them. One person has one face a
picture. New faces join the people already there without grouping anything again: a pass costs
each new face a comparison with every person's middle and every face waiting, so it grows with
the library, never with its square.

What the owner says always wins, and grouping never undoes it: it only places faces that have no
person, never moves a face from one, never joins two people, and never puts a face with a person
the owner said it isn't.
"""

import string
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from mado.core.search import folded

type Matrix = npt.NDArray[np.float32]  # faces' numbers, a row each, made one long

JOIN = 0.45  # a face joins the person whose middle it's this like, at least
START = 0.50  # faces start a person together only each this like the face that starts it
SEED = 3  # faces it takes to start a person
SHOWN = 3  # pictures a person is in before the People page shows them (a named one at once)
MATCH = 0.5  # a face found again in a changed picture overlaps its box before by this, at least
_CHUNK = 256  # new faces compared with those waiting at a time


@dataclass(frozen=True)
class Known:
    """What grouping knows before it places new faces."""

    people: tuple[int, ...]
    sums: Matrix  # each person's faces' numbers added up, a row a person
    pictures: Mapping[int, frozenset[int]]  # the pictures each person has a face in
    loose: tuple[int, ...]  # faces waiting on their own, placed before
    loose_pictures: tuple[int, ...]
    loose_numbers: Matrix
    refused: Mapping[int, frozenset[int]]  # a face, and the people the owner said it isn't
    fresh: frozenset[int] = frozenset()  # people made or changed by the owner: waiting faces
    # are compared with them again


@dataclass(frozen=True)
class New:
    """Faces to place: just read, or taken out of a person by the owner."""

    faces: tuple[int, ...]
    pictures: tuple[int, ...]
    numbers: Matrix


@dataclass(frozen=True)
class Placed:
    """What grouping decided: the faces that join a person (a person started here is -1 for the
    first of `started`, -2 for the second), and the people started, each its faces."""

    joined: dict[int, int]
    started: list[tuple[int, ...]]


def placed(known: Known, new: New) -> Placed:
    """Places new faces: each joins the person whose middle it's likest from JOIN (not one the
    owner said it isn't, nor one already in its picture); waiting faces join the people the owner
    made or changed; a new face left with SEED or more waiting faces each START like it, in
    pictures of their own, starts a person with them; and waiting faces like a new person's middle
    join them."""
    joined: dict[int, int] = {}
    taken: dict[int, set[int]] = {}

    def pictures_of(person: int) -> set[int]:
        if person not in taken:
            taken[person] = set(known.pictures.get(person, frozenset()))
        return taken[person]

    middles = _units(known.sums)
    left: list[int] = []  # new faces no one took
    if known.people and new.faces:
        likeness = new.numbers @ middles.T
        for each in np.argsort(-likeness.max(axis=1), kind="stable"):
            at = int(each)
            face, picture = new.faces[at], new.pictures[at]
            person = _likest(
                likeness[at], known.people, known.refused.get(face), picture, pictures_of
            )
            if person is None:
                left.append(at)
            else:
                joined[face] = person
                pictures_of(person).add(picture)
        left.sort()
    else:
        left = list(range(len(new.faces)))

    # The faces waiting, and the new ones left, as one pool.
    ids = [*known.loose, *(new.faces[at] for at in left)]
    pictures = np.array([*known.loose_pictures, *(new.pictures[at] for at in left)], np.int64)
    numbers = np.concatenate([known.loose_numbers, new.numbers[left]]).astype(np.float32)
    free = np.ones(len(ids), bool)

    if known.fresh and known.loose:
        chosen = [at for at, person in enumerate(known.people) if person in known.fresh]
        if chosen:
            people = tuple(known.people[at] for at in chosen)
            likeness = known.loose_numbers @ middles[chosen].T
            for each in np.argsort(-likeness.max(axis=1), kind="stable"):
                at = int(each)
                face, picture = known.loose[at], int(pictures[at])
                person = _likest(
                    likeness[at], people, known.refused.get(face), picture, pictures_of
                )
                if person is not None:
                    joined[face] = person
                    pictures_of(person).add(picture)
                    free[at] = False

    started: list[list[int]] = []
    starters = list(range(len(known.loose), len(ids)))
    for first in range(0, len(starters), _CHUNK):
        chunk = starters[first : first + _CHUNK]
        likeness = numbers[chunk] @ numbers.T
        for row, at in enumerate(chunk):
            if not free[at]:
                continue
            near = np.nonzero((likeness[row] >= START) & free)[0]
            members = _one_a_picture(at, near, likeness[row], pictures)
            if len(members) >= SEED:
                free[members] = False
                started.append(members)

    if started:
        news = _units(np.stack([numbers[members].sum(axis=0) for members in started]))
        held = [{int(pictures[each]) for each in members} for members in started]
        waiting = np.nonzero(free)[0]
        if waiting.size:
            likeness = numbers[waiting] @ news.T
            for row in np.argsort(-likeness.max(axis=1), kind="stable"):
                at = int(waiting[row])
                for found in np.argsort(-likeness[row], kind="stable"):
                    person = int(found)
                    if likeness[row, person] < JOIN:
                        break
                    if int(pictures[at]) not in held[person]:
                        joined[ids[at]] = -1 - person
                        held[person].add(int(pictures[at]))
                        break
    return Placed(joined, [tuple(sorted(ids[each] for each in members)) for members in started])


def _units(rows: npt.NDArray[np.float32]) -> Matrix:
    lengths = np.linalg.norm(rows, axis=1, keepdims=True)
    return (rows / np.where(lengths > 0, lengths, 1.0)).astype(np.float32)


def _likest(
    likeness: npt.NDArray[np.float32],
    people: Sequence[int],
    refused: frozenset[int] | None,
    picture: int,
    pictures_of: Callable[[int], set[int]],
) -> int | None:
    """The person a face is likest from JOIN, of those it may join: not one the owner said it
    isn't, nor one with a face in its picture already."""
    if not people or float(likeness.max()) < JOIN:
        return None
    for at in np.argsort(-likeness, kind="stable"):
        if likeness[at] < JOIN:
            return None
        person = people[int(at)]
        if refused is not None and person in refused:
            continue
        if picture in pictures_of(person):
            continue
        return person
    return None


def _one_a_picture(
    leader: int,
    near: npt.NDArray[np.intp],
    likeness: npt.NDArray[np.float32],
    pictures: npt.NDArray[np.int64],
) -> list[int]:
    """The faces that start a person round one: it, and of those near it the likest in each
    other picture."""
    best: dict[int, int] = {}
    for each in near:
        at = int(each)
        picture = int(pictures[at])
        if at == leader or picture == int(pictures[leader]):
            continue
        if picture not in best or likeness[at] > likeness[best[picture]]:
            best[picture] = at
    return [leader, *sorted(best.values())]


def matched(
    before: Sequence[tuple[float, float, float, float]],
    after: Sequence[tuple[float, float, float, float]],
) -> dict[int, int]:
    """Faces found again in a changed picture: which of those found before (by their boxes, x, y,
    width and height) each new one is, where their boxes overlap by MATCH or more (shared over
    joined area), the most overlapping first. Before's place to after's."""
    pairs: list[tuple[float, int, int]] = []
    for was, old in enumerate(before):
        for now, box in enumerate(after):
            overlap = _overlap(old, box)
            if overlap >= MATCH:
                pairs.append((overlap, was, now))
    found: dict[int, int] = {}
    used: set[int] = set()
    for _shared, was, now in sorted(pairs, reverse=True):
        if was not in found and now not in used:
            found[was] = now
            used.add(now)
    return found


def _overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    shared = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(
        0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    )
    joined = a[2] * a[3] + b[2] * b[3] - shared
    return shared / joined if joined > 0 else 0.0


def shown(*, named: bool, pictures: int) -> bool:
    """Whether the People page shows a person: the owner named them, or they're in SHOWN pictures
    or more (one-off faces in crowds don't fill the page)."""
    return named or pictures >= SHOWN


_ENDS = string.punctuation + "“”‘’«»"  # noqa: RUF001 - curly quotes and guillemets, on purpose


def _key(word: str) -> str:
    """A word as names are matched: folded, its punctuation and an apostrophe's s taken off."""
    made = folded(word).strip(_ENDS)
    for ending in ("'s", "’s"):  # noqa: RUF001 - an apostrophe, straight or curly
        if made.endswith(ending):
            made = made[: -len(ending)]
    return made.strip(_ENDS)


def names_in(words: str, names: Mapping[int, str]) -> tuple[list[int], str]:
    """The people a search names (by the owner's own names, as whole words, however they're
    written: "ana", "Zoe" for "Zoë", "Ana's"), the longest names first, in the order they're
    written; and the rest of the search."""
    tokens = words.split()
    keys = [_key(token) for token in tokens]
    listed = sorted(
        (
            (parts, person)
            for person, name in names.items()
            # A part that's only punctuation ("Bo -") isn't a word to match.
            if (parts := tuple(key for key in (_key(part) for part in name.split()) if key))
        ),
        key=lambda each: -len(each[0]),
    )
    used = [False] * len(tokens)
    found: list[tuple[int, int]] = []
    for parts, person in listed:
        for start in range(len(tokens) - len(parts) + 1):
            if any(used[start : start + len(parts)]):
                continue
            if tuple(keys[start : start + len(parts)]) == parts:
                used[start : start + len(parts)] = [True] * len(parts)
                found.append((start, person))
                break
    people = list(dict.fromkeys(person for _start, person in sorted(found)))
    rest = " ".join(token for token, gone in zip(tokens, used, strict=True) if not gone)
    return people, rest
