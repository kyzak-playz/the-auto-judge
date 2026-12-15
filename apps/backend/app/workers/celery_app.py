import json
import logging
import os
import socket
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from uuid import UUID

import docker
from celery import Celery
from docker.errors import DockerException
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from app.core.database import engine
from app.core.redis import get_redis, redis_url
from app.models.enums import SubmissionStatus
from app.repository.submission_repository import SubmissionRepository
from app.services.submission_outbox_service import SubmissionOutboxService

logger = logging.getLogger(__name__)

MAX_JUDGE_RETRIES = 3
JUDGE_INFRASTRUCTURE_FAILURE_MESSAGE = "We couldn't evaluate your submission due to a system issue. Please try again."

celery_app = Celery(
    "the_auto_judge",
    broker=redis_url(),
    backend=redis_url(),
)

celery_app.conf.update(
    accept_content=["json"],
    result_serializer="json",
    task_serializer="json",
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    timezone="UTC",
    enable_utc=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "dispatch-submission-outbox": {
            "task": "app.workers.dispatch_submission_outbox",
            "schedule": 5.0,
        },
        "recover-stale-submissions": {
            "task": "app.workers.recover_stale_submissions",
            "schedule": 60.0,
        },
    },
)


def _write_files_to_container(client, container, files: dict[str, str]) -> None:
    bootstrap_source = """
import json
import pathlib
import sys

header = sys.stdin.buffer.read(8)
if len(header) != 8:
    raise ValueError("Missing submission file payload length")
payload_length = int.from_bytes(header, "big")
payload = sys.stdin.buffer.read(payload_length)
if len(payload) != payload_length:
    raise ValueError("Incomplete submission file payload")
files = json.loads(payload)
for name in ("solution.py", "runner.py"):
    path = pathlib.Path("/tmp") / name
    path.write_text(files[name], encoding="utf-8")
    path.chmod(0o444)
"""
    exec_id = client.api.exec_create(
        container.id,
        cmd=["python", "-c", bootstrap_source],
        stdin=True,
        stdout=False,
        stderr=False,
        workdir="/tmp",
    )["Id"]
    stream = client.api.exec_start(exec_id, socket=True)
    try:
        raw_socket = getattr(stream, "_sock", None)
        if raw_socket is None:
            raise DockerException("Docker exec stream does not expose its underlying socket")
        payload = json.dumps(files).encode("utf-8")
        raw_socket.sendall(len(payload).to_bytes(8, "big") + payload)
        raw_socket.shutdown(socket.SHUT_WR)
        while stream.read(4096):
            pass
    except OSError as exc:
        raise DockerException("Failed to stream submission files into judge container") from exc
    finally:
        response = getattr(stream, "_response", None)
        if response is not None:
            response.close()
        else:
            stream.close()

    inspection_deadline = time.monotonic() + 10
    while True:
        execution = client.api.exec_inspect(exec_id)
        if not execution.get("Running", False):
            exit_code = execution.get("ExitCode")
            break
        if time.monotonic() >= inspection_deadline:
            raise DockerException("Timed out waiting for submission files to be written")
        time.sleep(0.05)

    if exit_code != 0:
        raise DockerException(f"Failed to write submission files into judge container (exit code {exit_code})")


def _set_status(submission_id: str, status: dict) -> None:
    try:
        get_redis().set(
            f"submission:{submission_id}:status",
            json.dumps(status),
            ex=int(os.getenv("JUDGE_STATUS_TTL_SECONDS", "3600")),
        )
    except Exception:
        logger.exception("Could not publish transient status for submission %s", submission_id)


def _runner_source(test_case: dict) -> str:
    return f"""
import json
import traceback
from solution import *

test_case = json.loads({json.dumps(json.dumps(test_case))})
fn_name = test_case.get("fn_name")
inputs = test_case.get("inputs", [])
outputs = test_case.get("outputs", [])
results = []

for index, args in enumerate(inputs):
    try:
        actual = getattr(Solution(), fn_name)(*args)
        expected = outputs[index] if index < len(outputs) else None
        results.append({{
            "index": index,
            "passed": actual == expected,
            "actual": actual,
            "expected": expected,
            "error": None,
        }})
    except Exception as exc:
        results.append({{
            "index": index,
            "passed": False,
            "actual": None,
            "expected": outputs[index] if index < len(outputs) else None,
            "error": f"{{type(exc).__name__}}: {{exc}}",
        }})

print("__AUTO_JUDGE_RESULT__=" + json.dumps(results, default=str))
"""


def _parse_runner_output(output: bytes) -> list[dict]:
    text = output.decode("utf-8", errors="replace")
    marker = "__AUTO_JUDGE_RESULT__="
    for line in reversed(text.splitlines()):
        if line.startswith(marker):
            return json.loads(line[len(marker) :])
    raise RuntimeError("Judge runner did not return testcase results")


