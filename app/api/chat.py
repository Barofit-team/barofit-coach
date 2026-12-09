from fastapi import Request

from app.api.backend_agent_dependencies import (
    get_authenticated_backend_factory,
    validate_backend_agent_mode,
    get_authenticated_coaching_generator,
    validate_coaching_generator_mode,
)

from app.agent.authenticated_streaming_agent import (
    AuthenticatedStreamingAgent,
)

from app.security.credential_context import (
    bind_backend_credentials,
)

from app.api.request_identity import get_request_user_id
from app.api.session_scope import session_scope

import sqlite3
from app.repositories.database import DB_ERRORS

from fastapi import Header

from app.api.idempotency_helpers import (
    begin_request_execution,
    replay_sse,
    finalize_request,
)

from app.services.error_policy import (
    build_error_detail,
)

from uuid import UUID

from fastapi import Query
from app.agent.persistent_session import PersistentSessionManager

from app.agent.session_factory import get_configured_session_manager
from app.services.chat_storage import save_chat_turn
from fastapi import APIRouter, Depends, HTTPException, Response, status
from app.config import get_settings
from app.agent.factory import create_coaching_agent as AgentOrchestrator
from app.agent.session import SessionManager, SessionNotFoundError, SessionCapacityError, SessionBusyError, session_manager
from app.schemas.chat import ChatRequest, ChatResponse, SessionResponse, SessionHistoryResponse

def require_local_mock():
    settings = get_settings()

    # 승인된 로컬 Mock 환경
    if settings.app_env == "local" and settings.use_mock_api:
        return

    # 실제 Backend 연결 환경은 별도 검증
    if (
        settings.app_env == "local"
        and not settings.use_mock_api
        and getattr(settings, "enable_live_backend", False)
    ):

        from app.api.backend_agent_dependencies import (
            validate_live_execution,
        )

        validate_live_execution(settings)

        return

    raise HTTPException(
        status_code=403,
        detail="Chat API is restricted to approved environments",
    )
router = APIRouter(prefix='/api/v1/chat', tags=['Chat'], dependencies=[Depends(require_local_mock)])

async def get_session_manager() -> SessionManager:
    return get_configured_session_manager()

def create_session_or_raise(
    manager: SessionManager,
    user_id="mock-user",
):
    try:
        return manager.create_session(
            **session_scope(manager, user_id)
        )
    except SessionCapacityError:
        raise HTTPException(status_code=503, detail='Session capacity reached') from None

@router.post('', response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    http_request: Request,
    manager: SessionManager = Depends(get_session_manager),
    user_id: str = Depends(get_request_user_id),
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
    ),
    backend_factory=Depends(
        get_authenticated_backend_factory
    ),
    response_generator=Depends(
        get_authenticated_coaching_generator
    ),
):

    validate_backend_agent_mode(backend_factory)

    validate_coaching_generator_mode(
        backend_factory,
        response_generator,
    )

    generator_kwargs = (
        {"response_generator": response_generator}
        if response_generator is not None
        else {}
    )

    session_scope(manager, user_id)

    service = resolve_usage_service(
        manager,
        user_id=user_id,
    )

    execution = begin_request_execution(
        manager,
        request,
        idempotency_key,
        user_id=user_id,
    )

    if execution.is_replay:
        return execution.response

    usage_request_id = None

    try:

        session_id = execution.resolve_session_id(
            request.session_id
        )

        # 기존 세션의 유효성을 먼저 검사
        if session_id is not None:
            manager.get_session(
                session_id,
                **session_scope(manager, user_id),
            )

        # LLM 호출 전 사용량 예약
        usage_request_id = reserve_usage(
            service,
            "rest",
        )

        if session_id is None:

            session = create_session_or_raise(manager, user_id)
            session_id = session.session_id

        execution.bind_session(session_id)

        async with manager.use_session(
            session_id,
            **session_scope(manager, user_id),
        ) as session:

            history = manager.get_context(session)

            agent = (
                AgentOrchestrator(
                    backend_factory=backend_factory,
                    **generator_kwargs,
                )
                if backend_factory is not None
                else AgentOrchestrator()
            )

            with bind_backend_credentials(
                getattr(
                    http_request.state,
                    "backend_credentials",
                    None,
                )
            ):

                result = await agent.run(
                    question=request.message,
                    history=history,
                )

            cards = getattr(
                result,
                "recommended_routines",
                [],
            )

            response = ChatResponse(
                session_id=session_id,
                answer=result.answer,
                tools_used=result.tools_used,
                iterations=result.iterations,
                success=result.success,
                mock_mode=get_settings().use_mock_api,
                mock_llm=get_settings().use_mock_llm,
                error=result.error,
                recommended_routines=cards,
                response_type=(
                    "routine_recommendation"
                    if cards else "text"
                ),
            )

            if result.success:

                save_chat_turn(
                    manager=manager,
                    user_id=user_id,
                    session=session,
                    question=request.message,
                    answer=response.answer,
                    recommended_routines=cards,
                    usage_request_id=usage_request_id,
                    idempotency_completion=execution.completion(
                        response
                    ),
                )

            return response

    except SessionCapacityError:

        raise HTTPException(
            status_code=503,
            detail="Session capacity reached",
        ) from None

    except SessionNotFoundError:

        raise HTTPException(
            status_code=404,
            detail="Session not found or expired",
        ) from None

    except DB_ERRORS:

        raise HTTPException(
            status_code=503,
            detail=build_error_detail(
                "storage_unavailable"
            ),
        ) from None

    finally:

        finalize_request(
            execution,
            service,
            usage_request_id,
        )

