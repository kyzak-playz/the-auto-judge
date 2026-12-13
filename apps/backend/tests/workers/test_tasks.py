import json
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import MagicMock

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


def test_judge_submission_formats_test_results_and_cleans_up(monkeypatch: pytest.MonkeyPatch) -> None:
    test_results = [
        {"index": 0, "passed": True, "actual": 2, "expected": 2},
        {"index": 1, "passed": False, "actual": 4, "expected": 5},
    ]
    container = MagicMock()
    container.exec_run.return_value = SimpleNamespace(
        exit_code=0,
        output=[b"runner output\n", f"__AUTO_JUDGE_RESULT__={json.dumps(test_results)}".encode()],
    )
    client = MagicMock()
    client.containers.run.return_value = container
    monkeypatch.setattr(worker_module.docker, "from_env", lambda: client)
    put_archive = MagicMock()
    monkeypatch.setattr(worker_module, "_put_archive", put_archive)
    statuses: list[tuple[str, dict]] = []
    monkeypatch.setattr(worker_module, "_set_status", lambda submission_id, status: statuses.append((submission_id, status)))

    result = worker_module.judge_submission.apply(
        kwargs={
            "submission_id": "submission-123",
            "source_code": "def double(value): return value * 2",
            "language": "python",
            "test_case": {"inputs": [[1], [2]], "fn_name": "double", "outputs": [2, 5]},
        }
    ).get()

    assert result["status"] == "completed"
    assert result["result"]["status"] == "wrong_answer"
    assert result["result"]["passed_tests"] == 1
    assert result["result"]["total_tests"] == 2
    assert [
        {key: test[key] for key in ("name", "input", "expected", "actual", "passed")}
        for test in result["result"]["tests"]
    ] == [
        {
            "name": "Test case 1",
            "input": "[1]",
            "expected": "2",
            "actual": "2",
            "passed": True,
        },
        {
            "name": "Test case 2",
            "input": "[2]",
            "expected": "5",
            "actual": "4",
            "passed": False,
        },
    ]
    assert all(test["time"].endswith(" ms") for test in result["result"]["tests"])
    assert [status["progress"] for _, status in statuses] == [5, 15, 100]
    put_archive.assert_called_once()
    container.remove.assert_called_once_with(force=True)
    client.close.assert_called_once()


def test_judge_submission_handles_time_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    container = MagicMock()
    client = MagicMock()
    client.containers.run.return_value = container
    monkeypatch.setattr(worker_module.docker, "from_env", lambda: client)
    monkeypatch.setattr(worker_module, "_put_archive", MagicMock())
    monkeypatch.setenv("JUDGE_TIMEOUT_SECONDS", "3")
    statuses: list[dict] = []
    monkeypatch.setattr(worker_module, "_set_status", lambda _, status: statuses.append(status))

    class TimedOutFuture:
        def result(self, timeout: int) -> None:
            raise worker_module.TimeoutError

    class TimedOutExecutor:
        def __init__(self, *, max_workers: int) -> None:
            assert max_workers == 1

        def __enter__(self) -> TimedOutExecutor:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def submit(self, *_: object, **__: object) -> TimedOutFuture:
            return TimedOutFuture()

    monkeypatch.setattr(worker_module, "ThreadPoolExecutor", TimedOutExecutor)

    result = worker_module.judge_submission.apply(
        kwargs={
            "submission_id": "submission-timeout",
            "source_code": "while True: pass",
            "language": "python",
            "test_case": {"inputs": [[1]], "fn_name": "solve", "outputs": [1]},
        }
    ).get()

    assert result["result"]["status"] == "time_limit_exceeded"
    assert result["result"]["execution_time_ms"] == 3000
    assert statuses[-1]["status"] == "completed"
    container.stop.assert_called_once_with(timeout=1)
    container.remove.assert_called_once_with(force=True)
    client.close.assert_called_once()


def test_judge_submission_reports_docker_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock()
    client.images.pull.side_effect = worker_module.DockerException("daemon unavailable")
    monkeypatch.setattr(worker_module.docker, "from_env", lambda: client)
    statuses: list[dict] = []
    monkeypatch.setattr(worker_module, "_set_status", lambda _, status: statuses.append(status))

    result = worker_module.judge_submission.apply(
        kwargs={
            "submission_id": "submission-docker-error",
            "source_code": "def solve(): return 1",
            "language": "python",
            "test_case": {"inputs": [[]], "fn_name": "solve", "outputs": [1]},
        }
    ).get()

    assert result["result"]["status"] == "runtime_error"
    assert result["result"]["total_tests"] == 1
    assert "Docker execution failed: daemon unavailable" == result["message"]
    assert statuses[-1]["status"] == "completed"
    client.close.assert_called_once()
