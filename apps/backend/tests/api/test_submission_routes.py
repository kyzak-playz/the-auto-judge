from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app import main
from app.core.database import get_session
from app.core.deps import get_current_user
from app.schemas.auth_schema import AuthenticatedUser
from app.schemas.submit_schema import SubmissionStartSchema
from app.services.submission_service import SubmissionService


def test_submission_start_uses_authenticated_user_and_returns_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    user = AuthenticatedUser(
        id="00000000-0000-0000-0000-000000000001",
        username="student",
        email="student@example.com",
        role="student",
    )
    main.app.dependency_overrides[get_current_user] = lambda: user
    main.app.dependency_overrides[get_session] = lambda: SimpleNamespace()
    submit_mock = MagicMock(
        return_value=SubmissionStartSchema(
            submission_id="00000000-0000-0000-0000-000000000002",
            status="queued",
        )
    )
    monkeypatch.setattr(
        SubmissionService,
        "submit",
        submit_mock,
    )

    try:
        with TestClient(main.app) as client:
            response = client.post(
                "/api/v1/submission/",
                json={
                    "problem_id": "00000000-0000-0000-0000-000000000003",
                    "code": "print('hello')",
                    "language": "python",
                },
            )
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    submit_mock.assert_called_once()


def test_submission_start_requires_authentication(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "check_database_connection", MagicMock())

    with TestClient(main.app) as client:
        response = client.post(
            "/api/v1/submission/",
            json={
                "problem_id": "00000000-0000-0000-0000-000000000003",
                "code": "print('hello')",
                "language": "python",
            },
        )

    assert response.status_code == 401
    assert response.json() == {
        "message": "Not authenticated",
        "code": "FASTAPI_HTTP_ERROR",
    }
