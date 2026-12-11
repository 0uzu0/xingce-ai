"""Dependency-injection helpers: DB sessions and JWT-based current user."""
from __future__ import annotations

from typing import Annotated, Iterator

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session, sessionmaker

from app.database import get_db
from app.services.auth_service import decode_access_token
from app.models import User


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

def _db_session() -> Iterator[Session]:
    """Request-scoped session that commits service-layer writes."""
    db = next(get_db())
    try:
        yield db
        if db.in_transaction():
            db.commit()
    except Exception:
        if db.in_transaction():
            db.rollback()
        raise


DbSession = Annotated[Session, Depends(_db_session)]


def get_session_factory() -> sessionmaker:
    """Session factory for background jobs (Task-06).

    Background tasks outlive the request-scoped session, so they open their
    own session. The dependency indirection keeps tests in control: fixtures
    override it with the throw-away test sessionmaker instead of the real one,
    so background work can never touch the production database.
    """
    from app.database import SessionLocal

    return SessionLocal


SessionMakerDep = Annotated[sessionmaker, Depends(get_session_factory)]


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


def current_user(db: DbSession, token: Annotated[str | None, Depends(oauth2_scheme)] = None) -> User:
    if not token:
        raise _unauthorized()
    try:
        payload = decode_access_token(token)
    except ValueError as exc:
        raise _unauthorized() from exc
    user = db.get(User, int(payload["sub"])) if str(payload.get("sub", "")).isdigit() else None
    if user is None or not user.is_active:
        raise _unauthorized()
    return user


def require_roles(*roles: str):
    allowed = set(roles)

    def dependency(user: Annotated[User, Depends(current_user)]) -> User:
        # RBAC placeholder: role is checked from the JWT user row; finer-grained
        # permissions can replace this without changing route signatures.
        if allowed and user.role not in allowed:
            raise HTTPException(status_code=403, detail="Insufficient role")
        return user

    return dependency


AdminUser = Annotated[User, Depends(require_roles("admin"))]
CurrentUser = Annotated[User, Depends(current_user)]
