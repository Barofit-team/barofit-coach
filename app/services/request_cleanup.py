from datetime import datetime, timezone


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def finalize_failed_request(
    database,
    user_id,
    key,
    attempt_id,
    usage_request_id=None,
):

    timestamp = utc_now()

    with database.connection() as conn:

        conn.execute("BEGIN IMMEDIATE")

        # 현재 실행권을 가진 요청만 실패 처리
        row = conn.execute(
            """
            SELECT status, attempt_id
            FROM chat_idempotency_requests
            WHERE user_id = ?
              AND idempotency_key = ?
            """,
            (user_id, key),
        ).fetchone()

        if row is None:
            return False

        if row["attempt_id"] != attempt_id:
            return False

        # 정상 완료된 요청은 수정하지 않음
        if row["status"] == "completed":
            return False

        if row["status"] not in (
            "processing",
            "failed",
            "deleted",
        ):
            return False

        if usage_request_id is not None:

            conn.execute(
                """
                UPDATE chat_usage_requests
                SET status = 'released',
                    updated_at = ?
                WHERE request_id = ?
                  AND user_id = ?
                  AND status = 'reserved'
                """,
                (
                    timestamp,
                    str(usage_request_id),
                    user_id,
                ),
            )

        conn.execute(
            """
            UPDATE chat_idempotency_requests
            SET status = 'failed',
                updated_at = ?
            WHERE user_id = ?
              AND idempotency_key = ?
              AND attempt_id = ?
              AND status = 'processing'
            """,
            (
                timestamp,
                user_id,
                key,
                attempt_id,
            ),
        )

        return True


def recover_pending_requests(
    database,
    include_idempotency=False,
):

    timestamp = utc_now()

    # 서버 독점 잠금을 보유한 상태에서만 호출
    with database.connection() as conn:

        conn.execute("BEGIN IMMEDIATE")

        usage = conn.execute(
            """
            UPDATE chat_usage_requests
            SET status = 'released',
                updated_at = ?
            WHERE status = 'reserved'
            """,
            (timestamp,),
        ).rowcount

        requests = 0

        if include_idempotency:

            requests = conn.execute(
                """
                UPDATE chat_idempotency_requests
                SET status = 'failed',
                    updated_at = ?
                WHERE status = 'processing'
                """,
                (timestamp,),
            ).rowcount

        return {
            "usage": usage,
            "requests": requests,
        }
