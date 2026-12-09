"""What every API module shares: the payload base class and the dependencies."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from mado import db
from mado.ai import Ai
from mado.captions import Captions
from mado.changes import Changes
from mado.config import DataPaths
from mado.deleting import Deletes
from mado.depth import Depths
from mado.duplicates import Finder
from mado.editing import Editor
from mado.jobs import Jobs
from mado.making import Sight
from mado.pc_check import PcCheck
from mado.people import People
from mado.previews import Previews
from mado.quarantine import Quarantine
from mado.renaming import Renames
from mado.samples import Samples
from mado.scan import Scanner
from mado.search import Search
from mado.shrinking import Shrinks
from mado.tools import Tools
from mado.watch import Watcher


class ApiModel(BaseModel):
    """Base for everything the API sends and receives: snake_case here, camelCase in JSON."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_name=True,
        serialize_by_alias=True,
    )


def _paths(request: Request) -> DataPaths:
    paths: DataPaths = request.app.state.paths
    return paths


def _database(paths: Annotated[DataPaths, Depends(_paths)]) -> Iterator[sqlite3.Connection]:
    with closing(db.connect(paths.database)) as conn:
        yield conn


def _toolbox(request: Request) -> Tools:
    toolbox: Tools = request.app.state.tools
    return toolbox


def _scanner(request: Request) -> Scanner:
    scanner: Scanner = request.app.state.scanner
    return scanner


def _watcher(request: Request) -> Watcher | None:
    watcher: Watcher | None = request.app.state.watcher
    return watcher


def _previews(request: Request) -> Previews:
    previews: Previews = request.app.state.previews
    return previews


def _ai(request: Request) -> Ai:
    found: Ai = request.app.state.ai
    return found


def _sight(request: Request) -> Sight:
    found: Sight = request.app.state.sight
    return found


def _quarantine(request: Request) -> Quarantine:
    found: Quarantine = request.app.state.quarantine
    return found


def _jobs(request: Request) -> Jobs:
    found: Jobs = request.app.state.jobs
    return found


def _samples(request: Request) -> Samples:
    found: Samples = request.app.state.samples
    return found


def _finder(request: Request) -> Finder:
    found: Finder = request.app.state.finder
    return found


def _editor(request: Request) -> Editor:
    found: Editor = request.app.state.editor
    return found


def _depths(request: Request) -> Depths:
    found: Depths = request.app.state.depths
    return found


def _pc(request: Request) -> PcCheck:
    found: PcCheck = request.app.state.pc
    return found


def _search(request: Request) -> Search:
    found: Search = request.app.state.search
    return found


def _captions(request: Request) -> Captions:
    found: Captions = request.app.state.captions
    return found


def _changes(request: Request) -> Changes:
    found: Changes = request.app.state.changes
    return found


def _renames(request: Request) -> Renames:
    found: Renames = request.app.state.renames
    return found


def _deletes(request: Request) -> Deletes:
    found: Deletes = request.app.state.deletes
    return found


def _shrinks(request: Request) -> Shrinks:
    found: Shrinks = request.app.state.shrinks
    return found


def _people(request: Request) -> People:
    found: People = request.app.state.people
    return found


# Use these as parameter types in routes, e.g. `def route(conn: Database) -> ...`.
Paths = Annotated[DataPaths, Depends(_paths)]
Database = Annotated[sqlite3.Connection, Depends(_database)]
Toolbox = Annotated[Tools, Depends(_toolbox)]
Scans = Annotated[Scanner, Depends(_scanner)]
Copies = Annotated[Previews, Depends(_previews)]  # the smaller copies the window shows
Watching = Annotated[Watcher | None, Depends(_watcher)]  # None while the engine doesn't watch
Models = Annotated[Ai, Depends(_ai)]  # the AI models, where they run, their files
Seeing = Annotated[Sight, Depends(_sight)]  # what Mado sees in each picture
SetAside = Annotated[Quarantine, Depends(_quarantine)]
Working = Annotated[Jobs, Depends(_jobs)]  # the jobs that make pictures
ThisPc = Annotated[PcCheck, Depends(_pc)]
FirstLook = Annotated[Samples, Depends(_samples)]  # See it first's pictures
Finding = Annotated[Finder, Depends(_finder)]  # duplicates and bursts, found in the background
Editors = Annotated[Editor, Depends(_editor)]  # editing by clicking: parts picked, edits made
Searching = Annotated[Search, Depends(_search)]  # the library read for search, and finding in it
Captioning = Annotated[Captions, Depends(_captions)]  # captions written, kept and found
Depthing = Annotated[Depths, Depends(_depths)]  # each picture's depth, read once and kept
Changing = Annotated[Changes, Depends(_changes)]  # checked changes the owner approved
Renaming = Annotated[Renames, Depends(_renames)]  # renaming by date taken: proposals, renaming
Deleting = Annotated[Deletes, Depends(_deletes)]  # deleting pictures: what goes, then deleting
Shrinking = Annotated[Shrinks, Depends(_shrinks)]  # shrinking the library: the review, shrinking
Faces = Annotated[People, Depends(_people)]  # people: the faces found and grouped, once on
