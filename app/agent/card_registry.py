from contextvars import ContextVar

from app.agent.coaching_agent import CoachingRegistry
from app.schemas.routine import RoutineCard
from app.services.routine_cards import extract_routine_cards


class CardCoachingRegistry(CoachingRegistry):

    def __init__(self):

        super().__init__()

        # 동시 요청 간 카드 데이터 분리
        self._cards = ContextVar(
            "routine_cards",
            default=None,
        )

    def begin_collection(self):
        return self._cards.set({})

    def end_collection(self, token):
        self._cards.reset(token)

    def get_cards(self) -> list[RoutineCard]:

        cards = self._cards.get() or {}

        return list(cards.values())

    async def execute(self, name, arguments):

        result = await super().execute(
            name,
            arguments,
        )

        cards = self._cards.get()

        if cards is not None:

            extracted = extract_routine_cards(
                name,
                result,
            )

            if name == "get_tomorrow_coaching":

                # 최신 추천 결과를 기준으로 갱신
                cards.clear()

                for card in extracted:
                    cards[card.routine_id] = card

        return result
