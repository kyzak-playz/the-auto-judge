from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models.enums import UserRole
from app.schemas.auth_schema import AuthenticatedUser
from app.schemas.submit_schema import SubmitSchema
from app.services import submission_service as service_module


def test_submit_rejects_unknown_problem() -> None:
    problem_repository = MagicMock(spec=service_module.ProblemRepository)
    problem_repository.get_by_id.return_value = None
    user = AuthenticatedUser(id=uuid4(), role=UserRole.STUDENT, username="testuser", email="testuser@example.com")
    service = service_module.SubmissionService(user, MagicMock())
    service.problem_repository = problem_repository

    with pytest.raises(service_module.HTTPException) as exc:
        service.submit(SubmitSchema(problem_id=str(uuid4()), code="print(1)", language="python"))

    assert exc.value.status == 404


def test_submit_creates_submission_and_outbox_payload() -> None:
    problem_id = uuid4()
    problem = SimpleNamespace(
        id=problem_id,
        test_case={"inputs": [[1]], "fn_name": "solve", "outputs": [1]},
    )
    user = AuthenticatedUser(id=uuid4(), role=UserRole.STUDENT, username="testuser", email="testuser@example.com")
    session = MagicMock()
    submission_repository = MagicMock()
    submission_repository.create_with_outbox.side_effect = lambda submission, _: submission

    service = service_module.SubmissionService(user, session)
    service.problem_repository = MagicMock(spec=service_module.ProblemRepository)
    service.problem_repository.get_by_id.return_value = problem
    service.repository = submission_repository

    response = service.submit(SubmitSchema(problem_id=str(problem_id), code="def solve(value): return value", language="python"))

    submission, payload = submission_repository.create_with_outbox.call_args.args
    assert str(submission.id) == response.submission_id
    assert payload == {
        "test_case": problem.test_case,
    }


def test_submission_socket_token_round_trip() -> None:
    user = AuthenticatedUser(
        id=uuid4(),
        role=UserRole.STUDENT,
        username="testuser",
        email="testuser@example.com",
    )
    submission_id = uuid4()
    service = service_module.SubmissionService(user, MagicMock())

    token = service.create_socket_token(submission_id)

    assert (
        service_module.SubmissionService.decode_socket_token_for_submission(
            submission_id,
            token,
        )
        is not None
    )
    assert not service_module.SubmissionService.verify_socket_token_for_submission(
        uuid4(),
        token,
    )
    assert (
        service_module.SubmissionService.decode_socket_token_for_submission(
            submission_id,
            f"{token}tampered",
        )
        is None
    )


def test_submission_detail_is_available_before_result_exists() -> None:
    submission_id = uuid4()
    submission = SimpleNamespace(
        id=submission_id,
        problem_id=uuid4(),
        source_code="def solve(): pass",
        status=service_module.SubmissionStatus.PENDING,
        language="python",
        created_at=SimpleNamespace(isoformat=lambda: "2026-12-14T00:00:00+00:00"),
    )
    problem = SimpleNamespace(title="Problem")
    user = AuthenticatedUser(
        id=uuid4(),
        role=UserRole.STUDENT,
        username="testuser",
        email="testuser@example.com",
    )
    service = service_module.SubmissionService(user, MagicMock())
    service.repository.get_detail = MagicMock(return_value=(submission, problem, None))

    detail = service.get_submission(submission_id)

    assert detail.status == "pending"
    assert detail.passed_tests == 0
    assert detail.total_tests == 0
    assert detail.tests == []
