from uuid import UUID


MOCK_USER_ID = "mock-user"


def validate_owner_id(user_id):

    # 기존 Mock 사용자와 인증된 UUID만 허용
    if user_id == MOCK_USER_ID:
        return user_id

    if not isinstance(user_id, str):
        raise ValueError("Invalid owner ID")

    try:

        normalized = str(UUID(user_id))

    except (ValueError, TypeError, AttributeError):

        raise ValueError(
            "Invalid owner ID"
        ) from None

    if normalized != user_id:

        raise ValueError(
            "Non-canonical owner ID"
        )

    return normalized


def has_ownership_schema(connection):

    version = connection.execute(
        "PRAGMA user_version"
    ).fetchone()[0]

    return version == 4


def owner_condition(connection, user_id):

    user_id = validate_owner_id(user_id)

    if has_ownership_schema(connection):

        return "user_id = ?", (user_id,)

    # 기존 DB에는 실제 인증 사용자 접근 금지
    if user_id != MOCK_USER_ID:

        raise RuntimeError(
            "Ownership schema is required"
        )

    return "1 = 1", ()


def find_owned_session(
    connection,
    session_id,
    user_id,
):

    condition, parameters = owner_condition(
        connection,
        user_id,
    )

    # 사용자 소유권과 세션 ID를 함께 검사
    return connection.execute(
        f"""
        SELECT *
        FROM chat_sessions
        WHERE session_id = ?
          AND {condition}
        """,
        (str(session_id), *parameters),
    ).fetchone()
