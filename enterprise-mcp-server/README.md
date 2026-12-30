<!-- © axfehlerlee | 상업적 이용 금지. 이용하려면 권리자의 사전 허락을 받아야 합니다. 허락 요청: axfehlerlee@gmail.com -->

# KANT CH5 · 워크플로우 오케스트레이션

[전체 과제 목록](../README.md#kant-ch5-제출-증빙) · [공통 도구](#mcp) · [규정 챗봇](#policy) · [여행 플래너](#planner) · [Slack 수신과 검증](#slack-hitl) · [마케팅팀](#marketing) · [신사업 추진본부](#business) · [제출 점검](#submission)

여행 플래너는 8000번에서 일정을 만들고 8001번 서버에 예산 계산, 날씨 조회, Slack 카드 발송을 요청합니다. PostgreSQL에 저장한 실행 상태 덕분에 승인 후 같은 여행 계획을 이어갈 수 있습니다.

| 구성 | 담당 기능 | 현재 확인 범위 |
| --- | --- | --- |
| [mcp-server](mcp-server/src/server.py) | SSE 연결과 공용 도구 3개 | Python 실행 화면 7장, 외부 날씨 조회, Slack 카드 발송 확인 |
| [smart-planner](smart-planner/src/main.py) | 여행 일정 생성, 승인, 롤백 | 로컬 화면에서 일정 생성·승인·확정 확인. 롤백·Langfuse 증빙 대기 |
| [마케팅팀](smart-planner/src/marketing/) · [신사업 추진본부](smart-planner/src/business/) | 팀장의 작업자 선택과 본부의 하위 팀 위임 | 로컬에서 두 API 모두 HTTP 201 확인. 현재 두 도메인 구현과 라우터 통합 |

### GIF를 보는 방법

2026-12-30 로컬 실행 기록입니다. 여행 플래너는 브라우저에서 입력·생성·승인 화면을 촬영했습니다. 나머지 네 편은 Python 클라이언트가 받은 응답과 서버 로그에서 핵심 필드를 발췌해 순서대로 보여줍니다. 초 단위 표기는 GIF 한 바퀴의 재생 시간입니다.

사내 규정 챗봇은 별도 RAG 앱에서 실행했습니다. 여행·마케팅·신사업은 세 도메인이 연결된 로컬 구현본으로 실행했습니다. 현재 통합 API는 [앱 진입점](smart-planner/src/main.py)에서 확인할 수 있습니다. 아래 검증 기준에는 추가로 확인할 항목도 포함합니다.

## 실행 준비

Python 3.13 이상과 uv를 준비합니다. 각 터미널은 `enterprise-mcp-server/`에서 시작합니다. 처음 설정할 때만 예시 파일을 복사하고 기존 `.env`는 보존합니다.

**터미널 1 · 공용 도구 서버**

```sh
cd mcp-server
cp -n .env.example .env
uv sync --locked
```

[환경변수 예시](mcp-server/.env.example)를 참고해 로컬 `.env`에 `SLACK_WEBHOOK_URL`을 설정합니다. 날씨 조회에는 Open-Meteo 접속이 필요합니다. 설정을 저장한 뒤 아래 명령으로 서버를 시작합니다.

```sh
uv run src/server.py
```

**터미널 2 · 여행 플래너**

```sh
cd smart-planner
cp -n .env.example .env
uv sync --locked
```

[환경변수 예시](smart-planner/.env.example)에 맞춰 PostgreSQL 연결 정보, OpenAI 키와 모델, Langfuse 공개 키·비밀 키·서버 주소를 로컬에 설정합니다. `REMOTE_MCP_SSE_URL`은 `http://127.0.0.1:8001/sse`로 맞춥니다. PostgreSQL을 실행하고 체크포인트 테이블을 생성할 수 있는 계정으로 연결합니다.

```sh
uv run uvicorn main:app --app-dir src --port 8000
```

두 서버의 시작 완료 로그를 확인하고 [여행 플래너](http://127.0.0.1:8000/) 또는 [API 문서](http://127.0.0.1:8000/docs)를 엽니다.

<a id="mcp"></a>

## 공통 · FastMCP 원격 도구 서버

**23.08초 · Python httpx와 FastMCP Client** — 예산 30만 원에서 33만 원을 사용해 3만 원 초과를 확인했습니다. 강릉 날씨 조회는 외부 API가 응답했고, 설정 누락 예외를 확인한 뒤 별도로 Slack 카드 한 건을 발송했습니다.

![연결 → 예산 초과 → 강릉 날씨 → Slack 승인 카드 발송](docs/demos/common-mcp.gif)

이전 실행의 예외 처리 결과와 이번 실행의 성공 응답을 아래에서 구분합니다.

[서버 시작 코드](mcp-server/src/server.py)가 [register_all_tools](mcp-server/src/tools/__init__.py)를 호출해 도구 3개를 등록합니다. 날씨와 Slack 요청의 제한 시간은 각각 5초입니다.

### A. Python 클라이언트 실행 결과 · 2026-12-30

[서버 기동](mcp-server/docs/images/01-server-start.png) → [SSE 연결](mcp-server/docs/images/02-sse-session.png) → [초기화](mcp-server/docs/images/03-initialize.png) → [도구 3개 조회](mcp-server/docs/images/04-tools-list.png) → [예산 계산](mcp-server/docs/images/05-call-budget.png)

![Python 클라이언트에서 지출 33만 원과 한도 30만 원을 비교한 결과](mcp-server/docs/images/05-call-budget.png)

[날씨 조회 실패](mcp-server/docs/images/06-call-weather-fallback.png)와 [Slack 설정 누락](mcp-server/docs/images/07-call-slack-fallback.png) 상황에서 서버가 반환한 기본값을 확인했습니다. [전체 캡처 7장](mcp-server/README.md#실행-증빙)에는 Python httpx 실행 결과가 담겨 있습니다.

<a id="postman"></a>

### B. Postman 4단계와 외부 연동 확인

Postman에서 HTTP 요청 탭 두 개를 엽니다. 첫 탭은 응답을 계속 받고 두 번째 탭은 요청을 보냅니다. 아래 JSON은 검증용 요청 예시입니다.

1. **연결** — 첫 탭에서 `GET http://127.0.0.1:8001/sse`에 `Accept: text/event-stream`을 추가하고 Send를 누릅니다. `event: endpoint`의 `data`에 나온 경로와 쿼리 전체를 복사합니다. 연결은 계속 열어 둡니다.
2. **초기화** — 두 번째 탭에서 `http://127.0.0.1:8001` 뒤에 방금 받은 경로를 붙입니다. 예시는 `/messages/?session_id={{session_id}}`입니다. 실제 수신한 경로와 끝 슬래시를 그대로 사용합니다. POST, `Content-Type: application/json`, Body → raw → JSON을 선택합니다. 아래 첫 줄만 보내고 첫 탭에서 `id: 1`의 초기화 결과를 확인한 뒤 둘째 줄만 보냅니다. `notifications/initialized`는 알림이므로 별도 결과가 없습니다.
3. **도구 조회** — 같은 주소로 셋째 줄을 보냅니다. 첫 탭의 `id: 2`에서 도구 이름 3개와 입력 스키마를 확인합니다.
4. **도구 실행** — 넷째 줄을 보냅니다. POST의 `202 Accepted`는 요청 접수를 뜻합니다. 첫 탭에서 `event: message`의 `id: 3`을 찾아 `remaining_budget: -30000`과 `is_exceeded: true`를 확인합니다.

```jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"PostmanClient","version":"1.0.0"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"evaluate_budget","arguments":{"expenses":[{"item":"숙박","cost":200000},{"item":"교통","cost":130000}],"limit":300000}}}
```

연결이 끊기면 1단계부터 새 세션을 엽니다. 같은 연결에서 아래 요청도 한 줄씩 전송합니다. 마지막 요청은 설정한 Slack 채널에 실제 카드를 보냅니다.

```jsonl
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"get_weather","arguments":{"city":"Seoul"}}}
{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"send_slack_approval","arguments":{"task_title":"서울 여행 승인 요청","thread_id":"trip-demo-01","metadata_fields":{"도시":"서울"},"summary_text":"서울 당일 여행 일정 검토"}}}
```

- [ ] Postman 네 화면에 연결, 초기화, 도구 목록, 예산 결과가 순서대로 보이는지 확인합니다. 세션 식별자는 가립니다.
- [x] [날씨 도구](mcp-server/src/tools/weather.py)로 외부 예보 조회 성공. 강릉 `CLEAR`, 강수 확률 0%, `error` 없음. GIF 4단계 참조.
- [x] [Slack 도구](mcp-server/src/tools/slack.py)에 FastMCP 클라이언트로 요청해 `success: true`, `status_code: 200` 확인. 발송 시각과 일치하는 Slack 봇 메시지 1건을 검색으로 확인했습니다.
- [x] [Slack 카드 수신 화면](docs/evidence/slack-received.png)에서 예산, 지출, 승인·반려 버튼을 확인했습니다. 세션 정보는 가렸습니다.

<a id="policy"></a>

## 과제 1 · 사내 규정 챗봇

**19.10초 · Python httpx와 PGVector** — [예시 인사 규정](../rag-enterprise-api/data/hr_policy.txt)의 100자·500자 분할 결과를 비교했습니다. 최초 적재 시 1건을 저장했고, 같은 문서를 다시 요청하자 1건을 건너뛰었습니다. 답변에는 재택근무 코어타임 10:00~16:00과 출처 `[1]`이 표시됐습니다.

![문서 분할 → 중복 건너뛰기 → 재택근무 코어타임과 인용](docs/demos/policy-chatbot.gif)

[챗봇 실행 안내](../rag-enterprise-api/README.md#공통-설정사내-규정-챗봇) · [기존 실행 캡처](../rag-enterprise-api/docs/images/ch4-chatbot-2026-12-01.png)

<a id="planner"></a>

## 과제 2 · 스마트 여행 플래너

**23.90초 · 브라우저 직접 실행** — 강릉 당일치기의 예상 지출은 12만 6천 원으로 예산 25만 원에서 12만 4천 원이 남습니다. 날씨와 예산 도구를 호출한 뒤 승인 대기 상태를 저장하고, 웹의 **일정 승인**으로 같은 일정을 확정했습니다.

![강릉 당일치기 생성 → 승인 대기 → 화면 승인 → 일정 확정](docs/demos/travel-planner.gif)

여행 GIF에서는 **플래너 화면의 일정 승인**으로 `WAITING_APPROVAL → CONFIRMED`를 확인했습니다. 아래의 카드 수신, 로컬 콜백 테스트, 실제 Slack 버튼 호출은 각각 다른 검증입니다.

**추가 검증 절차** — [요청 스키마](smart-planner/src/planner/presentation/schemas.py)와 [API 라우터](smart-planner/src/planner/presentation/routers/v1/router.py)를 기준으로 작성한 검증 순서입니다.

[일정 생성 서비스](smart-planner/src/planner/application/service.py)가 도구를 호출해 일정을 만듭니다. [그래프](smart-planner/src/planner/infrastructure/langgraph/nodes.py)가 승인을 요청하면 `interrupt()`에서 멈추고 [AsyncPostgresSaver](smart-planner/src/shared/infra/database.py)가 실행 상태를 저장합니다. 같은 `thread_id`로 승인하면 [워크플로우 엔진](smart-planner/src/planner/infrastructure/langgraph/engine.py)이 `Command(resume=...)`으로 작업을 이어갑니다.

| 순서 | 실행 방법 | 캡처에서 확인할 내용 |
| --- | --- | --- |
| 1 | 두 터미널에서 서버 시작 | 8001과 8000의 기동 완료 로그, PostgreSQL 초기화 성공 |
| 2 | `POST /v1/planner/plans`에 아래 여행 요청 전송 | HTTP 201, `data.status`가 `WAITING_APPROVAL`, `data.is_interrupted`가 `true`인 응답과 일정 |
| 3 | Slack에서 동일한 여행의 카드 열기 | 도시, 예산, 일정 요약, 승인·반려 버튼 |
| 4 | 새 대기 카드에서 승인 또는 반려 → `POST /v1/slack/interactions` | 서명 검증과 처리 결과, 체크포인트의 `CONFIRMED` 또는 `REJECTED` 상태 |
| 5 | `POST /v1/planner/plans/{thread_id}/rollback`에 아래 변경 요청 전송 | `data.metadata.restored_checkpoint_id`와 `data.forked_plan`에서 복원 지점과 변경 내용 확인 |
| 6 | Langfuse에서 같은 `thread_id`로 세션 조회 | `initial_plan`, `hitl_resume`, `time_travel_rollback` 실행 순서와 각 단계의 입출력 |

예산이 20만 원 이상이거나 날씨 위험이 있으면 도구 호출을 마친 뒤 사람의 승인을 요청합니다. 아래 예시는 승인 대기 상태를 확인하기 위해 예산을 30만 원으로 지정합니다.

**일정 생성 요청 예시** · 실행마다 새 `thread_id`를 사용하고 승인과 롤백에는 처음 만든 값을 사용합니다.

```json
{"thread_id":"busan-demo-01","city":"Busan","max_budget":300000,"prompt":"부산 1박 2일 여행을 계획해 줘. 숙박비와 교통비를 포함하고 비가 오면 실내 일정을 넣어 줘."}
```

[Slack 승인 카드와 콜백 검증](#slack-hitl)에서 서명 설정, 재현 방법, 완료 범위를 확인하세요. `POST /v1/planner/plans/{thread_id}/approval`은 웹·수동 승인 경로입니다.

<a id="slack-hitl"></a>

### Slack 카드 수신과 일정 결정

**실제 수신 확인 · 2026-12-30 16:23 KST**

강릉 실습 일정에 대해 FastMCP 클라이언트에서 승인 카드를 따로 발송했습니다. 도구 응답은 `success: true`, `status_code: 200`이었습니다. Slack에서 최대 예산 250,000원, 예상 지출 126,000원과 두 버튼을 확인했습니다. 수신 화면에서 주변 대화와 채널 영역을 잘라내고 세션 ID 전체를 불투명하게 가렸습니다.

![Slack 수신 화면. 강릉 일정의 최대 예산 250,000원, 예상 지출 126,000원과 승인·반려 버튼](docs/evidence/slack-received.png)

이 일정은 웹에서 확정했습니다. 기존 카드에는 새 승인 요청 식별자가 없고, 이미 처리가 끝난 일정입니다.

| 단계 | 실제 연동 여부 | 근거 |
| --- | --- | --- |
| 카드 수신 | Slack에서 확인 | 위 수신 캡처의 제목, 금액, 승인·반려 버튼 |
| 여행 일정 확정 | 플래너 웹에서 확인 | [여행 GIF](docs/demos/travel-planner.gif) |
| 버튼 수신 API와 저장 상태 | 로컬에서 확인 | 아래 테스트용 서명, PostgreSQL 체크포인트 및 HTTP 로그 |
| Slack 버튼 → Socket Mode → 임시 로컬 중계 → 일정 재개 | 실제 클릭 확인 | [두 일정의 처리 로그와 DB 재연결 결과](#slack-live) |
| Slack → 공개 HTTPS 직접 전송 | 미확인 | Slack 원본 요청의 HTTP 서명 검증 필요 |

<a id="slack-live"></a>

#### Slack에서 직접 승인·반려한 결과 · 2026-12-30 KST

웹 시연과 별도로 합성 모델로 두 일정을 만들었습니다. 두 요청 모두 HTTP 201과 `WAITING_APPROVAL`을 반환했습니다. 실습용 Slack 앱에 도착한 강릉 카드에서 **승인**, 부산 카드에서 **반려**를 한 번씩 눌렀습니다.

| 일정 | Slack 버튼 | 로컬 API | 수신부터 ACK 전송까지 | PostgreSQL 재연결 후 |
| --- | --- | --- | --- | --- |
| A · 강릉 | 승인 | HTTP 200 | 18 ms | `CONFIRMED` |
| B · 부산 | 반려 | HTTP 200 | 23 ms | `REJECTED` |

[Slack Socket Mode](https://docs.slack.dev/apis/events-api/using-socket-mode/)로 실제 버튼 이벤트(`block_actions`)를 받았습니다. 임시 중계기가 필요한 필드를 폼으로 만들어 테스트 키로 서명한 뒤 로컬 `POST /v1/slack/interactions`에 전달했습니다. 플래너는 대기 중인 각 일정을 재개했습니다. 같은 폼을 로컬에서 한 번씩 다시 보내자 두 요청 모두 HTTP 400으로 차단됐고 최초 결정이 유지됐습니다.

아래는 임시 중계기의 실행 로그입니다. ACK 시간은 중계기가 이벤트를 받은 뒤 Slack에 응답을 보낼 때까지 측정했습니다. 검증 후 중계기와 테스트 DB를 종료했습니다. 공개 HTTPS로 Slack이 직접 보낸 요청의 서명은 이번 실행에서 검증하지 않았습니다.

```text
17:25:14 A APPROVE interactive block_actions api 200 ACK ms 18 persist CONFIRMED replay 400
17:26:22 B REJECT interactive block_actions api 200 ACK ms 23 persist REJECTED replay 400
17:26:22 verified after database reconnection CONFIRMED / REJECTED
17:26:25 closed local socket and demonstration services
```

#### 로컬 모의 요청으로 검증한 부분

격리된 PostgreSQL 17에 합성 일정을 만들고 연결 풀을 다시 열었습니다. FastMCP 도구가 만든 버튼을 로컬 수신기로 받아 테스트 키로 서명한 폼을 [콜백 API](smart-planner/src/planner/presentation/routers/v1/slack_router.py)에 보냈습니다. 외부 Slack 전송과 모델 호출 없이 [워크플로우 엔진](smart-planner/src/planner/infrastructure/langgraph/engine.py)이 대기하던 상태를 이어서 처리했습니다.

| 요청 | 결과 | 저장 상태 |
| --- | --- | --- |
| 대기 카드 A 승인 | HTTP 200 | `WAITING_APPROVAL → CONFIRMED` |
| 대기 카드 B 반려 | HTTP 200 | `WAITING_APPROVAL → REJECTED` |
| 이미 처리한 카드 재전송 또는 반대 결정 | HTTP 400 | 최초 결정 유지 |
| 같은 카드에 동시 승인·반려 | HTTP 200 한 건, 400 한 건 | 한 결정만 저장 |
| 다른 세션의 대기 요청, 수정 전 카드, 버튼과 결정 불일치 | HTTP 400 | 현재 승인 대기 유지 |
| 헤더 누락, 본문 변조, 5분 초과 요청 | HTTP 401 | 워크플로우 호출 전 차단 |
| 허용 목록 밖의 사용자 | HTTP 403 | 워크플로우 호출 전 차단 |
| 서명 키 또는 승인자 미설정 | HTTP 503 | 수신 차단 |

[로컬 HTTP 실측 로그](docs/evidence/slack-local-check.txt) · [서명·상태 전이 테스트](smart-planner/tests/test_ch5_integration.py) · [버튼 생성 테스트](mcp-server/tests/test_tool_boundaries.py)

#### 발송 성공 후 버튼을 사용할 수 없는 경우

수신 앱의 서명 키와 승인자 목록이 비어 있으면 수신 API는 HTTP 503을 반환합니다. 발송용 Webhook만으로는 버튼 요청을 받을 수 없습니다. 로컬 루프백 주소는 Slack에서 접근할 수 없습니다. 위 실습용 중계기는 종료했습니다. 공개 HTTPS 방식으로 연결하려면 아래 설정이 필요합니다.

#### 공개 HTTPS로 버튼 요청을 받는 방법

1. **발송** — MCP 서버의 `SLACK_WEBHOOK_URL`은 카드 전송에만 사용합니다. 플래너에는 같은 Slack 앱의 `SLACK_SIGNING_SECRET`과 승인·반려를 허용할 `SLACK_APPROVER_IDS`를 로컬 환경변수로 설정합니다. 목록은 쉼표로 구분합니다. [환경변수 예시](smart-planner/.env.example)
2. **수신** — Slack 앱의 **Interactivity & Shortcuts**에서 Interactivity를 켭니다. 요청 주소는 외부에서 접근할 수 있는 HTTPS 경로 `POST /v1/slack/interactions`로 지정합니다. 이 경로만 프록시로 전달하고 요청 본문 원문과 서명·시각 헤더를 보존합니다. [Slack 서명 검증](https://docs.slack.dev/authentication/verifying-requests-from-slack/) · [상호작용 요청과 응답](https://docs.slack.dev/interactivity/handling-user-interaction/)
3. **새 카드 두 건** — 두 서버를 함께 업데이트합니다. 새 일정마다 다른 세션을 사용합니다. MCP 카드에 담긴 `approval_id`는 현재 대기 중인 LangGraph 중단 지점을 가리킵니다. 이 값이 없는 이전 카드는 사용할 수 없습니다. 웹에서 먼저 승인하면 해당 요청은 종료됩니다.
4. **실제 클릭 검증** — 승인과 반려를 각각 다른 대기 카드에서 한 번씩 선택합니다. Slack에서 보낸 요청의 서명 통과, 3초 이내 HTTP 200 응답, 같은 일정의 최종 상태를 함께 점검합니다. 카드의 표시 변경 여부도 별도로 확인합니다. 이 경로는 처리 결과를 응답 본문에 담으며 별도 메시지 갱신 요청은 보내지 않습니다.

**롤백 요청 예시** · `{thread_id}` 자리에 `busan-demo-01`을 넣습니다. `steps_back`은 저장된 체크포인트를 최신순으로 몇 단계 거슬러 갈지 지정합니다.

```json
{"steps_back":1,"override_instruction":"둘째 날 해변 산책을 실내 전시 관람으로 변경해 줘."}
```

<a id="marketing"></a>

## 과제 3 · 팝업스토어 마케팅팀

**21.65초 · 로컬 구현본의 HTTP 응답과 실행 로그** — `POST /v1/marketing/campaigns`에서 HTTP 201과 `COMPLETED`를 받았습니다. 팀장이 조사와 카피 작성을 차례로 지시한 뒤 두 작업 결과를 확인하고 `FINISH`를 선택했습니다.

![팀장의 판단 근거 → 트렌드 분석 → 바이럴 카피 완성](docs/demos/marketing.gif)

팀장이 작업 이력을 읽고 다음 담당자를 고르는 흐름입니다.

```mermaid
flowchart LR
    A([시작]) --> S{팀장}
    S -->|trend_researcher| T[트렌드 조사]
    T -->|분석 결과| S
    S -->|copywriter| C[카피 작성]
    C -->|작성 결과| S
    S -->|FINISH| E([종료])
```

- [도메인 상태](smart-planner/src/marketing/domain/state.py) — `MarketingTeamState`의 `history`에 `merge_campaign_records`를 적용해 트렌드 분석과 카피를 순서대로 누적합니다.
- **팀장 판단** — `with_structured_output`과 `MarketingSupervisorDecisionSchema`로 `next_worker`를 `trend_researcher`, `copywriter`, `FINISH` 중 하나로 제한하고 선택 이유를 기록합니다.
- **실행 경로** — 두 작업자는 결과를 팀장에게 돌려줍니다. `iteration_count >= 5`에 도달하면 반복을 종료합니다. 횟수 제한으로 중단된 경우에는 두 작업의 완료 여부를 따로 확인합니다.

### 재현 시 확인할 항목

1. `POST /v1/marketing/campaigns`에 `thread_id`와 `concept_theme`를 전달합니다. 예시 주제는 성수동 수제 약과와 개성주악 팝업카페입니다.
2. HTTP 201 응답에서 `data.status`가 `COMPLETED`인지 확인합니다. `data.final_output`의 최종 카피와 `data.execution_history`의 트렌드 분석·카피 작성 기록을 대조합니다.
3. 서버 로그에서 `trend_researcher → copywriter → FINISH` 순서와 각 단계의 팀장 판단 근거를 캡처합니다. 각 작업 뒤에 팀장으로 돌아오는지도 확인합니다.
4. Langfuse에서 `seongsu_popup`, `supervisor_pattern`, `gpt-6-luna` 태그와 해당 실행의 작업 순서를 확인합니다.

<a id="business"></a>

## 과제 4 · 팝업 신사업 추진본부

**21.60초 · 로컬 구현본의 HTTP 응답과 실행 로그** — `POST /v1/business/projects`에서 HTTP 201과 `LAUNCH_READY`를 받았습니다. 본부에서 F&B 팀으로 위임한 결과로 성수 달항아리 유자주악의 예상 원가 2,650원, 권장 판매가 9,800원, 원가율 27.0%가 반환됐습니다.

![본부 위임 → 디저트 기획과 원가 산정 → 본부 최종 검토](docs/demos/business.gif)

본부는 출시 방향을 결정하고 F&B 상품기획팀은 디저트 사양과 원가율을 계산합니다.

| 단계 | 전달되는 정보 | 확인할 동작 |
| --- | --- | --- |
| 본부 판단 | `PopupHeadquarterState`의 `project_vision` | `headquarter_supervisor_node`가 `HeadquarterDecisionSchema`로 `fnb_product_team` 또는 `FINISH` 선택 |
| 하위 팀 호출 | `project_vision` → `menu_task` | 비동기 `call_fnb_team_subgraph`에서 독립적으로 컴파일한 `fnb_team_app`을 `await fnb_team_app.ainvoke(...)`로 실행 |
| 결과 반환 | `FnbProductTeamState`의 `recipe_and_costing` → 본부의 `final_launch_spec` | 본부가 사양과 원가율을 검토하고 최종 출시 결정 |

[두 상태의 정의 위치](smart-planner/src/business/domain/state.py)에서 상위와 하위 상태를 별도 `TypedDict`로 설계합니다. [의존성 등록](smart-planner/src/wiring/__init__.py)과 [앱 진입점](smart-planner/src/main.py)에 여행·마케팅·신사업 세 도메인을 연결한 뒤 API 문서에서 세 경로를 확인합니다.

### 재현 시 확인할 항목

1. `POST /v1/business/projects`에 `project_id`와 `project_vision`을 전달합니다. 예시 비전은 성수동 프리미엄 수제 약과 디저트 팝업 출시입니다.
2. HTTP 201 응답에서 `data.status`가 `LAUNCH_READY`이고 `data.final_output`에 디저트 사양과 원가율이 모두 담겼는지 확인합니다.
3. `[Top Headquarter] → [Hierarchy] → [Sub-Team: F&B Product] → [Hierarchy] → [Top Headquarter]` 로그에서 위임한 과업과 복귀한 결과를 비교합니다.
4. Langfuse에서 `seongsu_popup`, `hierarchical_team`, `subgraph` 태그와 본부 실행 안에 연결된 하위 팀 실행을 확인합니다.

<a id="submission"></a>

## 제출 전 점검

모든 GIF는 합성 입력을 사용했습니다. 규정 챗봇의 답변과 세 워크플로우의 결과는 실제 모델 호출로 생성했습니다. 공개 로그에는 원본 헤더, 요청 전문, 세션 식별자를 남기지 않습니다.

- [ ] 로그인하지 않은 브라우저에서 제출할 공개 URL을 열고 해당 버전의 루트 README에서 다섯 과제로 이동합니다.
- [ ] GitHub에서 각 이미지가 표시되고 요청·응답·로그가 읽히는지 확인합니다. 실행일, 사용한 클라이언트, 실제 연동 여부를 이미지와 함께 표시합니다.
- [ ] 비밀값, Webhook 주소, DB 접속 정보, 세션 ID, Slack 사용자 정보와 개인 경로를 가립니다. 요청 예시와 모의 실행은 실제 연동 결과와 구분합니다.
- [ ] 두 서버의 `.env.example`을 확인하고 `.env`와 `.venv/`가 추적 파일 및 제출 이력에 없는지 점검합니다.
- [ ] 튜터에게 저장소 루트 URL 한 개 또는 과제별 폴더 URL 제출 여부와 허용되는 브랜치를 확인합니다.

## 통합 후 검증 (2026-12-30)
기존 로컬 실제 실행 증빙은 유지하고 마케팅·신사업 API와 라우터를 제출 코드에 통합했습니다. 합성 모델과 격리 PostgreSQL 17에서 초기 통합 시 자동 테스트 10개가 통과했습니다. Slack 보완 후 별도 PostgreSQL 17에서 스마트 플래너 서버 9개와 공용 도구 4개, 총 13개가 통과했습니다. HTTP 201, 반복 요청 시 상태 초기화와 도메인별 체크포인트 분리, 연결 풀 재개 후 승인 유지·중복 승인 차단, Slack 서명·요청 시각·본문 검증, 원격 API 접근 제한, 임의 Webhook 제거, 날씨 미확인 시 관리자 검토를 확인했습니다. 이전 기상 실패 캡처는 당시 결과이며 현재 실패 응답은 `UNKNOWN`입니다.

실습 서버는 로컬에서 실행합니다. `PLANNER_ADMIN_TOKEN` 설정 시 일반 워크플로우 API 요청에 `X-Planner-Admin-Token` 헤더가 필요합니다. [Slack 콜백](#slack-hitl)은 별도 서명과 승인자 권한을 검사합니다.

각 서버 디렉터리에서 `PYTHONPATH=src uv run --locked python -m unittest discover -s tests -v`로 검증합니다. `CH5_TEST_DATABASE_URL`을 격리된 빈 테스트 DB로 지정하면 PostgreSQL E2E도 실행됩니다. 기존 DB나 운영 DB를 사용하지 마세요. [Slack 버튼 승인·반려](#slack-live)는 Socket Mode로 확인했습니다. 공개 HTTPS 직접 수신, Postman 화면과 Langfuse 트레이스는 아직 검증하지 않았습니다.