@router.post('/sessions', response_model=SessionResponse, status_code=status.HTTP_201_CREATED)
async def create_session(
    manager: SessionManager = Depends(get_session_manager),
    user_id: str = Depends(get_request_user_id),
):
    session = create_session_or_raise(manager, user_id)
    return manager.describe_session(
        session.session_id,
        **session_scope(manager, user_id),
    )

@router.get(
    '/sessions/{session_id}',
    response_model=SessionHistoryResponse,
)
async def get_session(
    session_id: UUID,
    manager: SessionManager = Depends(get_session_manager),
    user_id: str = Depends(get_request_user_id),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    try:
        if isinstance(manager, PersistentSessionManager):
            return manager.get_history(
                session_id,
                limit=limit,
                offset=offset,
                **session_scope(manager, user_id),
            )

        # 기존 메모리 모드의 응답 호환성 유지
        history = manager.get_history(session_id)

        return history.model_copy(
            update={
                "messages": history.messages[
                    offset:offset + limit
                ],
            }
        )

    except SessionNotFoundError:
        raise HTTPException(
            status_code=404,
            detail='Session not found or expired',
        ) from None


@router.delete('/sessions/{session_id}', status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_session(
    session_id: UUID,
    manager: SessionManager = Depends(get_session_manager),
    user_id: str = Depends(get_request_user_id),
):
    try:
        manager.delete_session(
            session_id,
            **session_scope(manager, user_id),
        )
    except SessionNotFoundError:
        raise HTTPException(status_code=404, detail='Session not found or expired') from None
    except SessionBusyError:
        raise HTTPException(status_code=409, detail='Session is currently busy') from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# STEP 25: SSE Streaming API
import asyncio
import logging

logger = logging.getLogger(__name__)

from contextlib import aclosing

from fastapi.responses import StreamingResponse

from app.agent.streaming_agent import StreamingCoachingAgent
from app.schemas.stream import encode_sse
from app.schemas.routine import RoutineCard


@router.post(
    "/stream",
    response_class=StreamingResponse,
)
async def chat_stream(
    request: ChatRequest,
    http_request: Request,
    manager: SessionManager = Depends(get_session_manager),
    user_id: str = Depends(get_request_user_id),
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
    ),
    backend_factory=Depends(
        get_authenticated_backend_factory
    ),
    response_generator=Depends(
        get_authenticated_coaching_generator
    ),
):

    settings = get_settings()

    if not settings.use_mcp_tools:
        raise HTTPException(
            status_code=403,
            detail="Streaming requires MCP mode",
        )

    validate_backend_agent_mode(backend_factory)

    validate_coaching_generator_mode(
        backend_factory,
        response_generator,
    )

    generator_kwargs = (
        {"response_generator": response_generator}
        if response_generator is not None
        else {}
    )

    session_scope(manager, user_id)

    service = resolve_usage_service(
        manager,
        user_id=user_id,
    )

    execution = begin_request_execution(
        manager,
        request,
        idempotency_key,
        user_id=user_id,
    )

    if execution.is_replay:

        return StreamingResponse(
            replay_sse(execution.response),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "X-Idempotency-Replayed": "true",
            },
        )

    usage_request_id = None

    try:

        session_id = execution.resolve_session_id(
            request.session_id
        )

        if session_id is not None:
            manager.get_session(
                session_id,
                **session_scope(manager, user_id),
            )

        # HTTP 응답 시작 전에 사용량 제한 검사
        usage_request_id = reserve_usage(
            service,
            "sse",
        )

        if session_id is None:

            session = create_session_or_raise(manager, user_id)
            session_id = session.session_id

        execution.bind_session(session_id)

    except SessionCapacityError:

        finalize_request(
            execution,
            service,
            usage_request_id,
        )

        raise HTTPException(
            status_code=503,
            detail="Session capacity reached",
        ) from None

    except SessionNotFoundError:

        finalize_request(
            execution,
            service,
            usage_request_id,
        )

        raise HTTPException(
            status_code=404,
            detail="Session not found or expired",
        ) from None

    except BaseException:

        finalize_request(
            execution,
            service,
            usage_request_id,
        )

        raise

    async def event_stream():

        try:

            async with manager.use_session(
                session_id,
                **session_scope(manager, user_id),
            ) as session:

                yield encode_sse(
                    "start",
                    {
                        "session_id": str(session_id),
                    },
                )

                history = manager.get_context(session)

                agent = (
                    AuthenticatedStreamingAgent(
                        backend_factory,
                        **generator_kwargs,
                    )
                    if backend_factory is not None
                    else StreamingCoachingAgent()
                )

                with bind_backend_credentials(
                    getattr(
                        http_request.state,
                        "backend_credentials",
                        None,
                    )
                ):

                    async with aclosing(
                        agent.stream(
                            request.message,
                            history=history,
                        )
                    ) as events:

                        async for event, data in events:

                            if event == "error":

                                detail = build_error_detail(
                                    data.get("code", "internal_error")
                                )

                                yield encode_sse(
                                    "error",
                                    detail,
                                )
                                return

                            if event != "done":

                                yield encode_sse(
                                    event,
                                    data,
                                )
                                continue

                            # 정상 완료된 답변만 저장
                            cards = [
                                RoutineCard.model_validate(card)
                                for card in data[
                                    "recommended_routines"
                                ]
                            ]

                            response_type = (
                                "routine_recommendation"
                                if cards
                                else "text"
                            )

                            response = ChatResponse(
                                session_id=session_id,
                                answer=data["answer"],
                                tools_used=data["tools_used"],
                                iterations=1,
                                success=True,
                                mock_mode=settings.use_mock_api,
                                mock_llm=settings.use_mock_llm,
                                error=None,
                                response_type=response_type,
                                recommended_routines=cards,
                            )

                            save_chat_turn(
                                manager=manager,
                                user_id=user_id,
                                session=session,
                                question=request.message,
                                answer=response.answer,
                                recommended_routines=cards,
                                usage_request_id=usage_request_id,
                                idempotency_completion=execution.completion(
                                    response
                                ),
                            )

                            if cards:

                                yield encode_sse(
                                    "routine_cards",
                                    {
                                        "recommended_routines": [
                                            card.model_dump(
                                                mode="json"
                                            )
                                            for card in cards
                                        ]
                                    },
                                )

                            yield encode_sse(
                                "done",
                                response.model_dump(
                                    mode="json"
                                ),
                            )

                            return

        except asyncio.CancelledError:
            raise

        except SessionCapacityError:
            yield encode_sse(
                "error",
                {
                    "code": "session_capacity",
                    "message": "현재 요청이 많아요. 다시 시도해 주세요.",
                },
            )

        except SessionNotFoundError:

            yield encode_sse(
                "error",
                {
                    "code": "session_not_found",
                    "message": "대화 세션이 만료됐어요.",
                },
            )

        except DB_ERRORS as exc:

            logger.warning("Chat stream DB error: exc=%s(%s)", type(exc).__name__, exc)
            yield encode_sse(
                "error",
                build_error_detail(
                    "storage_unavailable"
                ),
            )

        except Exception as exc:

            logger.warning("Chat stream unexpected error: exc=%s(%s)", type(exc).__name__, exc)
            yield encode_sse(
                "error",
                {
                    "code": "stream_failed",
                    "message": "스트리밍 응답에 실패했어요.",
                },
            )

    return UsageStreamingResponse(
        event_stream(),
        usage_service=service,
        usage_request_id=usage_request_id,
        request_execution=execution,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# STEP 26: Conversation history


from app.schemas.chat import (
    SessionListResponse,
)


@router.get(
    "/sessions",
    response_model=SessionListResponse,
)
async def list_chat_sessions(
    user_id: str = Depends(get_request_user_id),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    manager: SessionManager = Depends(get_session_manager),
):

    # 전체 대화 목록은 영속성 모드에서 제공
    if not isinstance(
        manager,
        PersistentSessionManager,
    ):
        raise HTTPException(
            status_code=403,
            detail="Session listing requires persistence mode",
        )

    result = manager.list_sessions(
        limit=limit,
        offset=offset,
        **session_scope(manager, user_id),
    )

    return SessionListResponse.model_validate(
        result
    )


# STEP 27: Weekly usage API
from app.schemas.usage import UsageStatusResponse
from app.api.usage_helpers import (
    resolve_usage_service,
    reserve_usage,
    release_pending_usage,
    UsageStreamingResponse,
)


@router.get(
    "/usage",
    response_model=UsageStatusResponse,
)
async def get_chat_usage(
    manager: SessionManager = Depends(get_session_manager),
    user_id: str = Depends(get_request_user_id),
):

    session_scope(manager, user_id)

    service = resolve_usage_service(
        manager,
        user_id=user_id,
    )

    if service is None:

        raise HTTPException(
            status_code=403,
            detail="Weekly usage limits are disabled",
        )

    return service.get_status()
