"""What changed on disk since the engine started, as a number the window asks for every second
(mado/feed.py): a new one and every screen asks again, so what the owner changes in File
Explorer shows within moments."""

from fastapi import APIRouter, Request

from mado.api.common import ApiModel
from mado.feed import Feed

router = APIRouter()


class Changed(ApiModel):
    count: int  # changes seen on disk since the engine started: a new count, a change to show


@router.get("/changed")
def changed(request: Request) -> Changed:
    feed: Feed = request.app.state.feed
    return Changed(count=feed.count)
