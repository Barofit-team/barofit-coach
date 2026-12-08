from fastapi import HTTPException

from app.agent.persistent_session import (
    PersistentSessionManager,
)

from app.repositories.ownership import (
    MOCK_USER_ID,
    has_ownership_schema,
)


def session_scope(manager, user_id):

    if isinstance(
        manager,
        PersistentSessionManager,
    ):

        if user_id != MOCK_USER_ID:

            with manager.repository.database.connection() as conn:

                if not has_ownership_schema(conn):

                    raise HTTPException(
                        status_code=503,
                        detail="Ownership schema required",
                    )

        return {"user_id": user_id}

    if user_id != MOCK_USER_ID:

        raise HTTPException(
            status_code=503,
            detail="Authenticated sessions require persistence",
        )

    # 기존 메모리 기반 세션의 호출 규격 유지
    return {}
