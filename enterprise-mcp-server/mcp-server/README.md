# [공통] FastMCP 원격(SSE) 공용 도구 서버

예산 정산·실시간 날씨·Slack 승인 카드 도구를 FastMCP SSE 서버(8001)로 제공합니다. 스마트 여행 플래너(`../smart-planner`)가 이 서버의 도구를 원격으로 호출합니다.

## 구조
```
mcp-server/
├─ src/server.py          # FastMCP("CommonMCPServer"), transport="sse", 8001
└─ src/tools/
   ├─ __init__.py         # register_all_tools(): 도메인 도구 일괄 등록
   ├─ budget.py           # evaluate_budget
   ├─ weather.py          # get_weather (Open-Meteo, timeout 5s, 실패 시 폴백)
   └─ slack.py            # send_slack_approval (Block Kit 승인/반려 버튼)
```

## 실행
```sh
cp -n .env.example .env   # SLACK_WEBHOOK_URL 입력
uv sync --locked
uv run src/server.py
```

## 도구
| 도구 | 입력 | 반환 |
|---|---|---|
| evaluate_budget | expenses[{item, cost}], limit | total_cost, remaining_budget, is_exceeded, item_count |
| get_weather | city | city, condition(RAIN/CLEAR), rain_probability, is_rainy |
| send_slack_approval | task_title, thread_id, metadata_fields, summary_text, approval_id(플래너 승인용) | success, status_code |

## 실행 증빙

### A. 로컬 호출 검증 (2026-12-30)

같은 JSON-RPC 요청을 Python `httpx` 클라이언트로 보낸 결과입니다. 아래 B에서 Postman 데스크톱 화면과 CLI 기록을 함께 볼 수 있습니다.
SSE 방식이라 POST는 `202 Accepted`만 돌려주고, 실제 응답은 열어 둔 `GET /sse` 스트림에 `event: message`로 도착합니다.
실행 환경에는 `SLACK_WEBHOOK_URL`을 넣지 않았고 외부 날씨 API 접속이 막혀 있어서, 날씨·Slack 도구는 폴백 응답으로 확인했습니다.

#### 1. SSE 서버 기동 로그 (8001)
서버 로그의 POST 7회: initialize, notifications/initialized, tools/list, tools/call 4회(evaluate_budget, get_weather 2회, send_slack_approval).

![SSE 서버 기동](docs/images/01-server-start.png)

#### 2. GET /sse 세션 획득
![GET /sse](docs/images/02-sse-session.png)

#### 3. initialize · notifications/initialized
![initialize](docs/images/03-initialize.png)

#### 4. tools/list (도구 3개)
![tools/list](docs/images/04-tools-list.png)

#### 5. tools/call evaluate_budget
330,000원 지출, 한도 300,000원 → `is_exceeded: true`, `remaining_budget: -30000`.

![evaluate_budget](docs/images/05-call-budget.png)

#### 6. (심화) 예외 폴백
외부 API 연결 실패와 Webhook 미설정에서도 서버가 멈추지 않고 이전 실행의 폴백 응답입니다. 통합 후 날씨 미확인 응답은 UNKNOWN입니다.

![get_weather 폴백](docs/images/06-call-weather-fallback.png)
![send_slack_approval 폴백](docs/images/07-call-slack-fallback.png)

### B. Postman 검증과 Slack 카드 수신

[Postman 데스크톱 4단계](../README.md#postman-desktop) · [Slack 발송 성공 화면](../docs/evidence/live/postman-slack.png)

[Postman CLI 요청과 SSE 응답](../README.md#postman-run)을 같은 세션에서 확인했습니다.

- [x] [GET /sse와 endpoint 발급](../docs/evidence/postman-01-sse.png)
- [x] [initialize 및 초기화 알림](../docs/evidence/postman-02-initialize.png)
- [x] [tools/list 3종](../docs/evidence/postman-03-tools-list.png)
- [x] [예산 초과](../docs/evidence/postman-04-budget.png)
- [x] [외부 날씨 조회](../docs/evidence/postman-05-weather.png)
- [x] [Slack 도구 → 로컬 Webhook 수신기 HTTP 200](../docs/evidence/postman-06-slack-local.png)
- [x] [강릉 일정 승인 카드 실제 수신 화면](../docs/evidence/slack-received.png) · 세션 ID와 주변 영역 비공개

## 확인한 것 / 한계

- 확인: 서버 기동, SSE 세션, initialize, tools/list 3종, evaluate_budget 계산, get_weather·send_slack_approval 예외 폴백 (A)
- [Postman 데스크톱 실발송](../README.md#postman-slack)에서 실습 카드 한 건의 Slack 응답을 확인했습니다. 앞선 CLI의 예산 카드 호출은 로컬 수신기 점검용입니다. [이전 강릉 카드 수신과 승인·반려](../README.md#slack-hitl)는 다른 일정의 기록입니다.

플래너 승인용 카드는 진행 중인 요청의 `approval_id`가 필요합니다. 해당 값은 플래너가 전달합니다. 이전 카드와 독립 발송 예시는 카드 수신만 확인합니다.

기본 바인딩은 127.0.0.1입니다. Slack 전송 URL은 환경 설정값만 사용합니다. 통합 검증 방법은 [전체 README](../README.md)를 참고하세요.