def _read_persisted_status(repository: SubmissionRepository, submission_id: UUID) -> dict | None:
    submission = repository.get_by_id(submission_id)
    result = repository.get_result(submission_id)
    if submission is None or result is None:
        return None

    feedback = result.ai_feedback or {}
    return {
        "status": "completed",
        "progress": 100,
        "message": feedback.get("message", "Submission completed."),
        "result": {
            "submission_id": str(submission.id),
            "status": submission.status.value,
            "passed_tests": int(feedback.get("passed_tests", 0)),
            "total_tests": int(feedback.get("total_tests", 0)),
            "execution_time_ms": float(result.exec_time or 0),
            "tests": feedback.get("tests", []),
            "message": feedback.get("message"),
        },
    }


def _execute_submission(
    submission_id: str,
    source_code: str,
    language: str,
    test_case: dict,
) -> dict:
    if language.lower() != "python":
        status = {
            "status": "completed",
            "progress": 100,
            "message": "Unsupported language.",
            "result": {
                "submission_id": submission_id,
                "status": "system_error",
                "passed_tests": 0,
                "total_tests": len(test_case.get("inputs", [])),
                "execution_time_ms": 0,
                "tests": [],
            },
        }
        return status

    _set_status(
        submission_id,
        {"status": "running", "progress": 5, "message": "Preparing isolated container."},
    )

    container = None
    client = None
    try:
        client = docker.from_env()
        image = os.getenv("JUDGE_IMAGE", "python:3.14-slim")
        client.images.pull(image) if os.getenv("JUDGE_PULL_IMAGE", "true").lower() == "true" else client.images.get(image)

        container = client.containers.run(
            image,
            command=["python", "-c", "import time; time.sleep(300)"],
            detach=True,
            network_disabled=True,
            mem_limit=os.getenv("JUDGE_MEMORY_LIMIT", "128m"),
            nano_cpus=int(os.getenv("JUDGE_NANO_CPUS", "1000000000")),
            pids_limit=int(os.getenv("JUDGE_PIDS_LIMIT", "64")),
            read_only=True,
            tmpfs={"/tmp": "rw,noexec,nosuid,size=64m"},
            environment={
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUNBUFFERED": "1",
            },
        )
        _write_files_to_container(
            client,
            container,
            {
                "solution.py": source_code,
                "runner.py": _runner_source(test_case),
            },
        )

        _set_status(
            submission_id,
            {"status": "running", "progress": 15, "message": "Executing test cases."},
        )
        timeout_seconds = int(os.getenv("JUDGE_TIMEOUT_SECONDS", "10"))
        started_at = time.perf_counter()
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                container.exec_run,
                ["python", "/tmp/runner.py"],
                workdir="/tmp",
                environment={"PYTHONPATH": "/tmp", "PYTHONDONTWRITEBYTECODE": "1"},
            )
            try:
                exec_result = future.result(timeout=timeout_seconds)
            except TimeoutError:
                container.stop(timeout=1)
                status = {
                    "status": "completed",
                    "progress": 100,
                    "message": "Submission exceeded the time limit.",
                    "result": {
                        "submission_id": submission_id,
                        "status": "time_limit_exceeded",
                        "passed_tests": 0,
                        "total_tests": len(test_case.get("inputs", [])),
                        "execution_time_ms": timeout_seconds * 1000,
                        "tests": [],
                    },
                }
                return status
        elapsed_ms = (time.perf_counter() - started_at) * 1000

        if exec_result.exit_code != 0:
            status = {
                "status": "completed",
                "progress": 100,
                "message": "The submitted code raised a runtime error.",
                "result": {
                    "submission_id": submission_id,
                    "status": "runtime_error",
                    "passed_tests": 0,
                    "total_tests": len(test_case.get("inputs", [])),
                    "execution_time_ms": round(elapsed_ms, 2),
                    "tests": [],
                },
            }
        else:
            try:
                # This is a workaround for the fact that exec_result.output can be either bytes or a list of bytes,
                # depending on the Docker SDK version.
                output = exec_result.output
                if not isinstance(output, bytes):
                    # If output is a list of bytes, join them into a single bytes object.
                    output = b"".join(output)
                results = _parse_runner_output(output)
            except Exception as exc:
                status = {
                    "status": "completed",
                    "progress": 100,
                    "message": str(exc),
                    "result": {
                        "submission_id": submission_id,
                        "status": "system_error",
                        "passed_tests": 0,
                        "total_tests": len(test_case.get("inputs", [])),
                        "execution_time_ms": round(elapsed_ms, 2),
                        "tests": [],
                    },
                }
                return status

            total = len(test_case.get("inputs", []))
            passed = sum(bool(test["passed"]) for test in results)
            tests = []
            for test in results:
                index = test["index"]
                tests.append(
                    {
                        "name": f"Test case {index + 1}",
                        "input": json.dumps(test_case["inputs"][index], default=str),
                        "expected": json.dumps(test["expected"], default=str),
                        "actual": json.dumps(test["actual"], default=str),
                        "passed": bool(test["passed"]),
                        "time": f"{elapsed_ms / max(total, 1):.2f} ms",
                    }
                )

            submission_status = "accepted" if passed == total and total > 0 else "wrong_answer"
            status = {
                "status": "completed",
                "progress": 100,
                "result": {
                    "submission_id": submission_id,
                    "status": submission_status,
                    "passed_tests": passed,
                    "total_tests": total,
                    "execution_time_ms": round(elapsed_ms, 2),
                    "tests": tests,
                },
                "message": "Test case evaluation completed.",
            }

        return status
    except DockerException as exc:
        logger.warning("Docker infrastructure failed for submission %s: %s", submission_id, exc)
        raise
    except Exception as exc:
        status = {
            "status": "completed",
            "progress": 100,
            "message": f"Judge execution failed: {exc}",
            "result": {
                "submission_id": submission_id,
                "status": "system_error",
                "passed_tests": 0,
                "total_tests": len(test_case.get("inputs", [])),
                "execution_time_ms": 0,
                "tests": [],
            },
        }
        return status
    finally:
        if container is not None:
            try:
                container.remove(force=True)
            except DockerException:
                pass
        if client is not None:
            client.close()


