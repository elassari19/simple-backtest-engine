"""Dependencies for FastAPI endpoints."""

import os
from typing import AsyncGenerator
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
import jwt
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from pydantic import BaseModel

SECRET_KEY = os.getenv("JWT_SECRET_KEY", "your-secret-key-here")
ALGORITHM = "HS256"

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

_async_engine = None
_async_session_maker = None


def get_async_engine():
    """Get or create async engine."""
    global _async_engine, _async_session_maker
    if _async_engine is None:
        DATABASE_URL = os.getenv(
            "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/trading_engine"
        ).replace("postgresql://", "postgresql+asyncpg://")
        _async_engine = create_async_engine(DATABASE_URL, echo=False)
        _async_session_maker = async_sessionmaker(_async_engine, class_=AsyncSession)
    return _async_engine


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Get database session."""
    engine = get_async_engine()
    async with AsyncSession(engine) as session:
        try:
            yield session
        finally:
            await session.close()


async def get_current_user(
    token: str = Depends(oauth2_scheme),
) -> dict:
    """Get current authenticated user."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
        return {"id": UUID(user_id), "email": payload.get("email")}
    except jwt.exceptions.DecodeError:
        raise credentials_exception