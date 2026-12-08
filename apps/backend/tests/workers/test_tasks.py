import pytest

from app.workers.celery_app import judge_submission


def test_judge_submission_rejects_unsupported_language(monkeypatch: pytest.MonkeyPatch) -> None:
    statuses: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        "app.workers.celery_app._set_status",
        lambda submission_id, status: statuses.append((submission_id, status)),
    )

    result = judge_submission.apply(
        kwargs={
            "submission_id": "submission-123",
            "source_code": "print('hello')",
            "language": "javascript",
            "test_case": {"inputs": [[1]], "fn_name": "solve", "outputs": [1]},
        }
    ).get()

    assert result["result"]["status"] == "runtime_error"
    assert statuses[0][0] == "submission-123"
