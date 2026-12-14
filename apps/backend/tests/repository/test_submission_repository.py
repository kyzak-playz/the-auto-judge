from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.models.enums import SubmissionStatus, UserRole
from app.models.submission import Submission
from app.models.submission_outbox import SubmissionOutbox
from app.repository.submission_repository import SubmissionRepository


class _ExecResult:
    def __init__(self, first=None, rows=None):
        self._first = first
        self._rows = rows or []

    def first(self):
        return self._first

    def all(self):
        return self._rows


def test_create_submission_commits_and_refreshes() -> None:
    session = MagicMock()
    user = SimpleNamespace(id=uuid4(), role=UserRole.STUDENT)
    repository = SubmissionRepository(user, session)
    submission = Submission(
        user_id=user.id,
        problem_id=uuid4(),
        source_code="def solve(): pass",
        language="python",
    )

    assert repository.create(submission) is submission
    session.add.assert_called_once_with(submission)
    session.commit.assert_called_once()
    session.refresh.assert_called_once_with(submission)


def test_create_with_outbox_commits_submission_and_event_together() -> None:
    session = MagicMock()
    user = SimpleNamespace(id=uuid4(), role=UserRole.STUDENT)
    repository = SubmissionRepository(user, session)
    submission = Submission(
        user_id=user.id,
        problem_id=uuid4(),
        source_code="def solve(): pass",
        language="python",
    )
    payload = {
        "test_case": {"inputs": [], "fn_name": "solve", "outputs": []},
    }

    assert repository.create_with_outbox(submission, payload) is submission

    assert session.add.call_count == 2
    outbox = session.add.call_args_list[1].args[0]
    assert isinstance(outbox, SubmissionOutbox)
    assert outbox.submission_id == submission.id
    assert outbox.payload == payload
    session.commit.assert_called_once()
    session.refresh.assert_called_once_with(submission)


def test_submission_status_enum_uses_database_labels() -> None:
    labels = Submission.__table__.c.status.type.enums

    assert "pending" in labels
    assert "system_error" in labels


def test_get_by_id_for_user_filters_student() -> None:
    session = MagicMock()
    session.exec.return_value = _ExecResult(first=None)
    user = SimpleNamespace(id=uuid4(), role=UserRole.STUDENT)

    SubmissionRepository(user, session).get_by_id_for_user(uuid4())

    query_text = str(session.exec.call_args.args[0]).lower()
    assert "submission.user_id" in query_text


def test_get_detail_keeps_submissions_without_a_result() -> None:
    session = MagicMock()
    session.exec.return_value = _ExecResult(first=(object(), object(), None))
    repository = SubmissionRepository(
        SimpleNamespace(id=uuid4(), role=UserRole.STUDENT),
        session,
    )

    assert repository.get_detail(uuid4()) is not None
    query_text = str(session.exec.call_args.args[0]).lower()
    assert "left outer join result" in query_text


def test_update_status_changes_submission() -> None:
    session = MagicMock()
    submission = Submission(
        user_id=uuid4(),
        problem_id=uuid4(),
        source_code="def solve(): pass",
        language="python",
    )
    repository = SubmissionRepository(SimpleNamespace(role=UserRole.ADMIN), session)
    repository.get_by_id = MagicMock(return_value=submission)

    result = repository.update_status(submission.id, SubmissionStatus.RUNNING)

    assert result is submission
    assert submission.status == SubmissionStatus.RUNNING
    session.commit.assert_called_once()
