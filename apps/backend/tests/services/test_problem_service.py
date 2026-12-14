from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.exceptions import HTTPException
from app.models.enums import ProblemDifficulty, UserRole
from app.schemas.problem_service_schemas import (
    ProblemCreateSchema,
    ProblemListSchema,
    ProblemUpdateSchema,
)
from app.services import problem_service as service_module


class FakeRepo:
    def __init__(self, user, session):
        self.user = user
        self.session = session
        self.get_by_id_result = None
        self.created_problem = None
        self.get_detail_result = None

    def get_all(self, filters):
        return [
            ProblemListSchema(
                id=uuid4(),
                title="Two Sum",
                difficulty=ProblemDifficulty.EASY,
                updated_at = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC),

            )
        ]

    def get_by_id(self, problem_id):
        return self.get_by_id_result

    def create(self, problem_data):
        self.created_problem = problem_data
        return ProblemListSchema(
            id=uuid4(),
            title=problem_data.title,
            difficulty=problem_data.difficulty,
            updated_at=datetime.now(UTC),
        )

    def create_with_outbox(self, submission, payload):
        self.created_problem = submission
        self.outbox_payload = payload
        return submission

    def get_detail(self, submission_id):
        return self.get_detail_result

def test_get_all_problems_returns_repo_result(monkeypatch):
    monkeypatch.setattr(service_module, "problem_repository", FakeRepo)
    user = MagicMock(spec=UserRole)
    user.role = UserRole.STUDENT
    session = MagicMock(spec=Session)

    service = service_module.ProblemsService(user, session)

    result = service.get_all_problems()

    assert len(result) == 1
    assert result[0].title == "Two Sum"


def test_create_problem_denied_for_non_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "problem_repository", FakeRepo)
    user = MagicMock(spec=UserRole)
    user.role = UserRole.STUDENT
    session = MagicMock(spec=Session)

    service = service_module.ProblemsService(user, session)

    with pytest.raises(HTTPException) as exc_info:
        service.create_problem(
            ProblemCreateSchema(
                title="New Problem",
                description="A problem",
                difficulty=ProblemDifficulty.EASY,
                test_case={"inputs": [], "fn_name": "solve", "outputs": []},
            )
        )

    assert exc_info.value.status == 403
    assert exc_info.value.code == "FORBIDDEN"


def test_create_problem_allowed_for_admin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "problem_repository", FakeRepo)
    user = MagicMock(spec=UserRole)
    user.role = UserRole.ADMIN
    session = MagicMock(spec=Session)

    service = service_module.ProblemsService(user, session)

    result = service.create_problem(
        ProblemCreateSchema(
            title="New Problem",
            description="A problem",
            difficulty=ProblemDifficulty.EASY,
            test_case={"inputs": [], "fn_name": "solve", "outputs": []},
            start_code="def solve():\n    pass",
        )
    )

    assert result.title == "New Problem"
    assert service.problem_repository.created_problem.start_code == "def solve():\n    pass"


def test_problem_detail_includes_starter_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "problem_repository", FakeRepo)
    user = MagicMock(spec=UserRole)
    user.role = UserRole.ADMIN
    service = service_module.ProblemsService(user, MagicMock(spec=Session))
    starter_code = "def solve():\n    return None"
    service.problem_repository.get_by_id_result = SimpleNamespace(
        id=uuid4(),
        title="Problem",
        description="Description",
        difficulty=ProblemDifficulty.EASY,
        test_case={"inputs": [], "fn_name": "solve", "outputs": []},
        start_code=starter_code,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    result = service.get_one_problem(service.problem_repository.get_by_id_result.id)

    assert result.start_code == starter_code


def test_problem_update_schema_accepts_starter_code() -> None:
    update = ProblemUpdateSchema(start_code="def solve():\n    return 42")

    assert update.model_dump(exclude_unset=True) == {
        "start_code": "def solve():\n    return 42"
    }


def test_get_one_problem_raises_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "problem_repository", FakeRepo)
    user = MagicMock(spec=UserRole)
    user.role = UserRole.ADMIN
    session = MagicMock(spec=Session)

    service = service_module.ProblemsService(user, session)
    monkeypatch.setattr(service.problem_repository, "get_by_id_result", None)

    with pytest.raises(HTTPException) as exc_info:
        service.get_one_problem(uuid4())

    assert exc_info.value.status == 404
    assert exc_info.value.code == "PROBLEM_NOT_FOUND"
