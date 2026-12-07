# 인증 MCP Tool 명세

기준: `app/agent/tool_registry.py`, `coaching_agent.py`, `app/services/backend_coaching/executor.py`, `services/mcp/authenticated_server.py`.

| Tool | 입력 | 역할 |
|---|---|---|
| get_user_profile | 없음 | 현재 인증 사용자 프로필 |
| get_exercise_catalog | 없음 | 운동 종목 및 평가 지원 상태 |
| get_recommended_routines | 없음 | 맞춤 루틴 후보 |
| get_weekly_plan | week_start | 기존 주간 계획 조회 |
| get_workout_history | start_date, end_date | 최대 90일 기록 (Backend 요청은 최대31일씩 분할) |
| get_weekly_progress | week_start | 주간 목표·수행 현황 |
| get_tomorrow_coaching | 없음 | 내일 운동 추천 |
| get_posture_coaching | 없음 | 최근 자세 평가 및 개선 안내 |
| get_weekly_coaching | 없음 | 남은 주간 운동 계획 초안 |

날짜 문자열 YYYY-MM-DD, week_start 월요일, Asia/Seoul 기준. 추가 인자 및 사용자 ID/JWT 주입 금지. 인증 정보는 요청 Context에서 획득. 내부 MCP 성공 envelope `{"ok":true,"data":...}`, 실패 `{"ok":false,"error":"..."}`. MCP 결과 크기 2MiB, Tool timeout 35초, MCP read timeout 40초, Agent timeout 60초. Tool은 외부 공개 REST Endpoint가 아니다. 인증 Agent는 코칭 3종 중 하나를 결정적으로 선택한다. 나머지 6종은 내부 조회 기능이며 일반 채팅에서 자유 호출되는 기능이 아니다.

## 질문 허용 목록

| Tool | 허용 문장 |
|---|---|
| get_tomorrow_coaching | 내일 운동 루틴 추천해줘 |
| get_tomorrow_coaching | 내일 운동 추천해줘 |
| get_tomorrow_coaching | 내일 무슨 운동 할까 |
| get_tomorrow_coaching | 내일 어떤 운동을 하면 좋을까 |
| get_tomorrow_coaching | 내일 뭐 운동하지 |
| get_tomorrow_coaching | 내일 운동 계획 추천해줘 |
| get_tomorrow_coaching | 내일 운동 루틴 추천해 주세요 |
| get_tomorrow_coaching | 내일 할 운동 알려줘 |
| get_tomorrow_coaching | 내일 할 운동 추천해줘 |
| get_tomorrow_coaching | 내일 운동 뭐 할까 |
| get_posture_coaching | 내가 어려워하는 운동 개선점 알려줘 |
| get_posture_coaching | 내 운동 자세 개선점 알려줘 |
| get_posture_coaching | 내 자세 개선점 알려줘 |
| get_posture_coaching | 내 자세 중 고쳐야 할 부분이 뭐야 |
| get_posture_coaching | 내 운동 자세 분석해줘 |
| get_posture_coaching | 최근 운동 자세 개선점 알려줘 |
| get_posture_coaching | 내 운동 자세에서 부족한 부분 알려줘 |
| get_posture_coaching | 내 운동 자세를 평가해줘 |
| get_posture_coaching | 최근 운동 자세 평가 알려줘 |
| get_posture_coaching | 내 운동에서 개선할 점 알려줘 |
| get_weekly_coaching | 이번 주 운동 계획 어떻게 해볼까 |
| get_weekly_coaching | 이번 주 운동 계획 짜줘 |
| get_weekly_coaching | 이번 주 운동 스케줄 짜줘 |
| get_weekly_coaching | 이번 주 운동 일정 추천해줘 |
| get_weekly_coaching | 이번 주 운동 계획 추천해줘 |
| get_weekly_coaching | 이번 주 운동 목표 어떻게 달성하지 |
| get_weekly_coaching | 이번 주 운동 어떻게 할까 |
| get_weekly_coaching | 이번 주 남은 운동 계획 알려줘 |
| get_weekly_coaching | 이번 주 운동 일정 어떻게 잡을까 |
| get_weekly_coaching | 이번 주 운동 루틴 계획해줘 |
