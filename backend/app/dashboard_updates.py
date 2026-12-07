"""Wake dashboard reads after a classroom or race transaction commits."""
import asyncio
import secrets
from collections import OrderedDict
from threading import Lock

WAIT_S = 20
_epoch = secrets.token_hex(8)
_lock = Lock()
_sequence = 0
_revisions: OrderedDict[tuple[str, str], str] = OrderedDict()
_waiters: dict[tuple[str, str], set[tuple[asyncio.AbstractEventLoop, asyncio.Event]]] = {}


def publish(scope: str, code: str) -> None:
    global _sequence
    key = scope, code
    with _lock:
        _sequence += 1
        _revisions[key] = f"{_epoch}-{_sequence}"
        _revisions.move_to_end(key)
        if len(_revisions) > 2048:
            _revisions.popitem(last=False)
        waiters = tuple(_waiters.get(key, ()))
    for loop, event in waiters:
        try:
            loop.call_soon_threadsafe(event.set)
        except RuntimeError:
            if not loop.is_closed():
                raise


def current(scope: str, code: str) -> str:
    """The revision ``wait`` compares against. Read it BEFORE the state it guards, so a publish in between is not missed."""
    with _lock:
        return _revisions.get((scope, code), _epoch)


async def wait(scope: str, code: str, since: str | None) -> str:
    """Return the revision to use for the next snapshot, registering without a race with publish."""
    key = scope, code
    event = asyncio.Event()
    waiter = asyncio.get_running_loop(), event
    with _lock:
        revision = _revisions.get(key, _epoch)
        if since != revision:
            return revision
        _waiters.setdefault(key, set()).add(waiter)
    try:
        await asyncio.wait_for(event.wait(), WAIT_S)
    except TimeoutError:
        pass  # Resnapshot periodically for expiry and time-based presence.
    finally:
        with _lock:
            watching = _waiters[key]
            watching.remove(waiter)
            if not watching:
                del _waiters[key]
            revision = _revisions.get(key, _epoch)
    return revision


async def wait_for_client(receive, scope: str, code: str, since: str | None) -> str | None:
    async def disconnected():
        while True:
            if (await receive())["type"] == "http.disconnect":
                return

    change = asyncio.create_task(wait(scope, code, since))
    leaving = asyncio.create_task(disconnected())
    try:
        done, _ = await asyncio.wait((change, leaving), return_when=asyncio.FIRST_COMPLETED)
        return None if leaving in done else change.result()
    finally:
        for task in (change, leaving):
            if not task.done():
                task.cancel()
        await asyncio.gather(change, leaving, return_exceptions=True)
