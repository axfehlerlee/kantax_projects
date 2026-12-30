# 스마트 여행 플래너 · 팝업 마케팅팀 · 팝업 신사업 추진본부

하나의 FastAPI 앱(8000)에 3개 도메인(planner, marketing, business)이 공통 인프라(`src/shared/`)를 함께 씁니다. 여행 플래너는 공용 FastMCP 서버(8001, `../mcp-server`)의 도구를 원격 호출합니다.

## 구조
```
src/
├─ shared/     # Settings, 로거, APIResponse[T], 예외 처리기, DB·LLM·원격 MCP·Langfuse
├─ planner/    # 과제 2: LangGraph + HITL + Time Travel
├─ marketing/  # 과제 3: Supervisor 패턴
├─ business/   # 과제 4: Hierarchical Team 패턴
└─ wiring/     # 도메인별 DI 등록
```

## 실행
```sh
# 터미널 1: 공용 MCP 서버
cd ../mcp-server && uv run src/server.py
# 터미널 2: 메인 서버
cp -n .env.example .env   # 키·DB·Langfuse 입력
uv sync --locked
cd src && uv run uvicorn main:app --port 8000
```
<!-- 실제로 쓴 실행 명령으로 바꾸기 -->

---

## 과제 2. 스마트 여행 플래너

| API | 역할 |
|---|---|
| POST /v1/planner/plans | 일정 생성 → interrupt로 승인 대기 |
| POST /v1/planner/plans/{thread_id}/approval | 승인/수정/반려로 재개 |
| POST /v1/slack/interactions | [서명·승인자·현재 승인 요청 확인 후 재개](../README.md#slack-hitl) |
| POST /v1/planner/plans/{thread_id}/rollback | checkpoint 포크 롤백 |

### 실행 증빙
[실제 여행 플래너 화면](../docs/demos/travel-planner.gif)

## 과제 3 · 마케팅팀
`POST /v1/marketing/campaigns` — 팀장·트렌드·카피 작업. [실행 GIF](../docs/demos/marketing.gif)

## 과제 4 · 신사업 추진본부
`POST /v1/business/projects` — 독립 하위 팀 위임. [실행 GIF](../docs/demos/business.gif)

현재 구현과 통합 검증 범위·보안 설정·미검증 항목은 [전체 README](../README.md)를 참고하세요.
