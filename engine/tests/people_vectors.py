"""Made-up faces' numbers, for grouping: never a real face. SFace calls every face drawn by code
alike (report-4's item 13), so grouping is tested and measured with vectors instead, spread as
SFace's are: two different people's 128 numbers, made one long, are about as alike as two random
directions (a cosine of 0 give or take 0.09), and two faces of one person share their person's
middle by a likeness of their own, so their cosine falls anywhere from about 0.35 to 0.75, as a
sharp, square-on face and a blurred, turned or badly lit one differ.

`relatives` makes some pairs of people look alike (their middles share a part, as siblings'
faces might: `alike` is their middles' cosine), and `once` adds faces seen a single time (a
crowd's)."""

import numpy as np
import numpy.typing as npt

DIMENSIONS = 128


def _unit(rows: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    return rows / np.linalg.norm(rows, axis=-1, keepdims=True)


def identities(
    *,
    people: int,
    faces: tuple[int, int],
    once: int = 0,
    seed: int = 0,
    likeness: tuple[float, float] = (0.35, 0.75),
    relatives: float = 0.0,
    alike: float = 0.4,
) -> tuple[npt.NDArray[np.float32], list[int]]:
    """Faces' numbers (one a row, made one long) and whose each is: a person's number, or -1 - n
    for the nth face seen once. Each person has from `faces[0]` to `faces[1]` faces; `relatives`
    of the people (a share) each look like the person before them (their middles' cosine
    `alike`)."""
    rng = np.random.default_rng(seed)
    middles = _unit(rng.normal(size=(people, DIMENSIONS)))
    for at in range(1, people):
        if rng.random() < relatives:
            own = middles[at] - (middles[at] @ middles[at - 1]) * middles[at - 1]
            middles[at] = alike * middles[at - 1] + np.sqrt(1 - alike**2) * _unit(own)
    rows: list[npt.NDArray[np.float64]] = []
    truth: list[int] = []
    for person in range(people):
        count = int(rng.integers(faces[0], faces[1] + 1))
        share = rng.uniform(likeness[0], likeness[1], size=count)
        noise = _unit(rng.normal(size=(count, DIMENSIONS)))
        made = np.sqrt(share)[:, None] * middles[person] + np.sqrt(1 - share)[:, None] * noise
        rows.extend(_unit(made))
        truth.extend([person] * count)
    for at in range(once):
        rows.append(_unit(rng.normal(size=DIMENSIONS)))
        truth.append(-1 - at)
    return np.asarray(rows, np.float32), truth
