import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlmodel import Session, select

from app.models.enums import SubmissionStatus
from app.models.result import Result
from app.models.submission import Submission
from app.models.submission_outbox import SubmissionOutbox

logger = logging.getLogger(__name__)


class SubmissionOutboxService:
    @staticmethod
    def dispatch_due(
        session: Session,
        publish: Callable[..., object],
        *,
        batch_size: int = 100,
    ) -> int:
        now = datetime.now(UTC)
        events = session.exec(
            select(SubmissionOutbox)
            .where(
                SubmissionOutbox.dispatched_at.is_(None),
                SubmissionOutbox.next_attempt_at <= now,
            )
            .order_by(SubmissionOutbox.created_at)
            .with_for_update(skip_locked=True)
            .limit(batch_size)
        ).all()

        dispatched = 0
        for event in events:
            try:
                submission = session.get(Submission, event.submission_id)
                if submission is None:
                    raise ValueError(
                        f"Submission {event.submission_id} no longer exists"
                    )
                publish(
                    task_id=str(event.submission_id),
                    kwargs={
                        "submission_id": str(submission.id),
                        "source_code": submission.source_code,
                        "language": submission.language,
                        "test_case": event.payload["test_case"],
                    },
                )
                event.dispatched_at = now
                event.last_error = None
                dispatched += 1
            except Exception as exc:
                event.attempts += 1
                delay_seconds = min(2**event.attempts, 300)
                event.next_attempt_at = now + timedelta(seconds=delay_seconds)
                event.last_error = str(exc)[:4000]
                logger.exception(
                    "Could not dispatch submission %s; retrying in %s seconds",
                    event.submission_id,
                    delay_seconds,
                )

        session.commit()
        return dispatched

    @staticmethod
    def recover_stale(
        session: Session,
        *,
        stale_after_seconds: int = 900,
        max_recoveries: int = 3,
    ) -> int:
        now = datetime.now(UTC)
        cutoff = now - timedelta(seconds=stale_after_seconds)
        rows = session.exec(
            select(Submission, SubmissionOutbox)
            .join(SubmissionOutbox, SubmissionOutbox.submission_id == Submission.id)
            .where(
                Submission.status.in_(
                    [SubmissionStatus.PENDING, SubmissionStatus.RUNNING]
                ),
                Submission.updated_at <= cutoff,
            )
            .with_for_update(skip_locked=True)
        ).all()

        recovered = 0
        for submission, event in rows:
            if (
                submission.status == SubmissionStatus.PENDING
                and event.dispatched_at is None
            ):
                continue

            if event.recovery_count < max_recoveries:
                event.recovery_count += 1
                event.dispatched_at = None
                event.next_attempt_at = now
                submission.status = SubmissionStatus.PENDING
                submission.updated_at = now
                recovered += 1
                continue

            test_case = event.payload.get("test_case", {})
            total_tests = len(test_case.get("inputs", []))
            feedback = {
                "passed_tests": 0,
                "total_tests": total_tests,
                "tests": [],
                "message": "Judge task did not complete after repeated recovery attempts.",
            }
            result = session.exec(
                select(Result).where(Result.submission_id == submission.id)
            ).first()
            if result is None:
                result = Result(
                    submission_id=submission.id,
                    score=0,
                    ai_feedback=feedback,
                    exec_time=0,
                )
            else:
                result.score = 0
                result.ai_feedback = feedback
                result.exec_time = 0
                result.updated_at = now
            submission.status = SubmissionStatus.SYSTEM_ERROR
            submission.updated_at = now
            session.add(result)

        session.commit()
        return recovered

