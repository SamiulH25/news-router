"""Passwords, sessions and limits on guessing."""

import asyncio
import hashlib
import secrets
from datetime import timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Header, HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from newsrouter.http import Db
from newsrouter.models import LoginSession, User

SESSION_DAYS = 60
_hasher = PasswordHasher()
# Each hash takes 64 MB and a good part of a CPU core, by design.
_hashing = asyncio.Semaphore(4)
# Checked when the name is unknown, so the answer takes as long either way.
_NOBODY = _hasher.hash(secrets.token_hex())


async def hash_password(password: str) -> str:
    async with _hashing:
        return await asyncio.to_thread(_hasher.hash, password)


async def password_matches(stored: str | None, password: str) -> bool:
    def check() -> bool:
        try:
            return _hasher.verify(stored or _NOBODY, password) and stored is not None
        except (VerificationError, InvalidHashError):
            return False

    async with _hashing:
        return await asyncio.to_thread(check)


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def start_session(db: AsyncSession, user_id: int) -> str:
    """The token is only ever known to the browser; the database keeps a hash of it."""
    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            token_hash=_digest(token),
            user_id=user_id,
            expires_at=func.now() + timedelta(days=SESSION_DAYS),
        )
    )
    await db.flush()
    return token


async def end_session(db: AsyncSession, token: str) -> None:
    await db.execute(delete(LoginSession).where(LoginSession.token_hash == _digest(token)))


async def end_other_sessions(db: AsyncSession, user_id: int, token: str) -> None:
    await db.execute(
        delete(LoginSession).where(
            LoginSession.user_id == user_id, LoginSession.token_hash != _digest(token)
        )
    )


def bearer(authorization: Annotated[str, Header()] = "") -> str:
    kind, _, token = authorization.partition(" ")
    if kind.lower() != "bearer" or not token:
        raise HTTPException(401, "Log in first")
    return token


Token = Annotated[str, Depends(bearer)]


async def current_user(db: Db, token: Token) -> User:
    user = await db.scalar(
        select(User)
        .join(LoginSession)
        .where(LoginSession.token_hash == _digest(token), LoginSession.expires_at > func.now())
    )
    if user is None:
        raise HTTPException(401, "Log in first")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def client_address(x_client_address: Annotated[str, Header(max_length=100)] = "unknown") -> str:
    """The visitor's address as the web server saw it. The API itself must not be public."""
    return x_client_address


ClientAddress = Annotated[str, Depends(client_address)]


async def count_attempt(db: AsyncSession, key: str, *, most: int, minutes: int) -> None:
    """Refuse once `key` was counted more than `most` times within the period."""
    row = (
        await db.execute(
            text("""
                INSERT INTO limits AS l (key, count, resets_at)
                VALUES (:key, 1, now() + make_interval(mins => :minutes))
                ON CONFLICT (key) DO UPDATE SET
                    count = CASE WHEN l.resets_at <= now() THEN 1 ELSE l.count + 1 END,
                    resets_at = CASE WHEN l.resets_at <= now() THEN excluded.resets_at
                                     ELSE l.resets_at END
                RETURNING count, ceil(extract(epoch FROM resets_at - now()))::int
            """),
            {"key": key, "minutes": minutes},
        )
    ).one()
    await db.commit()  # counts even if the request then fails
    if row[0] > most:
        raise HTTPException(
            429, "Too many attempts. Try again later", {"Retry-After": str(max(1, row[1]))}
        )
