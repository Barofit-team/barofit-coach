from app.security.credential_context import (
    bind_backend_credentials,
)


class CredentialCleanupMiddleware:

    def __init__(self, app):

        self.app = app

    async def __call__(
        self,
        scope,
        receive,
        send,
    ):

        if scope["type"] != "http":

            await self.app(
                scope,
                receive,
                send,
            )

            return

        # 요청 시작 시 기존 인증 컨텍스트 차단
        with bind_backend_credentials(None):

            try:

                await self.app(
                    scope,
                    receive,
                    send,
                )

            finally:

                # REST 및 SSE 처리 종료 후 참조 제거
                state = scope.get("state", {})

                state.pop(
                    "backend_credentials",
                    None,
                )
