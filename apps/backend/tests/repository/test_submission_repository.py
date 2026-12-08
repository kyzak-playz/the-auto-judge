from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.models.enums import SubmissionStatus, UserRole
from app.models.submission import Submission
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


def test_get_by_id_for_user_filters_student() -> None:
    session = MagicMock()
    session.exec.return_value = _ExecResult(first=None)
    user = SimpleNamespace(id=uuid4(), role=UserRole.STUDENT)

    SubmissionRepository(user, session).get_by_id_for_user(uuid4())

    query_text = str(session.exec.call_args.args[0]).lower()
    assert "submission.user_id" in query_text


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
