from pydantic import ValidationError

from app.schemas.routine import RoutineCard


ALLOWED_ROUTINE_TOOLS = {
    "get_tomorrow_coaching",
}


def extract_routine_cards(
    tool_name: str,
    result,
) -> list[RoutineCard]:

    # 신뢰할 수 있는 코칭 Tool 결과만 사용
    if tool_name not in ALLOWED_ROUTINE_TOOLS:
        return []

    if not isinstance(result, dict):
        return []

    if result.get("mock_mode") is not True:
        return []

    routines = result.get("recommended_routines")

    if not isinstance(routines, list):
        return []

    cards = []
    seen_ids = set()

    for routine in routines:

        if not isinstance(routine, dict):
            continue

        exercises = routine.get("exercises")

        if not isinstance(exercises, list):
            continue

        if not all(
            isinstance(name, str) and name.strip()
            for name in exercises
        ):
            continue

        try:
            card = RoutineCard(
                routine_id=routine.get("routine_id"),
                name=routine.get("name"),
                category=routine.get("category"),
                exercises=exercises,
                exercise_count=len(exercises),
                estimated_minutes=routine.get(
                    "estimated_minutes"
                ),
                estimated_kcal=routine.get(
                    "estimated_kcal"
                ),
                is_mock=True,
            )

        except ValidationError:
            continue

        # 가상 ID만 허용
        if not card.routine_id.startswith("mock-routine-"):
            continue

        if card.routine_id in seen_ids:
            continue

        seen_ids.add(card.routine_id)
        cards.append(card)

    return cards
