from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.schemas.submit_schema import SubmitSchema
from app.services import submission_service as service_module


def test_submit_rejects_unknown_problem(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "judge_submission", SimpleNamespace(apply_async=MagicMock()))
    problem_repository = SimpleNamespace(get_by_id=lambda _: None)
    monkeypatch.setattr(
        service_module,
        "SubmissionService",
        service_module.SubmissionService,
    )
    user = SimpleNamespace(id=uuid4(), role="student")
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
    user = SimpleNamespace(id=uuid4(), role="student")
    session = MagicMock()
    submission_repository = MagicMock()
    submission_repository.create.side_effect = lambda submission: submission

    service = service_module.SubmissionService(user, session)
    service.problem_repository = SimpleNamespace(get_by_id=lambda _: problem)
    service.repository = submission_repository

    response = service.submit(
        SubmitSchema(problem_id=str(problem_id), code="def solve(value): return value", language="python")
    )

    apply_async.assert_called_once()
    assert apply_async.call_args.kwargs["task_id"] == response.submission_id
    assert apply_async.call_args.kwargs["kwargs"]["submission_id"] == response.submission_id
