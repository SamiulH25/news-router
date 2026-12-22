"""Keeps public answers until the stories change, so a crowd costs little more than one visitor."""

import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable

# Changes that are not announced, such as a rewritten headline, show up after this long.
MAX_AGE_SECONDS = 10
MAX_ENTRIES = 500


class AnswerCache:
    def __init__(self) -> None:
        self._answers: OrderedDict[str, tuple[float, bytes]] = OrderedDict()
        self._working: dict[str, asyncio.Task[bytes]] = {}

    def clear(self) -> None:
        self._answers.clear()
        # Work under way may have read the old stories. Those waiting get it; nobody else does.
        self._working.clear()

    async def get(self, key: str, make: Callable[[], Awaitable[bytes]]) -> bytes:
        found = self._answers.get(key)
        if found and time.monotonic() - found[0] < MAX_AGE_SECONDS:
            self._answers.move_to_end(key)
            return found[1]
        task = self._working.get(key)
        if task is None:
            task = asyncio.create_task(self._make(key, make))
            self._working[key] = task
        # Shielded: one visitor leaving must not cancel the answer for the rest.
        return await asyncio.shield(task)

    async def _make(self, key: str, make: Callable[[], Awaitable[bytes]]) -> bytes:
        started = time.monotonic()
        current = asyncio.current_task()
        try:
            answer = await make()
            if self._working.get(key) is current:
                self._answers[key] = (started, answer)
                self._answers.move_to_end(key)
                while len(self._answers) > MAX_ENTRIES:
                    self._answers.popitem(last=False)
            return answer
        finally:
            if self._working.get(key) is current:
                del self._working[key]
