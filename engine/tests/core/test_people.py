"""People, the pure half: faces found again in a changed picture matched to those before by their
boxes, new faces placed (joined to the person whose faces they're like, starting a person only
with enough of them alike, one face a picture), who the People page shows, and a person's name in
a search."""

import numpy as np
import pytest

from mado.core.people import (
    JOIN,
    SEED,
    SHOWN,
    START,
    Known,
    New,
    matched,
    names_in,
    placed,
    shown,
)
from tests.people_vectors import identities


def unit_rows(rows: np.ndarray) -> np.ndarray:
    return (rows / np.linalg.norm(rows, axis=1, keepdims=True)).astype(np.float32)


def axis(at: int, also: tuple[int, float] | None = None) -> np.ndarray:
    """A face's numbers pointing along one axis (a little toward another, if asked)."""
    made = np.zeros(128, np.float32)
    made[at] = 1.0
    if also is not None:
        made[also[0]] = also[1]
    return made / np.linalg.norm(made)


def known(
    people: dict[int, list[np.ndarray]] | None = None,
    pictures: dict[int, set[int]] | None = None,
    loose: list[tuple[int, int, np.ndarray]] | None = None,
    refused: dict[int, set[int]] | None = None,
    fresh: set[int] | None = None,
) -> Known:
    people = people or {}
    ids = list(people)
    sums = (
        np.stack([np.sum(people[each], axis=0) for each in ids]).astype(np.float32)
        if ids
        else np.zeros((0, 128), np.float32)
    )
    loose = loose or []
    return Known(
        people=tuple(ids),
        sums=sums,
        pictures={each: frozenset((pictures or {}).get(each, set())) for each in ids},
        loose=tuple(each[0] for each in loose),
        loose_pictures=tuple(each[1] for each in loose),
        loose_numbers=np.stack([each[2] for each in loose]).astype(np.float32)
        if loose
        else np.zeros((0, 128), np.float32),
        refused={face: frozenset(no) for face, no in (refused or {}).items()},
        fresh=frozenset(fresh or set()),
    )


def new(faces: list[tuple[int, int, np.ndarray]]) -> New:
    return New(
        faces=tuple(each[0] for each in faces),
        pictures=tuple(each[1] for each in faces),
        numbers=np.stack([each[2] for each in faces]).astype(np.float32)
        if faces
        else np.zeros((0, 128), np.float32),
    )


def test_a_face_joins_the_person_whose_faces_its_like():
    ana = [axis(0, (1, 0.3)), axis(0, (2, 0.3))]
    bea = [axis(5), axis(5, (6, 0.2))]
    done = placed(known({1: ana, 2: bea}), new([(10, 100, axis(0, (3, 0.2)))]))
    assert done.joined == {10: 1}
    assert done.started == []


def test_a_face_not_like_anyones_faces_stays_on_its_own():
    done = placed(known({1: [axis(0)]}), new([(10, 100, axis(9))]))
    assert done.joined == {}
    assert done.started == []


def test_a_face_joins_only_from_the_bar_to_the_persons_middle():
    near = np.cos(np.arccos(JOIN) - 0.01)
    far = np.cos(np.arccos(JOIN) + 0.01)
    face_in = np.zeros(128, np.float32)
    face_in[0], face_in[1] = near, np.sqrt(1 - near**2)
    face_out = np.zeros(128, np.float32)
    face_out[0], face_out[2] = far, np.sqrt(1 - far**2)
    done = placed(known({1: [axis(0)]}), new([(10, 100, face_in), (11, 101, face_out)]))
    assert done.joined == {10: 1}


def test_a_face_never_joins_a_person_the_owner_said_it_isnt():
    done = placed(
        known({1: [axis(0)], 2: [axis(0, (1, 1.2))]}, refused={10: {1}}),
        new([(10, 100, axis(0, (1, 0.1)))]),
    )
    assert done.joined == {10: 2}  # the next likest, close enough
    done = placed(known({1: [axis(0)]}, refused={10: {1}}), new([(10, 100, axis(0))]))
    assert done.joined == {}


def test_a_person_has_one_face_a_picture():
    # Two faces in one picture like the same person: the likelier joins, the other stays.
    done = placed(
        known({1: [axis(0)]}),
        new([(10, 100, axis(0, (1, 0.5))), (11, 100, axis(0, (1, 0.2)))]),
    )
    assert done.joined == {11: 1}
    # Nor does a face join a person already in its picture.
    done = placed(known({1: [axis(0)]}, pictures={1: {100}}), new([(12, 100, axis(0))]))
    assert done.joined == {}


def test_faces_start_a_person_only_together_enough_of_them_alike_in_different_pictures():
    faces = [(10 + at, 100 + at, axis(0, (1 + at, 0.4))) for at in range(SEED)]
    done = placed(known(), new(faces))
    assert done.started == [tuple(sorted(each[0] for each in faces))]
    # One fewer, and they wait on their own.
    assert placed(known(), new(faces[: SEED - 1])).started == []


def test_faces_in_one_picture_never_start_a_person_together():
    faces = [(10 + at, 100, axis(0, (1 + at, 0.3))) for at in range(SEED + 2)]
    assert placed(known(), new(faces)).started == []


def test_a_new_face_starts_a_person_with_faces_left_on_their_own_before():
    loose = [(10 + at, 100 + at, axis(0, (1 + at, 0.4))) for at in range(SEED - 1)]
    done = placed(known(loose=loose), new([(20, 200, axis(0, (9, 0.4)))]))
    assert done.started == [(10, 11, 20)]


