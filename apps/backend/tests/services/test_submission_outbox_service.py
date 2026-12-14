from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.models.enums import SubmissionStatus
from app.services.submission_outbox_service import SubmissionOutboxService


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows

    def first(self):
        return None


def test_dispatch_due_marks_success_and_schedules_failed_delivery() -> None:
    successful = SimpleNamespace(
        submission_id=uuid4(),
        payload={"test_case": {"inputs": [], "fn_name": "solve", "outputs": []}},
        attempts=0,
        next_attempt_at=datetime.now(UTC),
        dispatched_at=None,
        last_error=None,
    )
    failed = SimpleNamespace(
        submission_id=uuid4(),
        payload={"test_case": {"inputs": [], "fn_name": "solve", "outputs": []}},
        attempts=0,
        next_attempt_at=datetime.now(UTC),
        dispatched_at=None,
        last_error=None,
    )
    session = MagicMock()
    session.exec.return_value = _Rows([successful, failed])
    session.get.side_effect = [
        SimpleNamespace(
            id=successful.submission_id,
            source_code="solve()",
            language="python",
        ),
        SimpleNamespace(
            id=failed.submission_id,
            source_code="solve()",
            language="python",
        ),
    ]
    published = []

    def publish(*, task_id, kwargs):
        published.append((task_id, kwargs))
        if task_id == str(failed.submission_id):
            raise RuntimeError("broker unavailable")

    dispatched = SubmissionOutboxService.dispatch_due(session, publish)

    assert dispatched == 1
    assert published[0][1] == {
        "submission_id": str(successful.submission_id),
        "source_code": "solve()",
        "language": "python",
        "test_case": successful.payload["test_case"],
    }
    assert successful.dispatched_at is not None
    assert successful.last_error is None
    assert failed.dispatched_at is None
    assert failed.attempts == 1
    assert failed.next_attempt_at > datetime.now(UTC)
    assert failed.last_error == "broker unavailable"
    session.commit.assert_called_once()


def test_recover_stale_submission_requeues_it() -> None:
    submission = SimpleNamespace(
        id=uuid4(),
        status=SubmissionStatus.RUNNING,
        updated_at=datetime.now(UTC) - timedelta(hours=1),
    )
    event = SimpleNamespace(
        submission_id=submission.id,
        payload={"test_case": {"inputs": [[]]}},
        recovery_count=0,
        dispatched_at=datetime.now(UTC) - timedelta(hours=1),
        next_attempt_at=datetime.now(UTC),
    )
    session = MagicMock()
    session.exec.return_value = _Rows([(submission, event)])

    recovered = SubmissionOutboxService.recover_stale(session)

    assert recovered == 1
    assert submission.status == SubmissionStatus.PENDING
    assert event.recovery_count == 1
    assert event.dispatched_at is None
    session.commit.assert_called_once()


def test_recover_stale_submission_records_terminal_system_error() -> None:
    submission = SimpleNamespace(
        id=uuid4(),
        status=SubmissionStatus.RUNNING,
        updated_at=datetime.now(UTC) - timedelta(hours=1),
    )
    event = SimpleNamespace(
        submission_id=submission.id,
        payload={"test_case": {"inputs": [[], []]}},
        recovery_count=3,
        dispatched_at=datetime.now(UTC) - timedelta(hours=1),
        next_attempt_at=datetime.now(UTC),
    )
    session = MagicMock()
    session.exec.side_effect = [
        _Rows([(submission, event)]),
        _Rows([]),
    ]

    recovered = SubmissionOutboxService.recover_stale(session)

    assert recovered == 0
    assert submission.status == SubmissionStatus.SYSTEM_ERROR
    result = next(
        call.args[0]
        for call in session.add.call_args_list
        if hasattr(call.args[0], "ai_feedback")
    )
    assert result.ai_feedback["total_tests"] == 2
    assert result.ai_feedback["message"]
    session.commit.assert_called_once()
