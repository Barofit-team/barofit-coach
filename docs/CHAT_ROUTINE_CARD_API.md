# Barofit AI Coach - Routine Card API

## Endpoint

POST /api/v1/chat

## Request

{
  "message": "내일 운동 루틴 추천해줘",
  "session_id": null
}

## Added response fields

- response_type: text | routine_recommendation
- recommended_routines: RoutineCard[]

## RoutineCard

| Field | Type | Description |
|---|---|---|
| routine_id | string | Routine identifier |
| name | string | Routine name |
| category | string | Exercise category |
| exercises | string[] | Exercise names |
| exercise_count | integer | Number of exercises |
| estimated_minutes | integer or null | Estimated duration |
| estimated_kcal | number or null | Estimated calories |
| is_mock | boolean | Mock routine indicator |

## Frontend rendering rules

1. Render answer as the chatbot message.
2. Render cards from recommended_routines.
3. Hide calorie information when estimated_kcal is null.
4. Disable real routine navigation when is_mock is true.
5. Empty recommended_routines means no cards.
6. Reuse session_id for follow-up questions.
7. Read success and error before displaying an answer.

## Chat history

GET /api/v1/chat/sessions/{session_id}

Assistant messages include response_type and recommended_routines.

## Development limitations

- Workout data is simulated.
- Sessions are currently stored in memory.
- Production authentication is not enabled.
- Streaming is not implemented yet.
- Weekly usage limits are not implemented yet.
- Routine cards currently support tomorrow's recommendations.
