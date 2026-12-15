import json
import socket
import sys
import threading
from contextlib import redirect_stdout
from importlib import import_module
from io import StringIO
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock

import pytest

worker_module = import_module("app.workers.celery_app")


def test_runner_invokes_solution_class_method(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    solution_module = ModuleType("solution")
    exec(
        """
class Solution:
    def maxScore(self, cardPoints, k):
        score = sum(cardPoints[:k])
        best = score
        for index in range(1, k + 1):
            score += cardPoints[-index] - cardPoints[k - index]
            best = max(best, score)
        return best
""",
        solution_module.__dict__,
    )
    monkeypatch.setitem(sys.modules, "solution", solution_module)
    test_case = {
        "fn_name": "maxScore",
        "inputs": [[[1, 2, 3, 4, 5, 6, 1], 3], [[2, 2, 2], 2]],
        "outputs": [12, 4],
    }
    output = StringIO()

    with redirect_stdout(output):
        exec(worker_module._runner_source(test_case), {})

    results = worker_module._parse_runner_output(output.getvalue().encode())
    assert [result["passed"] for result in results] == [True, True]


def test_write_files_to_container_streams_files_to_tmpfs() -> None:
    client_socket, docker_socket = socket.socketpair()
    docker_socket.settimeout(2)
    stream = client_socket.makefile("rb", buffering=0)
    response = MagicMock()
    response.close.side_effect = stream.close
    stream._response = response
    api = MagicMock()
    api.exec_create.return_value = {"Id": "exec-123"}
    api.exec_start.return_value = stream
    api.exec_inspect.side_effect = [
        {"Running": True, "ExitCode": None},
        {"Running": False, "ExitCode": 0},
    ]
    client = SimpleNamespace(api=api)
    container = SimpleNamespace(id="container-123")
    files = {"solution.py": "def solve(): return 1", "runner.py": "print('run')"}
    received_files: list[dict[str, str]] = []

    def read_payload(size: int) -> bytes:
        payload = bytearray()
        while len(payload) < size:
            chunk = docker_socket.recv(size - len(payload))
            if not chunk:
                raise AssertionError("Docker stream closed before the payload was complete")
            payload.extend(chunk)
        return bytes(payload)

    def read_files() -> None:
        try:
            header = read_payload(8)
            received_files.append(
                json.loads(read_payload(int.from_bytes(header, "big")))
            )
        finally:
            docker_socket.close()

    reader = threading.Thread(target=read_files)
    reader.start()
    try:
        worker_module._write_files_to_container(client, container, files)
        reader.join(timeout=2)

        assert not reader.is_alive()
        assert received_files == [files]
        api.exec_create.assert_called_once()
        api.exec_start.assert_called_once_with("exec-123", socket=True)
        response.close.assert_called_once()
        assert api.exec_inspect.call_count == 2
        api.exec_inspect.assert_called_with("exec-123")
    finally:
        client_socket.close()
        docker_socket.close()
        reader.join(timeout=2)


def test_write_files_to_container_raises_for_bootstrap_failure() -> None:
    stream = MagicMock()
    stream.read.return_value = b""
    stream._sock = MagicMock()
    response = MagicMock()
    stream._response = response
    api = MagicMock()
    api.exec_create.return_value = {"Id": "exec-123"}
    api.exec_start.return_value = stream
    api.exec_inspect.return_value = {"ExitCode": 1}
    client = SimpleNamespace(api=api)
    container = SimpleNamespace(id="container-123")

    with pytest.raises(worker_module.DockerException, match="exit code 1"):
        worker_module._write_files_to_container(
            client,
            container,
            {"solution.py": "def solve(): return 1", "runner.py": "print('run')"},
        )

    response.close.assert_called_once()
    stream.close.assert_not_called()


def test_judge_execution_rejects_unsupported_language(monkeypatch: pytest.MonkeyPatch) -> None:
    statuses: list[tuple[str, dict]] = []
    monkeypatch.setattr(worker_module, "_set_status", lambda submission_id, status: statuses.append((submission_id, status)))

    result = worker_module._execute_submission(
        "submission-123",
        "print('hello')",
        "javascript",
        {"inputs": [[1]], "fn_name": "solve", "outputs": [1]},
    )

    assert result["result"]["status"] == "system_error"
    assert statuses == []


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
    write_files = MagicMock()
    monkeypatch.setattr(worker_module, "_write_files_to_container", write_files)
    statuses: list[tuple[str, dict]] = []
    monkeypatch.setattr(worker_module, "_set_status", lambda submission_id, status: statuses.append((submission_id, status)))

    result = worker_module._execute_submission(
        "submission-123",
        "def double(value): return value * 2",
        "python",
        {"inputs": [[1], [2]], "fn_name": "double", "outputs": [2, 5]},
    )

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
    assert [status["progress"] for _, status in statuses] == [5, 15]
    write_files.assert_called_once_with(
        client,
        container,
        {
            "solution.py": "def double(value): return value * 2",
            "runner.py": worker_module._runner_source(
                {"inputs": [[1], [2]], "fn_name": "double", "outputs": [2, 5]}
            ),
        },
    )
    container.remove.assert_called_once_with(force=True)
    client.close.assert_called_once()


def test_judge_submission_handles_time_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    container = MagicMock()
    client = MagicMock()
    client.containers.run.return_value = container
    monkeypatch.setattr(worker_module.docker, "from_env", lambda: client)
    monkeypatch.setattr(worker_module, "_write_files_to_container", MagicMock())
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

    result = worker_module._execute_submission(
        "submission-timeout",
        "while True: pass",
        "python",
        {"inputs": [[1]], "fn_name": "solve", "outputs": [1]},
    )

    assert result["result"]["status"] == "time_limit_exceeded"
    assert result["result"]["execution_time_ms"] == 3000
    assert statuses[-1]["status"] == "running"
    container.stop.assert_called_once_with(timeout=1)
    container.remove.assert_called_once_with(force=True)
    client.close.assert_called_once()


def test_judge_submission_reports_docker_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock()
    client.images.pull.side_effect = worker_module.DockerException("daemon unavailable")
    monkeypatch.setattr(worker_module.docker, "from_env", lambda: client)
    statuses: list[dict] = []
    monkeypatch.setattr(worker_module, "_set_status", lambda _, status: statuses.append(status))

    with pytest.raises(worker_module.DockerException, match="daemon unavailable"):
        worker_module._execute_submission(
            "submission-docker-error",
            "def solve(): return 1",
            "python",
            {"inputs": [[]], "fn_name": "solve", "outputs": [1]},
        )

    assert statuses[-1]["status"] == "running"
    client.close.assert_called_once()


def test_judge_submission_persists_failure_after_retries_exhausted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = MagicMock()
    repository.claim_for_execution.return_value = True
    repository.persist_terminal_result.return_value = True
    session = MagicMock()
    session.__enter__.return_value = session
    monkeypatch.setattr(worker_module, "Session", lambda _: session)
    monkeypatch.setattr(
        worker_module,
        "SubmissionRepository",
        lambda _user, _session: repository,
    )
    monkeypatch.setattr(
        worker_module,
        "_execute_submission",
        MagicMock(side_effect=worker_module.DockerException("daemon unavailable")),
    )
    statuses: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        worker_module,
        "_set_status",
        lambda submission_id, status: statuses.append((submission_id, status)),
    )

    task = worker_module.judge_submission
    task.push_request(retries=worker_module.MAX_JUDGE_RETRIES, called_directly=True)
    try:
        with pytest.raises(worker_module.DockerException, match="daemon unavailable"):
            task.run(
                "ad035b27-fc5c-47cd-90ba-f949b9205c0e",
                "def solve(): return 1",
                "python",
                {"inputs": [[]], "fn_name": "solve", "outputs": [1]},
            )
    finally:
        task.pop_request()

    repository.persist_terminal_result.assert_called_once_with(
        worker_module.UUID("ad035b27-fc5c-47cd-90ba-f949b9205c0e"),
        worker_module.SubmissionStatus.SYSTEM_ERROR,
        passed_tests=0,
        total_tests=1,
        tests=[],
        execution_time_ms=0,
        message=worker_module.JUDGE_INFRASTRUCTURE_FAILURE_MESSAGE,
    )
    repository.reset_to_pending.assert_not_called()
    assert statuses[-1] == (
        "ad035b27-fc5c-47cd-90ba-f949b9205c0e",
        {
            "status": "failed",
            "progress": 100,
            "message": worker_module.JUDGE_INFRASTRUCTURE_FAILURE_MESSAGE,
        },
    )
