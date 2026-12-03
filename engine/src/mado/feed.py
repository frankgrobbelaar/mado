"""How the window hears that pictures changed on disk: a count of the changes the engine has
seen since it started (a scan that found pictures new, changed, moved or gone, or one still going
after a second, so it shows under way; a picture from outside the library on screen that changed,
was renamed or went), which the window asks for every second (`GET /changed`) and catches up on
whenever it moves on. A count asked for is a number in memory: nothing is looked at to answer it."""

import threading


class Feed:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._count = 0

    def bump(self) -> None:
        """Something the window shows changed on disk."""
        with self._lock:
            self._count += 1

    @property
    def count(self) -> int:
        with self._lock:
            return self._count
