import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, WebSocket, WebSocketDisconnect, status
from sqlmodel import Session

from app.core.database import get_session
from app.core.deps import get_current_user
from app.exceptions import HTTPException
from app.models.submission import Submission
from app.models.user import User
from app.schemas.auth_schema import AuthenticatedUser
from app.schemas.submit_schema import (
    SubmissionStartSchema,
    SubmitSchema,
)
from app.services.submission_service import SubmissionService

router = APIRouter()
_PROGRESS_POLL_INTERVAL_SECONDS = 0.25


@router.post("/", tags=["Submissions"], status_code=status.HTTP_202_ACCEPTED, response_model=SubmissionStartSchema)
async def submit(
    payload: Annotated[SubmitSchema, Body(description="The submission payload")],
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> SubmissionStartSchema:
    try:
        return SubmissionService(user, session).submit(payload)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status=500, message="Failed to create submission.", code="SUBMISSION_CREATE_FAILED") from exc


@router.websocket("/{submission_id}/ws")
async def submission_updates(
    websocket: WebSocket,
    submission_id: str,
    token: str | None = Query(default=None),
) -> None:
    await websocket.accept()
    try:
        submission_uuid = UUID(submission_id)
    except ValueError:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    token_payload = SubmissionService.decode_socket_token_for_submission(
        submission_uuid,
        token,
    )
    if token_payload is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    try:
        # Use a separate session for the WebSocket connection to avoid conflicts with the main session.
        from app.core.database import engine

        # Check later why it is necessary to use a separate session for the WebSocket connection.
        # It might be due to the fact that the main session is used in the HTTP request context,
        # and using it in the WebSocket context could lead to issues with session management or transaction handling.
        with Session(engine) as websocket_session:
            submission = websocket_session.get(Submission, submission_uuid)
            if (
                submission is None
                or str(submission.user_id) != str(token_payload["user_id"])
            ):
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                return

            user_record = websocket_session.get(User, submission.user_id)
            if user_record is None:
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                return

            user = AuthenticatedUser.model_validate(user_record)
            service = SubmissionService(user, session=websocket_session)

            while True:
                status_payload = service.get_status(submission_uuid)
                if status_payload:
                    await websocket.send_json(status_payload)
                    if status_payload["status"] == "completed":
                        await service.persist_final_result(submission_uuid)
                        await websocket.close()
                        return
                await asyncio.sleep(_PROGRESS_POLL_INTERVAL_SECONDS)
    except WebSocketDisconnect:
        return
