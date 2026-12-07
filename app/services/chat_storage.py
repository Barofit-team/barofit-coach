from app.repositories.ownership import MOCK_USER_ID

from app.agent.persistent_session import (
    PersistentSessionManager,
)

from app.schemas.routine import RoutineCard


def save_chat_turn(
    manager,
    session,
    question,
    answer,
    recommended_routines=None,
    usage_request_id=None,
    idempotency_completion=None,
    *,
    user_id=MOCK_USER_ID,
):

    # 모든 카드 데이터를 저장 전에 검증
    cards = [
        RoutineCard.model_validate(card)
        for card in (
            recommended_routines or []
        )
    ]

    if isinstance(
        manager,
        PersistentSessionManager,
    ):

        manager.append_turn(
            session=session,
            question=question,
            answer=answer,
            recommended_routines=cards,
            usage_request_id=usage_request_id,
            idempotency_completion=idempotency_completion,
            user_id=user_id,
        )

        return

    if (
        usage_request_id is not None
        or idempotency_completion is not None
    ):

        raise RuntimeError(
            "Usage reservation requires persistence"
        )

    if user_id != MOCK_USER_ID:

        raise RuntimeError(
            "Authenticated sessions require persistence"
        )

    # 기존 메모리 모드 유지
    manager.append_turn(
        session=session,
        question=question,
        answer=answer,
    )

    if cards and session.messages:

        session.messages[-1] = (
            session.messages[-1].model_copy(
                update={
                    "response_type":
                        "routine_recommendation",

                    "recommended_routines": [
                        card.model_copy(deep=True)
                        for card in cards
                    ],
                }
            )
        )
