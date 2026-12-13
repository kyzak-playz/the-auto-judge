from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.models.enums import UserRole
from app.schemas.auth_schema import AuthenticatedUser
from app.schemas.submit_schema import SubmitSchema
from app.services import submission_service as service_module


def test_submit_rejects_unknown_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "judge_submission", SimpleNamespace(apply_async=MagicMock()))
    problem_repository = MagicMock(spec=service_module.ProblemRepository)
    problem_repository.get_by_id.return_value = None
    user = AuthenticatedUser(id=uuid4(), role=UserRole.STUDENT, username="testuser", email="testuser@example.com")
    service = service_module.SubmissionService(user, MagicMock())
    service.problem_repository = problem_repository

    with pytest.raises(service_module.HTTPException) as exc:
        service.submit(SubmitSchema(problem_id=str(uuid4()), code="print(1)", language="python"))

    assert exc.value.status == 404


def test_submit_enqueues_task_with_submission_id(monkeypatch: pytest.MonkeyPatch) -> None:
    apply_async = MagicMock()
    monkeypatch.setattr(service_module, "judge_submission", SimpleNamespace(apply_async=apply_async))
    monkeypatch.setattr(service_module, "get_redis", lambda: SimpleNamespace(set=MagicMock()))

    problem_id = uuid4()
    problem = SimpleNamespace(
        id=problem_id,
        test_case={"inputs": [[1]], "fn_name": "solve", "outputs": [1]},
    )
    user = AuthenticatedUser(id=uuid4(), role=UserRole.STUDENT, username="testuser", email="testuser@example.com")
    session = MagicMock()
    submission_repository = MagicMock()
    submission_repository.create.side_effect = lambda submission: submission

    service = service_module.SubmissionService(user, session)
    service.problem_repository = MagicMock(spec=service_module.ProblemRepository)
    service.problem_repository.get_by_id.return_value = problem
    service.repository = submission_repository

    response = service.submit(
        SubmitSchema(problem_id=str(problem_id), code="def solve(value): return value", language="python")
    )

    apply_async.assert_called_once()
    assert apply_async.call_args.kwargs["task_id"] == response.submission_id
    assert apply_async.call_args.kwargs["kwargs"]["submission_id"] == response.submission_id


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

    assert service_module.SubmissionService.decode_socket_token_for_submission(
        submission_id,
        token,
    ) is not None
    assert not service_module.SubmissionService.verify_socket_token_for_submission(
        uuid4(),
        token,
    )
    assert service_module.SubmissionService.decode_socket_token_for_submission(
        submission_id,
        f"{token}tampered",
    ) is None
