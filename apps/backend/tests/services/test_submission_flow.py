import asyncio
import json
import os
import subprocess
import tarfile
from importlib import import_module
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from app.models import Submission
from app.models.enums import SubmissionStatus, UserRole
from app.schemas.auth_schema import AuthenticatedUser
from app.schemas.submit_schema import SubmitSchema
from app.services import submission_service as service_module

# We use "import_module" because app/workers/__init__.py re-exports the `celery_app` Celery instance,
# shadowing the `celery_app.py` module name when using `from app.workers import celery_app`.
worker_module = import_module("app.workers.celery_app")


class InMemoryRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def set(self, key: str, value: str, **_: object) -> None:
        self.values[key] = value

    def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def async_get(self, key: str) -> str | None:
        return self.get(key)

    async def aclose(self) -> None:
        return None


class LocalContainer:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def put_archive(self, _path: str, archive_data: bytes) -> None:
        with tarfile.open(fileobj=BytesIO(archive_data)) as archive:
            for member in archive.getmembers():
                source = archive.extractfile(member)
                assert source is not None
                (self.directory / member.name).write_bytes(source.read())

    def exec_run(self, command: list[str], *, workdir: str, environment: dict[str, str]) -> SimpleNamespace:
        env = os.environ | environment
        completed = subprocess.run(
            [command[0], str(self.directory / Path(command[1]).name)],
            cwd=self.directory,
            env=env,
            capture_output=True,
            check=False,
        )
        return SimpleNamespace(exit_code=completed.returncode, output=completed.stdout + completed.stderr)

    def stop(self, *, timeout: int) -> None:
        return None

    def remove(self, *, force: bool) -> None:
        return None


class RecordingSubmissionRepository:
    def __init__(self) -> None:
        self.submission: Submission | None = None
        self.final_status: SubmissionStatus | None = None
        self.persisted_result = None

    def create(self, submission):
        self.submission = submission
        return submission

    def update_status(self, submission_id, status) -> None:
        assert self.submission is not None
        assert self.submission.id == submission_id
        self.final_status = status

    def upsert_result(self, **result) -> None:
        self.persisted_result = result


def test_submission_runs_task_and_persists_final_result(monkeypatch, tmp_path: Path) -> None:
    redis = InMemoryRedis()
    submission_repository = RecordingSubmissionRepository()
    problem_id = uuid4()
    test_case = {"inputs": [[2], [4]], "fn_name": "double", "outputs": [4, 8]}
    problem = SimpleNamespace(id=problem_id, test_case=test_case)
    queued_task: dict[str, object] = {}

    class ProblemRepository:
        def __init__(self, *_: object) -> None:
            pass

        def get_by_id(self, requested_id):
            assert requested_id == problem_id
            return problem

    monkeypatch.setattr(service_module, "ProblemRepository", ProblemRepository)
    monkeypatch.setattr(service_module, "SubmissionRepository", lambda *_: submission_repository)
    monkeypatch.setattr(service_module, "get_redis", lambda: redis)
    monkeypatch.setattr(
        service_module,
        "get_async_redis",
        lambda: SimpleNamespace(get=redis.async_get, aclose=redis.aclose),
    )
    monkeypatch.setattr(worker_module, "get_redis", lambda: redis)

    def enqueue_task(*, task_id: str, kwargs: dict[str, object]) -> SimpleNamespace:
        queued_task.update(kwargs)
        assert task_id == kwargs["submission_id"]
        return SimpleNamespace(id=task_id)

    monkeypatch.setattr(service_module.judge_submission, "apply_async", enqueue_task)

    container = LocalContainer(tmp_path)
    docker_client = SimpleNamespace(
        images=SimpleNamespace(pull=lambda _: None),
        containers=SimpleNamespace(run=lambda *_args, **_kwargs: container),
        close=lambda: None,
    )
    monkeypatch.setattr(worker_module.docker, "from_env", lambda: docker_client)
    monkeypatch.setenv("JUDGE_TIMEOUT_SECONDS", "10")

    user = AuthenticatedUser(
        id=uuid4(),
        role=UserRole.STUDENT,
        username="testuser",
        email="testuser@example.com",
    )
    service = service_module.SubmissionService(user, object())
    response = service.submit(
        SubmitSchema(
            problem_id=str(problem_id),
            code="def double(value):\n    return value * 2\n",
            language="python",
        )
    )

    assert response.status == "queued"
    assert response.socket_token
    queued_status_key = f"submission:{response.submission_id}:status"
    assert json.loads(redis.values[queued_status_key])["message"] == "Submission queued."
    assert queued_task["test_case"] == test_case

    task_result = worker_module.judge_submission.apply(kwargs=queued_task).get()
    assert task_result["result"]["status"] == "accepted"
    assert task_result["result"]["passed_tests"] == 2
    assert json.loads(redis.values[queued_status_key]) == task_result

    assert submission_repository.submission is not None
    persisted_status = asyncio.run(service.persist_final_result(submission_repository.submission.id))

    assert persisted_status == task_result
    assert submission_repository.final_status == SubmissionStatus.ACCEPTED
    assert submission_repository.persisted_result is not None
    assert submission_repository.persisted_result["score"] == 100
    assert submission_repository.persisted_result["ai_feedback"] == {
        "passed_tests": 2,
        "total_tests": 2,
        "tests": task_result["result"]["tests"],
    }
    assert submission_repository.persisted_result["exec_time"] == task_result["result"]["execution_time_ms"]
