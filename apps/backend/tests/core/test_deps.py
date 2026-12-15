import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlmodel import Session

from app.core import deps as deps_module
from app.core.deps import get_authenticated_user_id, get_current_user, require_role
from app.exceptions import HTTPException
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth_schema import AuthenticatedUser


def test_get_authenticated_user_id_returns_supabase_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = uuid4()
    supabase_user_mock = AsyncMock(return_value=SimpleNamespace(id=str(user_id)))
    monkeypatch.setattr(deps_module, "supabase_user", supabase_user_mock)

    result = asyncio.run(get_authenticated_user_id("access-token"))

    assert result == user_id
    supabase_user_mock.assert_awaited_once_with("access-token")


def test_get_authenticated_user_id_rejects_missing_supabase_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(deps_module, "supabase_user", AsyncMock(return_value=None))

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(get_authenticated_user_id("access-token"))

    assert exc_info.value.status == 401
    assert exc_info.value.code == "INVALID_TOKEN"


def test_get_current_user_returns_application_profile() -> None:
    user_id = uuid4()
    profile = User(
        id=user_id,
        username="student",
        email="student@example.com",
        role=UserRole.STUDENT,
    )
    # We use a lambda to simulate the behavior of `session.get` for the User model.
    # If the requested_id matches the user_id, it returns the profile; otherwise, it returns None.
    session = MagicMock(get=lambda model, requested_id: profile if requested_id == user_id else None, spec=Session)

    result = get_current_user(user_id, session)

    assert result == AuthenticatedUser(
        id=user_id,
        username="student",
        email="student@example.com",
        role=UserRole.STUDENT,
    )


def test_get_current_user_rejects_missing_profile() -> None:
    session = MagicMock(spec=Session)
    session.get.return_value = None  # Simulate that the user profile is not found in the database.

    with pytest.raises(HTTPException) as exc_info:
        get_current_user(uuid4(), session)

    assert exc_info.value.status == 403
    assert exc_info.value.code == "USER_PROFILE_NOT_FOUND"


def test_require_role_raises_when_role_mismatch() -> None:
    user = AuthenticatedUser(
        id=uuid4(),
        username="student",
        email="student@example.com",
        role=UserRole.STUDENT,
    )

    with pytest.raises(HTTPException) as exc_info:
        require_role(UserRole.ADMIN)(user)

    assert exc_info.value.status == 403
    assert exc_info.value.code == "INSUFFICIENT_PERMISSIONS"


def test_require_role_allows_any_matching_role() -> None:
    user = AuthenticatedUser(
        id=uuid4(),
        username="member",
        email="member@example.com",
        role=UserRole.USER,
    )

    assert require_role(UserRole.ADMIN, UserRole.USER)(user) is user
