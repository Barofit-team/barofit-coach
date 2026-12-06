import asyncio
import sys

from pathlib import Path
from types import SimpleNamespace

import uvicorn


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.main import app
from app.config import get_settings
from app.api import chat as chat_api


class FaultRESTAgent:

    async def run(self, question, history=None):

        # 중복 요청 검증을 위한 응답 지연
        await asyncio.sleep(2)

        return SimpleNamespace(
            answer="코어 운동을 추천해요.",
            tools_used=[],
            iterations=1,
            success=True,
            error=None,
            recommended_routines=[],
        )


class FaultStreamingAgent:

    async def stream(self, question, history=None):

        if question == "장애 검증용 부분 응답":

            yield "delta", {
                "text": "부분 답변입니다.",
            }

            # 연결 종료 또는 프로세스 종료 대기
            await asyncio.sleep(60)

        elif question == "장애 검증용 오류 응답":

            yield "delta", {
                "text": "부분 답변입니다.",
            }

            yield "error", {
                "code": "partial_stream_failed",
                "message": "테스트용 장애",
            }

            return

        yield "delta", {
            "text": "정상 답변입니다.",
        }

        yield "done", {
            "answer": "정상 답변입니다.",
            "tools_used": [],
            "recommended_routines": [],
            "success": True,
            "mock_mode": True,
            "mock_llm": True,
        }


if __name__ == "__main__":

    settings = get_settings()

    # 실제 외부 API 및 운영 환경에서 실행 금지
    assert settings.app_env == "local"
    assert settings.use_mock_api
    assert settings.use_mock_llm
    assert settings.use_persistent_sessions
    assert settings.use_usage_limits
    assert settings.use_idempotency

    assert Path(
        settings.session_database_path
    ).name == "fault_test.db"

    chat_api.AgentOrchestrator = FaultRESTAgent
    chat_api.StreamingCoachingAgent = FaultStreamingAgent

    uvicorn.run(
        app,
        host="127.0.0.1",
        port=int(sys.argv[1]),
        workers=1,
        log_level="warning",
    )
