import asyncio

import pytest

from newsrouter import cache


class Kitchen:
    def __init__(self):
        self.made = 0
        self.ready = asyncio.Event()

    async def make(self):
        self.made += 1
        number = self.made
        await self.ready.wait()
        return b"%d" % number


async def test_a_crowd_shares_one_answer():
    answers, kitchen = cache.AnswerCache(), Kitchen()
    crowd = [asyncio.create_task(answers.get("a", kitchen.make)) for _ in range(20)]
    await asyncio.sleep(0)
    crowd[0].cancel()  # the first one leaving must not spoil it for the others
    kitchen.ready.set()
    assert await asyncio.gather(*crowd[1:]) == [b"1"] * 19
    assert await answers.get("a", kitchen.make) == b"1"
    assert await answers.get("b", kitchen.make) == b"2"


async def test_answer_begun_before_a_change_is_not_kept():
    answers, kitchen = cache.AnswerCache(), Kitchen()
    early = asyncio.create_task(answers.get("a", kitchen.make))
    await asyncio.sleep(0.01)
    answers.clear()
    late = asyncio.create_task(answers.get("a", kitchen.make))
    await asyncio.sleep(0.01)
    kitchen.ready.set()
    assert (await early, await late) == (b"1", b"2")
    assert await answers.get("a", kitchen.make) == b"2"


async def test_answers_expire_and_are_limited(monkeypatch):
    answers, kitchen = cache.AnswerCache(), Kitchen()
    kitchen.ready.set()
    monkeypatch.setattr(cache, "MAX_ENTRIES", 2)
    for key in "abc":
        await answers.get(key, kitchen.make)
    assert await answers.get("c", kitchen.make) == b"3"
    assert await answers.get("a", kitchen.make) == b"4"
    monkeypatch.setattr(cache, "MAX_AGE_SECONDS", 0)
    assert await answers.get("a", kitchen.make) == b"5"


async def test_failure_is_not_kept():
    answers = cache.AnswerCache()

    async def fail():
        raise LookupError

    for _ in range(2):
        with pytest.raises(LookupError):
            await answers.get("a", fail)
    assert not answers._working
