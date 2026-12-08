import asyncio

from app.agent.authenticated_agent import (
    AuthenticatedCoachingAgent,
)

from app.security.credential_context import (
    require_backend_credentials,
    require_credential_lease,
)

from app.security.auth_policy import (
    AuthenticationError,
)


CHUNK_SIZE = 64


class AuthenticatedStreamingAgent:

    def __init__(
        self,
        backend_factory,
        *,
        response_generator=None,
    ):

        self._agent = AuthenticatedCoachingAgent(
            backend_factory,
            response_generator=response_generator,
        )

    async def stream(self, question, history=None):

        try:

            credentials = require_backend_credentials()
            lease = require_credential_lease()

            def verify_context():

                if require_backend_credentials() is not credentials:

                    raise AuthenticationError(
                        "Streaming credential mismatch"
                    )

                if require_credential_lease() is not lease:

                    raise AuthenticationError(
                        "Streaming credential lease mismatch"
                    )

            yield "status", {
                "stage": "connecting",
                "message": "운동 데이터에 연결하고 있어요.",
            }

            yield "status", {
                "stage": "fetching_data",
                "message": "운동 기록을 확인하고 있어요.",
            }

            verify_context()

            result = await self._agent.run(
                question,
                history=history,
            )

            if not result.success:

                yield "error", {
                    "code": result.error or "internal_error",
                }

                return

            # 조회 완료 후 인증 정보 재검증
            verify_context()

            yield "status", {
                "stage": "generating",
                "message": "운동 코칭 답변을 준비했어요.",
            }

            answer = result.answer

            for index in range(
                0,
                len(answer),
                CHUNK_SIZE,
            ):

                # 스트리밍 도중 취소 및 인증 만료 확인
                await asyncio.sleep(0)

                verify_context()

                yield "delta", {
                    "text": answer[
                        index:index + CHUNK_SIZE
                    ],
                }

            verify_context()

            yield "done", {
                "answer": answer,
                "tools_used": result.tools_used,
                "recommended_routines": [
                    card.model_dump(mode="json")
                    for card in result.recommended_routines
                ],
                "success": True,
                "mock_mode": result.mock_mode,
                "mock_llm": True,
            }

        except asyncio.CancelledError:

            # 연결 종료 시 취소를 그대로 전파
            raise

        except AuthenticationError:

            yield "error", {
                "code": "authentication_failed",
            }

        except Exception:

            yield "error", {
                "code": "internal_error",
            }
