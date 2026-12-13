import base64
import binascii
import hashlib
import hmac
import json
import time
from uuid import UUID, uuid4

from app.core.config import settings
from app.core.redis import get_async_redis, get_redis
from app.exceptions import HTTPException
from app.models.enums import SubmissionStatus
from app.models.submission import Submission
from app.repository.problem_repository import ProblemRepository
from app.repository.submission_repository import SubmissionRepository
from app.schemas.auth_schema import AuthenticatedUser
from app.schemas.submit_schema import (
    SubmissionDetailSchema,
    SubmissionListItemSchema,
    SubmissionStartSchema,
    SubmissionTestResultSchema,
    SubmitSchema,
)
from app.workers.celery_app import judge_submission


class SubmissionService:
    def __init__(self, user: AuthenticatedUser, session):
        self.user = user
        self.session = session
        self.repository = SubmissionRepository(user, session)
        self.problem_repository = ProblemRepository(user, session)

    def submit(self, payload: SubmitSchema) -> SubmissionStartSchema:
        try:
            problem_id = UUID(payload.problem_id)
        except ValueError as exc:
            raise HTTPException(status=400, message="Invalid problem_id.", code="INVALID_PROBLEM_ID") from exc

        problem = self.problem_repository.get_by_id(problem_id)
        if problem is None:
            raise HTTPException(status=404, message="Problem not found.", code="PROBLEM_NOT_FOUND")
        if payload.language.lower() != "python":
            raise HTTPException(status=400, message="Only Python submissions are supported.", code="UNSUPPORTED_LANGUAGE")
        if not payload.code.strip():
            raise HTTPException(status=400, message="Source code cannot be empty.", code="EMPTY_SOURCE_CODE")

        submission = Submission(
            id=uuid4(),
            user_id=self.user.id,
            problem_id=problem_id,
            source_code=payload.code,
            language="python",
            status=SubmissionStatus.PENDING,
        )
        submission = self.repository.create(submission)

        try:
            judge_submission.apply_async(
                task_id=str(submission.id),
                kwargs={
                    "submission_id": str(submission.id),
                    "source_code": submission.source_code,
                    "language": submission.language,
                    "test_case": problem.test_case,
                },
            )
            get_redis().set(
                f"submission:{submission.id}:status",
                json.dumps({"status": "running", "progress": 0, "message": "Submission queued."}),
                ex=3600,
            )
        except Exception as exc:
            self.repository.update_status(submission.id, SubmissionStatus.RUNTIME_ERROR)
            get_redis().set(
                f"submission:{submission.id}:status",
                json.dumps({"status": "failed", "progress": 100, "message": "Judge worker could not start."}),
                ex=3600,
            )
            raise HTTPException(status=503, message="Judge worker could not be reached.", code="JUDGE_UNAVAILABLE") from exc

        return SubmissionStartSchema(
            submission_id=str(submission.id),
            status="queued",
            socket_token=self.create_socket_token(submission.id),
        )

    def create_socket_token(self, submission_id: UUID) -> str:
        expires_at = int(time.time()) + 3600
        payload = base64.urlsafe_b64encode(
            json.dumps({"submission_id": str(submission_id), "user_id": str(self.user.id), "exp": expires_at}).encode()
        ).decode().rstrip("=")
        signature = hmac.new(settings.supabase_secret.encode(), payload.encode(), hashlib.sha256).digest()
        return f"{payload}.{base64.urlsafe_b64encode(signature).decode().rstrip('=')}"

    def verify_socket_token(self, submission_id: UUID, token: str) -> bool:
        try:
            payload_segment, signature_segment = token.split(".", 1)
            expected = hmac.new(
                settings.supabase_secret.encode(),
                payload_segment.encode(),
                hashlib.sha256,
            ).digest()
            signature = base64.urlsafe_b64decode(signature_segment + "=" * (-len(signature_segment) % 4))
            if not hmac.compare_digest(signature, expected):
                return False
            payload = json.loads(
                base64.urlsafe_b64decode(payload_segment + "=" * (-len(payload_segment) % 4)).decode()
            )
            return (
                payload["submission_id"] == str(submission_id)
                and payload["user_id"] == str(self.user.id)
                and payload["exp"] >= int(time.time())
            )
        except (ValueError, KeyError, json.JSONDecodeError, binascii.Error):
            return False

    @staticmethod
    def decode_socket_token_for_submission(
        submission_id: UUID,
        token: str,
    ) -> dict | None:
        try:
            payload_segment, signature_segment = token.split(".", 1)
            expected = hmac.new(
                settings.supabase_secret.encode(),
                payload_segment.encode(),
                hashlib.sha256,
            ).digest()
            signature = base64.urlsafe_b64decode(signature_segment + "=" * (-len(signature_segment) % 4))
            if not hmac.compare_digest(signature, expected):
                return None
            payload = json.loads(
                base64.urlsafe_b64decode(payload_segment + "=" * (-len(payload_segment) % 4)).decode()
            )
            if (
                payload["submission_id"] != str(submission_id)
                or not isinstance(payload["user_id"], str)
                or not isinstance(payload["exp"], int)
                or payload["exp"] < int(time.time())
            ):
                return None
            return payload
        except (ValueError, KeyError, json.JSONDecodeError, binascii.Error):
            return None

    @staticmethod
    def verify_socket_token_for_submission(submission_id: UUID, token: str) -> bool:
        return SubmissionService.decode_socket_token_for_submission(
            submission_id,
            token,
        ) is not None

    def get_status(self, submission_id: UUID) -> dict | None:
        value = get_redis().get(f"submission:{submission_id}:status")
        return json.loads(value) if value else None

    async def persist_final_result(self, submission_id: UUID) -> dict | None:
        redis = get_async_redis()
        try:
            value = await redis.get(f"submission:{submission_id}:status")
            if not value:
                return None
            status = json.loads(value)
            result = status.get("result")
            if not result:
                return None

            submission_status = SubmissionStatus(result["status"])
            ai_feedback = {
                "passed_tests": result["passed_tests"],
                "total_tests": result["total_tests"],
                "tests": result["tests"],
            }
            score = round(result["passed_tests"] * 100 / result["total_tests"]) if result["total_tests"] else 0
            self.repository.update_status(submission_id, submission_status)
            self.repository.upsert_result(
                submission_id=submission_id,
                score=score,
                ai_feedback=ai_feedback,
                exec_time=result["execution_time_ms"],
            )
            return status
        finally:
            await redis.aclose()

    def list_submissions(self) -> list[SubmissionListItemSchema]:
        rows = self.repository.list_for_user()
        output = []
        for submission, problem, result in rows:
            feedback = result.ai_feedback if result and result.ai_feedback else {}
            passed = int(feedback.get("passed_tests", 0))
            total = int(feedback.get("total_tests", 0))
            output.append(
                SubmissionListItemSchema(
                    submission_id=str(submission.id),
                    problem_id=str(submission.problem_id),
                    problem_title=problem.title,
                    status=submission.status.value,
                    submitted_at=submission.created_at.isoformat(),
                    language=submission.language,
                    passed_tests=passed,
                    total_tests=total,
                )
            )
        return output

    def get_submission(self, submission_id: UUID) -> SubmissionDetailSchema:
        detail = self.repository.get_detail(submission_id)
        if detail is None:
            raise HTTPException(status=404, message="Submission result not found.", code="SUBMISSION_NOT_FOUND")
        submission, problem, result = detail
        feedback = result.ai_feedback or {}
        test_values = feedback.get("tests", [])
        tests = [
            SubmissionTestResultSchema.model_validate(test)
            for test in test_values
        ]
        return SubmissionDetailSchema(
            submission_id=str(submission.id),
            status=submission.status.value,
            passed_tests=int(feedback.get("passed_tests", 0)),
            total_tests=int(feedback.get("total_tests", len(tests))),
            execution_time_ms=float(result.exec_time or 0),
            tests=tests,
            problem_id=str(submission.problem_id),
            problem_title=problem.title,
            code=submission.source_code,
            language=submission.language,
            submitted_at=submission.created_at.isoformat(),
        )
