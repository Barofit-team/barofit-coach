import asyncio
import json

import httpx
import pytest

from app.security.credential_context import (
    bind_backend_credentials,
    get_current_credentials,
)

from app.services.backend_coaching.llm_prompt_builder import (
    build_coaching_prompt,
)

from app.clients.exceptions import (
    BarofitAuthenticationError,
)

from services.mcp.authenticated_client import (
    open_authenticated_mcp,
)

from tests.unit.test_secure_backend import (
    make_credentials,
    make_client,
    TOKEN_A,
    TOKEN_B,
)


TOMORROW = "get_tomorrow_coaching"


@pytest.mark.asyncio
async def test_concurrent_user_projection_isolation():

    first = make_credentials(TOKEN_A)
    second = make_credentials(TOKEN_B)

    ready_first = asyncio.Event()
    ready_second = asyncio.Event()

    observed = []

    async def worker(
        credentials,
        expected_token,
        own_ready,
        other_ready,
    ):

        async def handler(request):

            assert request.url.path == (
                "/api/v1/users/me"
            )

            actual = request.headers[
                "Authorization"
            ]

            assert actual == (
                f"Bearer {expected_token}"
            )

            observed.append(
                (credentials.user_id, actual)
            )

            # 두 사용자 요청을 실제로 겹치게 실행
            own_ready.set()

            await asyncio.wait_for(
                other_ready.wait(),
                timeout=5,
            )

            return httpx.Response(
                200,
                json={
                    "id": credentials.user_id,
                    "role": "USER",
                    "isOnboarded": False,
                    "profile": None,
                },
            )

        with bind_backend_credentials(credentials):

            async with make_client(
                credentials,
                handler,
            ) as backend:

                async with open_authenticated_mcp(
                    backend
                ) as mcp:

                    result = await mcp.execute(
                        TOMORROW,
                        {},
                    )

                    prompt = build_coaching_prompt(
                        TOMORROW,
                        result,
                    )

        assert get_current_credentials() is None

        return prompt

    first_prompt, second_prompt = (
        await asyncio.wait_for(
            asyncio.gather(
                worker(
                    first,
                    TOKEN_A,
                    ready_first,
                    ready_second,
                ),
                worker(
                    second,
                    TOKEN_B,
                    ready_second,
                    ready_first,
                ),
            ),
            timeout=15,
        )
    )

    assert set(observed) == {
        (first.user_id, f"Bearer {TOKEN_A}"),
        (second.user_id, f"Bearer {TOKEN_B}"),
    }

    for prompt in [
        first_prompt,
        second_prompt,
    ]:

        data = json.loads(
            prompt.data_message
        )

        assert data["data"]["isOnboarded"] is False

        for private in [
            first.user_id,
            second.user_id,
            TOKEN_A,
            TOKEN_B,
        ]:

            assert private not in (
                prompt.data_message
            )

    assert get_current_credentials() is None


@pytest.mark.asyncio
async def test_missing_credentials_blocks_mcp():

    credentials = make_credentials()

    requests = []

    def handler(request):

        requests.append(request.url.path)

        pytest.fail("Unexpected backend request")

    async with make_client(
        credentials,
        handler,
    ) as backend:

        with pytest.raises(
            BarofitAuthenticationError
        ):

            async with open_authenticated_mcp(
                backend
            ):

                pytest.fail(
                    "Unauthenticated MCP opened"
                )

    assert requests == []


@pytest.mark.asyncio
async def test_cancelled_pipeline_cleans_context():

    credentials = make_credentials()

    started = asyncio.Event()
    released = asyncio.Event()

    async def handler(request):

        started.set()

        # Backend 요청 취소 상황 재현
        await asyncio.Event().wait()

    async def worker():

        try:

            with bind_backend_credentials(credentials):

                async with make_client(
                    credentials,
                    handler,
                ) as backend:

                    async with open_authenticated_mcp(
                        backend
                    ) as mcp:

                        await mcp.execute(
                            TOMORROW,
                            {},
                        )

        finally:

            assert get_current_credentials() is None

            released.set()

    task = asyncio.create_task(worker())

    try:

        await asyncio.wait_for(
            started.wait(),
            timeout=5,
        )

        task.cancel()

        with pytest.raises(asyncio.CancelledError):

            await asyncio.wait_for(
                task,
                timeout=5,
            )

        assert released.is_set()

    finally:

        if not task.done():

            task.cancel()

            await asyncio.gather(
                task,
                return_exceptions=True,
            )

    assert get_current_credentials() is None
