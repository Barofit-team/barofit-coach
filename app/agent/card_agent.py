from app.agent.coaching_agent import CoachingAgent
from app.agent.card_registry import CardCoachingRegistry


class CardCoachingAgent(CoachingAgent):

    def __init__(self):

        super().__init__()

        self.card_registry = CardCoachingRegistry()

        self.tool_registry = self.card_registry

    async def run(self, *args, **kwargs):

        token = self.card_registry.begin_collection()

        try:
            result = await super().run(
                *args,
                **kwargs,
            )

            # 성공한 답변에만 추천 카드 연결
            result.recommended_routines = (
                self.card_registry.get_cards()
                if result.success
                else []
            )

            return result

        finally:
            # 요청 종료 후 수집 데이터 초기화
            self.card_registry.end_collection(token)