def test_starting_a_person_wants_each_face_close_to_the_one_that_starts_it():
    # A chain: each like the next, the ends far apart, so no star round any one of them holds
    # them all at the starting bar.
    chain: list[tuple[int, int, np.ndarray]] = []
    for at in range(SEED + 4):
        made = np.zeros(128, np.float32)
        made[at : at + 3] = 1.0  # neighbours share two parts of three (2/3), the next but one 1/3
        chain.append((10 + at, 100 + at, made / np.linalg.norm(made)))
    done = placed(known(), new(chain))
    assert done.started
    numbers = {face: vector for face, _p, vector in chain}
    for members in done.started:
        assert any(
            all(float(numbers[each] @ numbers[leader]) >= START for each in members)
            for leader in members
        )
        assert len(members) <= 3


def test_once_a_person_starts_faces_like_them_on_their_own_join_them():
    # Three alike start a person; a fourth, too far from the one that started it but close to
    # their middle, joins.
    base = [(10 + at, 100 + at, axis(0, (1 + at, 0.5))) for at in range(SEED)]
    lonely = (30, 300, axis(0, (9, 1.5)))  # 0.496 to each of them, 0.53 to their middle
    done = placed(known(loose=[lonely]), new(base))
    assert done.started == [(10, 11, 12)]
    assert done.joined == {30: -1}  # the first person started


def test_faces_left_on_their_own_join_a_person_the_owner_made():
    loose = [(10, 100, axis(0, (1, 0.3)))]
    done = placed(known({7: [axis(0)]}, loose=loose, fresh={7}), new([]))
    assert done.joined == {10: 7}


def test_nothing_new_places_nothing():
    done = placed(known({1: [axis(0)]}, loose=[(10, 100, axis(0))]), new([]))
    assert done.joined == {}
    assert done.started == []


def test_made_up_people_group_without_running_together():
    # 40 made-up people of 4 to 30 faces each, and 300 faces seen once (a crowd's), every face its
    # person's middle and its own noise, as SFace's numbers spread: no group holds two people.
    faces, truth = identities(people=40, faces=(4, 30), once=300, seed=3)
    order = np.random.default_rng(5).permutation(len(faces))
    state = known()
    people: dict[int, list[int]] = {}
    loose: list[tuple[int, int, np.ndarray]] = []
    next_person = 1
    for start in range(0, len(order), 20):  # as reading places them, a few pictures at a time
        chunk = [(int(at), int(at), faces[at]) for at in order[start : start + 20]]
        done = placed(state, new(chunk))
        made: dict[int, int] = {}
        for members in done.started:
            made[-1 - len(made)] = next_person
            people[next_person] = list(members)
            next_person += 1
        for face, person in done.joined.items():
            people[made.get(person, person)].append(face)
        placed_faces = {f for members in people.values() for f in members}
        loose = [
            (f, f, faces[f])
            for f in [*(each[0] for each in loose), *(each[0] for each in chunk)]
            if f not in placed_faces
        ]
        state = known(
            {p: [faces[f] for f in members] for p, members in people.items()},
            {p: set(members) for p, members in people.items()},
            loose,
        )
    for members in people.values():
        owners = {truth[f] for f in members}
        assert len(owners) == 1, f"a group ran together: {owners}"
    once = {f for f, who in enumerate(truth) if who < 0}
    assert not any(f in once for members in people.values() for f in members)
    grouped = sum(len(members) for members in people.values())
    assert grouped / sum(1 for who in truth if who >= 0) > 0.8


def test_matched_boxes_are_the_same_faces_found_again():
    before = [(0.10, 0.10, 0.20, 0.25), (0.60, 0.20, 0.15, 0.20)]
    after = [(0.61, 0.21, 0.15, 0.20), (0.40, 0.70, 0.10, 0.10), (0.11, 0.10, 0.20, 0.25)]
    assert matched(before, after) == {0: 2, 1: 0}
    assert matched(before, []) == {}
    assert matched([(0.1, 0.1, 0.2, 0.2)], [(0.5, 0.5, 0.2, 0.2)]) == {}


def test_the_people_page_shows_named_people_and_those_in_a_few_pictures():
    assert shown(named=True, pictures=1)
    assert not shown(named=False, pictures=SHOWN - 1)
    assert shown(named=False, pictures=SHOWN)


NAMES = {1: "Ana", 2: "Bea Lund", 3: "Bea", 4: "Zoë"}


def test_a_persons_name_in_a_search_is_who_is_in_the_pictures_the_rest_what_they_show():
    assert names_in("Ana beach", NAMES) == ([1], "beach")
    assert names_in("beach", NAMES) == ([], "beach")
    assert names_in("ana", NAMES) == ([1], "")
    assert names_in("Zoe at the lake", NAMES) == ([4], "at the lake")


def test_a_longer_name_is_matched_before_a_shorter_one_in_it():
    assert names_in("bea lund snow", NAMES) == ([2], "snow")
    assert names_in("Bea snow", NAMES) == ([3], "snow")
    assert names_in("Ana and Bea", NAMES) == ([1, 3], "and")


def test_a_name_with_an_apostrophe_s_is_still_the_person():
    assert names_in("Ana's birthday", NAMES) == ([1], "birthday")
    assert names_in("Ana’s birthday", NAMES) == ([1], "birthday")  # noqa: RUF001 - curly


def test_a_name_with_a_part_thats_only_punctuation_is_still_found():
    assert names_in("Bo beach", {7: "Bo -"}) == ([7], "beach")
    assert names_in("beach", {8: "- -"}) == ([], "beach")


def test_a_name_inside_a_word_isnt_the_person():
    assert names_in("banana", NAMES) == ([], "banana")


def test_the_bars():
    assert pytest.approx(0.45) == JOIN
    assert pytest.approx(0.50) == START
    assert SEED == 3
    assert SHOWN == 3
