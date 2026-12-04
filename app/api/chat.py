from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response,
    status,
)

from app.config import get_settings

from app.agent.coaching_agent import (
    CoachingAgent as AgentOrchestrator,
)

from app.agent.session import (
    SessionManager,
    SessionNotFoundError,
    SessionCapacityError,
    SessionBusyError,
    session_manager,
)

from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    SessionResponse,
    SessionHistoryResponse,
)


def require_local_mock():
    settings = get_settings()

    if (
        settings.app_env != "local"
        or not settings.use_mock_api
        or not settings.use_mock_llm
    ):
        raise HTTPException(
            status_code=403,
            detail="Chat API is restricted to local mock mode",
        )


router = APIRouter(
    prefix="/api/v1/chat",
    tags=["Chat"],
    dependencies=[
        Depends(require_local_mock)
    ],
)


def get_session_manager() -> SessionManager:
    return session_manager


def create_session_or_raise(
    manager: SessionManager,
):

    try:
        return manager.create_session()

    except SessionCapacityError:
        raise HTTPException(
            status_code=503,
            detail="Session capacity reached",
        ) from None


@router.post(
    "",
    response_model=ChatResponse,
)
async def chat(
    request: ChatRequest,
    manager: SessionManager = Depends(
        get_session_manager
    ),
):

    session_id = request.session_id

    if session_id is None:
        session = create_session_or_raise(
            manager
        )

        session_id = session.session_id

    try:
        async with manager.use_session(
            session_id
        ) as session:

            history = manager.get_context(
                session
            )

            agent = AgentOrchestrator()

            result = await agent.run(
                question=request.message,
                history=history,
            )

            if result.success:
                manager.append_turn(
                    session=session,
                    question=request.message,
                    answer=result.answer,
                )

            return ChatResponse(
                session_id=session_id,
                answer=result.answer,
                tools_used=result.tools_used,
                iterations=result.iterations,
                success=result.success,
                mock_mode=True,
                mock_llm=True,
                error=result.error,
            )

    except SessionNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Session not found or expired",
        ) from None


@router.post(
    "/sessions",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_session(
    manager: SessionManager = Depends(
        get_session_manager
    ),
):

    session = create_session_or_raise(
        manager
    )

    return manager.describe_session(
        session.session_id
    )


@router.get(
    "/sessions/{session_id}",
    response_model=SessionHistoryResponse,
)
async def get_session(
    session_id: UUID,
    manager: SessionManager = Depends(
        get_session_manager
    ),
):

    try:
        return manager.get_history(
            session_id
        )

    except SessionNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Session not found or expired",
        ) from None


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_session(
    session_id: UUID,
    manager: SessionManager = Depends(
        get_session_manager
    ),
):

    try:
        manager.delete_session(
            session_id
        )

    except SessionNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Session not found or expired",
        ) from None

    except SessionBusyError:
        raise HTTPException(
            status_code=409,
            detail="Session is currently busy",
        ) from None

    return Response(
        status_code=status.HTTP_204_NO_CONTENT
    )
