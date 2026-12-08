from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import main
from app.core.database import get_session
from app.core.deps import get_current_user
from app.schemas.auth_schema import AuthenticatedUser
from app.schemas.submit_schema import SubmissionStartSchema
from app.services.submission_service import SubmissionService


def test_submission_start_requires_authenticated_service(monkeypatch) -> None:
    user = AuthenticatedUser(
        id="00000000-0000-0000-0000-000000000001",
        username="student",
        email="student@example.com",
        role="student",
    )
    main.app.dependency_overrides[get_current_user] = lambda: user
    main.app.dependency_overrides[get_session] = lambda: SimpleNamespace()
    monkeypatch.setattr(
        SubmissionService,
        "submit",
        lambda self, payload: SubmissionStartSchema(
            submission_id="00000000-0000-0000-0000-000000000002",
            status="queued",
        ),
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
