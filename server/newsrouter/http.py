"""Pieces shared by the API's route files."""

from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as db:
        yield db


Db = Annotated[AsyncSession, Depends(get_db)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ArticleOut(Out):
    id: int
    source_id: int
    story_id: int | None
    url: str
    title: str
    summary: str | None
    author: str | None
    image_url: str | None
    published_at: datetime
    updated_at: datetime


class RevisionOut(Out):
    title: str
    summary: str | None
    seen_at: datetime