@celery_app.task(
    name="app.workers.judge_submission",
    bind=True,
    autoretry_for=(SQLAlchemyError, DockerException),
    retry_backoff=True,
    retry_kwargs={"max_retries": MAX_JUDGE_RETRIES},
)
def judge_submission(
    self,
    submission_id: str,
    source_code: str,
    language: str,
    test_case: dict,
) -> dict:
    submission_uuid = UUID(submission_id)
    with Session(engine) as session:
        repository = SubmissionRepository(None, session)
        if not repository.claim_for_execution(submission_uuid):
            return {"status": "duplicate", "submission_id": submission_id}

    _set_status(
        submission_id,
        {"status": "running", "progress": 0, "message": "Submission is running."},
    )
    try:
        status_payload = _execute_submission(
            submission_id,
            source_code,
            language,
            test_case,
        )
        result = status_payload["result"]
        with Session(engine) as session:
            repository = SubmissionRepository(None, session)
            persisted = repository.persist_terminal_result(
                submission_uuid,
                SubmissionStatus(result["status"]),
                passed_tests=result["passed_tests"],
                total_tests=result["total_tests"],
                tests=result["tests"],
                execution_time_ms=result["execution_time_ms"],
                message=status_payload.get("message"),
            )
            if not persisted:
                status_payload = _read_persisted_status(repository, submission_uuid)
                if status_payload is None:
                    return {"status": "duplicate", "submission_id": submission_id}
    except Exception as exc:
        retries_exhausted = isinstance(exc, (SQLAlchemyError, DockerException)) and self.request.retries >= MAX_JUDGE_RETRIES
        if retries_exhausted:
            failed_update = {
                "status": "failed",
                "progress": 100,
                "message": JUDGE_INFRASTRUCTURE_FAILURE_MESSAGE,
            }
            try:
                with Session(engine) as session:
                    repository = SubmissionRepository(None, session)
                    persisted = repository.persist_terminal_result(
                        submission_uuid,
                        SubmissionStatus.SYSTEM_ERROR,
                        passed_tests=0,
                        total_tests=len(test_case.get("inputs", [])),
                        tests=[],
                        execution_time_ms=0,
                        message=JUDGE_INFRASTRUCTURE_FAILURE_MESSAGE,
                    )
                    if not persisted:
                        failed_update = (
                            _read_persisted_status(
                                repository,
                                submission_uuid,
                            )
                            or failed_update
                        )
            finally:
                _set_status(submission_id, failed_update)
        else:
            with Session(engine) as session:
                SubmissionRepository(None, session).reset_to_pending(submission_uuid)
        raise

    _set_status(submission_id, status_payload)
    return status_payload


@celery_app.task(name="app.workers.dispatch_submission_outbox")
def dispatch_submission_outbox() -> int:
    with Session(engine) as session:
        return SubmissionOutboxService.dispatch_due(
            session,
            judge_submission.apply_async,
        )


@celery_app.task(name="app.workers.recover_stale_submissions")
def recover_stale_submissions() -> int:
    stale_after_seconds = int(os.getenv("SUBMISSION_STALE_AFTER_SECONDS", "900"))
    max_recoveries = int(os.getenv("SUBMISSION_MAX_RECOVERIES", "3"))
    with Session(engine) as session:
        return SubmissionOutboxService.recover_stale(
            session,
            stale_after_seconds=stale_after_seconds,
            max_recoveries=max_recoveries,
        )
