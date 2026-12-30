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
cp .env.example .env   # 키·DB·Langfuse 입력
uv sync
cd src && uv run uvicorn main:app --port 8000
```
<!-- 실제로 쓴 실행 명령으로 바꾸기 -->

---

## 과제 2. 스마트 여행 플래너

| API | 역할 |
|---|---|
| POST /v1/planner/plans | 일정 생성 → interrupt로 승인 대기 |
| POST /v1/planner/plans/{thread_id}/approval | 승인/수정/반려로 재개 |
| POST /v1/slack/interactions | Slack 버튼 → 재개 |
| POST /v1/planner/plans/{thread_id}/rollback | checkpoint 포크 롤백 |

### 실행 증빙 (YYYY-MM-DD)
1. 두 서버 동시 구동 로그 — ![](docs/images/planner-01-servers.png)
2. 일정 생성: `WAITING_APPROVAL`, `is_interrupted: true` — ![](docs/images/planner-02-create.png)
3. Slack 승인 카드 수신 — ![](docs/images/planner-03-slack-card.png)
4. 승인 재개: `CONFIRMED` — ![](docs/images/planner-04-confirmed.png)
5. 롤백 실행 — ![](docs/images/planner-05-rollback.png)
6. Langfuse 트레이스 — ![](docs/images/planner-06-langfuse.png)

---

## 과제 3. 팝업스토어 바이럴 마케팅팀 (Supervisor)

### 실행 증빙
1. POST /v1/marketing/campaigns → 201, `final_output`, `execution_history` — ![](docs/images/marketing-01-response.png)
2. 라우팅 로그: trend_researcher → copywriter → FINISH (+ reasoning) — ![](docs/images/marketing-02-log.png)

---

## 과제 4. 팝업 신사업 추진본부 (Hierarchical Team)

### 실행 증빙
1. POST /v1/business/projects → 201, `LAUNCH_READY`, 디저트 스펙·원가율 — ![](docs/images/business-01-response.png)
2. 계층 위임·복귀 로그 — ![](docs/images/business-02-log.png)

---

## 확인한 것 / 한계
<!-- 실제 확인한 범위, 미구현·미확인 항목 -->
