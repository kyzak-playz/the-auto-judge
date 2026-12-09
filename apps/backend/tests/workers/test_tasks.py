from importlib import import_module

import pytest

worker_module = import_module("app.workers.celery_app")


def test_judge_submission_rejects_unsupported_language(monkeypatch: pytest.MonkeyPatch) -> None:
    statuses: list[tuple[str, dict]] = []
    monkeypatch.setattr(worker_module, "_set_status", lambda submission_id, status: statuses.append((submission_id, status)))

    result = worker_module.judge_submission.apply(
        kwargs={
            "submission_id": "submission-123",
            "source_code": "print('hello')",
            "language": "javascript",
            "test_case": {"inputs": [[1]], "fn_name": "solve", "outputs": [1]},
        }
    ).get()

    assert result["result"]["status"] == "runtime_error"
    assert len(statuses) == 1
    assert statuses[0][0] == "submission-123"
    assert statuses[0][1]["status"] == "completed"
