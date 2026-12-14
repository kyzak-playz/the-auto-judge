from datetime import UTC, datetime
from uuid import UUID

from sqlmodel import Session, col, desc, select, update

from app.models.enums import SubmissionStatus
from app.models.problem import Problem
from app.models.result import Result
from app.models.submission import Submission
from app.models.submission_outbox import SubmissionOutbox
from app.schemas.auth_schema import AuthenticatedUser


class SubmissionRepository:
    def __init__(self, user: AuthenticatedUser | None, session: Session):
        self.user = user
        self.session = session

    def create(self, submission: Submission) -> Submission:
        try:
            self.session.add(submission)
            self.session.commit()
            self.session.refresh(submission)
            return submission
        except Exception:
            self.session.rollback()
            raise

    def create_with_outbox(
        self,
        submission: Submission,
        payload: dict,
    ) -> Submission:
        outbox = SubmissionOutbox(
            submission_id=submission.id,
            payload=payload,
        )
        try:
            self.session.add(submission)
            self.session.add(outbox)
            self.session.commit()
            self.session.refresh(submission)
            return submission
        except Exception:
            self.session.rollback()
            raise

    def claim_for_execution(self, submission_id: UUID) -> bool:
        result = self.session.exec(
            update(Submission)
            .where(
                Submission.id == submission_id,
                Submission.status == SubmissionStatus.PENDING,
            )
            .values(status=SubmissionStatus.RUNNING, updated_at=datetime.now(UTC))
        )
        self.session.commit()
        return result.rowcount == 1

    def reset_to_pending(self, submission_id: UUID) -> None:
        self.session.exec(
            update(Submission)
            .where(
                Submission.id == submission_id,
                Submission.status == SubmissionStatus.RUNNING,
            )
            .values(status=SubmissionStatus.PENDING, updated_at=datetime.now(UTC))
        )
        self.session.commit()

    def persist_terminal_result(
        self,
        submission_id: UUID,
        status: SubmissionStatus,
        *,
        passed_tests: int,
        total_tests: int,
        tests: list[dict],
        execution_time_ms: float,
        message: str | None = None,
    ) -> bool:
        submission = self.session.exec(
            select(Submission)
            .where(Submission.id == submission_id)
            .with_for_update()
        ).first()
        if submission is None:
            raise ValueError(f"Submission {submission_id} does not exist")
        if submission.status not in {SubmissionStatus.PENDING, SubmissionStatus.RUNNING}:
            return False

        feedback = {
            "passed_tests": passed_tests,
            "total_tests": total_tests,
            "tests": tests,
        }
        if message:
            feedback["message"] = message
        score = round(passed_tests * 100 / total_tests) if total_tests else 0

        result = self.get_result(submission_id)
        if result is None:
            result = Result(
                submission_id=submission_id,
                score=score,
                ai_feedback=feedback,
                exec_time=execution_time_ms,
            )
        else:
            result.score = score
            result.ai_feedback = feedback
            result.exec_time = execution_time_ms
            result.updated_at = datetime.now(UTC)

        submission.status = status
        submission.updated_at = datetime.now(UTC)
        try:
            self.session.add(submission)
            self.session.add(result)
            self.session.commit()
            return True
        except Exception:
            self.session.rollback()
            raise

    def get_by_id(self, submission_id: UUID) -> Submission | None:
        return self.session.exec(select(Submission).where(Submission.id == submission_id)).first()

    def get_by_id_for_user(self, submission_id: UUID) -> Submission | None:
        query = select(Submission).where(Submission.id == submission_id)
        if self.user is not None and self.user.role != "admin":
            query = query.where(Submission.user_id == self.user.id)
        return self.session.exec(query).first()

    def update_status(self, submission_id: UUID, status: SubmissionStatus) -> Submission | None:
        submission = self.get_by_id(submission_id)
        if submission is None:
            return None
        submission.status = status
        submission.updated_at = datetime.now(UTC)
        try:
            self.session.add(submission)
            self.session.commit()
            self.session.refresh(submission)
            return submission
        except Exception:
            self.session.rollback()
            raise

    def get_problem(self, submission: Submission) -> Problem | None:
        return self.session.exec(select(Problem).where(Problem.id == submission.problem_id)).first()

    def get_result(self, submission_id: UUID) -> Result | None:
        return self.session.exec(select(Result).where(Result.submission_id == submission_id)).first()

    def upsert_result(
        self,
        submission_id: UUID,
        score: int,
        ai_feedback: dict,
        exec_time: float,
    ) -> Result:
        existing = self.get_result(submission_id)
        if existing is not None:
            existing.score = score
            existing.ai_feedback = ai_feedback
            existing.exec_time = exec_time
            existing.updated_at = datetime.now(UTC)
            result = existing
        else:
            result = Result(
                submission_id=submission_id,
                score=score,
                ai_feedback=ai_feedback,
                exec_time=exec_time,
            )
        try:
            self.session.add(result)
            self.session.commit()
            self.session.refresh(result)
            return result
        except Exception:
            self.session.rollback()
            raise

    def list_for_user(self) -> list[tuple]:
        query = (
            select(Submission, Problem, Result)
            .join(Problem, col(Problem.id) == col(Submission.problem_id))
            .join(Result, col(Result.submission_id) == col(Submission.id), isouter=True)
            .order_by(desc(Submission.created_at))
        )
        if self.user is not None and self.user.role != "admin":
            query = query.where(col(Submission.user_id) == self.user.id)
        return list(self.session.exec(query).all())

    def get_detail(self, submission_id: UUID) -> tuple[Submission, Problem, Result] | None:
        query = (
            select(Submission, Problem, Result)
            .join(Problem, col(Problem.id) == col(Submission.problem_id))
            .join(Result, col(Result.submission_id) == col(Submission.id), isouter=True)
            .where(col(Submission.id) == submission_id)
        )
        if self.user is not None and self.user.role != "admin":
            query = query.where(col(Submission.user_id) == self.user.id)
        row = self.session.exec(query).first()
        if row is None:
            return None
        return row
