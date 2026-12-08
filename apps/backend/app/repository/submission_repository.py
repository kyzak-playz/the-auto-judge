from datetime import UTC, datetime
from uuid import UUID

from sqlmodel import Session, desc, select

from app.models.enums import SubmissionStatus
from app.models.problem import Problem
from app.models.result import Result
from app.models.submission import Submission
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
            .join(Problem, Problem.id == Submission.problem_id)
            .join(Result, Result.submission_id == Submission.id, isouter=True)
            .order_by(desc(Submission.created_at))
        )
        if self.user is not None and self.user.role != "admin":
            query = query.where(Submission.user_id == self.user.id)
        return list(self.session.exec(query).all())

    def get_detail(self, submission_id: UUID) -> tuple[Submission, Problem, Result] | None:
        query = (
            select(Submission, Problem, Result)
             #Later upgrade models to sqlmodel 2.0 and use selectinload for better performance
             # for now, leave it as is and ignore the performance issue since we don't have many submissions as well as pylance errors with selectinload
            .join(Problem, Problem.id == Submission.problem_id)
            .join(Result, Result.submission_id == Submission.id)
            .where(Submission.id == submission_id)
        )
        if self.user is not None and self.user.role != "admin":
            query = query.where(Submission.user_id == self.user.id)
        row = self.session.exec(query).first()
        if row is None:
            return None
        return row
