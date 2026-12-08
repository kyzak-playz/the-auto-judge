from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlmodel import Session

from app.core.database import get_session
from app.core.deps import get_current_user
from app.exceptions import HTTPException
from app.schemas.auth_schema import AuthenticatedUser
from app.schemas.submit_schema import SubmissionDetailSchema, SubmissionListItemSchema
from app.services.submission_service import SubmissionService

router = APIRouter()


@router.get(
    "/",
    tags=["Submissions"],
    status_code=status.HTTP_200_OK,
    response_model=list[SubmissionListItemSchema],
)
def get_submissions(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[SubmissionListItemSchema]:
    try:
        return SubmissionService(user, session).list_submissions()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status=500, message="Failed to retrieve submissions.", code="SUBMISSIONS_RETRIEVAL_FAILED") from exc


@router.get(
    "/{submission_id}",
    tags=["Submissions"],
    status_code=status.HTTP_200_OK,
    response_model=SubmissionDetailSchema,
)
def get_submission(
    submission_id: str,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> SubmissionDetailSchema:
    try:
        submission_uuid = UUID(submission_id)
    except ValueError as exc:
        raise HTTPException(status=400, message="Invalid submission_id.", code="INVALID_SUBMISSION_ID") from exc
    try:
        return SubmissionService(user, session).get_submission(submission_uuid)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status=500, message="Failed to retrieve submission.", code="SUBMISSION_RETRIEVAL_FAILED") from exc
