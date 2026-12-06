from uuid import UUID

from pydantic import ValidationError

from app.schemas.routine import RoutineCard

from app.clients.exceptions import (
    BarofitResponseError,
)


MAX_CARDS = 3

MAX_CARD_EXERCISES = 100

MAX_CARD_TEXT_LENGTH = 200


def invalid_card():

    return BarofitResponseError(
        "Invalid backend routine card"
    )


def validate_display_text(value):

    if (
        type(value) is not str
        or not value.strip()
        or len(value) > MAX_CARD_TEXT_LENGTH
    ):
        raise invalid_card()

    if any(
        ord(char) < 32 or ord(char) == 127
        for char in value
    ):
        raise invalid_card()


def validate_backend_cards(payload):

    if (
        type(payload) is not list
        or len(payload) > MAX_CARDS
    ):
        raise invalid_card()

    cards = []
    seen = set()

    for raw in payload:

        try:

            card = RoutineCard.model_validate(raw)

            # Backend 루틴 ID는 정규 UUID만 허용
            if str(UUID(card.routine_id)) != card.routine_id:
                raise ValueError("Invalid routine ID")

        except (ValidationError, ValueError):

            raise invalid_card() from None

        if card.routine_id in seen:
            raise invalid_card()

        if not 1 <= len(card.exercises) <= MAX_CARD_EXERCISES:
            raise invalid_card()

        if card.exercise_count != len(card.exercises):
            raise invalid_card()

        validate_display_text(card.name)
        validate_display_text(card.category)

        for exercise in card.exercises:
            validate_display_text(exercise)

        seen.add(card.routine_id)

        # 현재는 MockTransport 데이터만 사용
        cards.append(
            card.model_copy(
                update={"is_mock": True}
            )
        )

    return cards
