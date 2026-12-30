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
cp .env.example .env   # SLACK_WEBHOOK_URL 입력
uv sync
uv run src/server.py
```

## 도구
| 도구 | 입력 | 반환 |
|---|---|---|
| evaluate_budget | expenses[{item, cost}], limit | total_cost, remaining_budget, is_exceeded, item_count |
| get_weather | city | city, condition(RAIN/CLEAR), rain_probability, is_rainy |
| send_slack_approval | task_title, thread_id, metadata_fields, summary_text | success, status_code |

## 실행 증빙 (YYYY-MM-DD)

### 1. 서버 기동 로그
![SSE 서버 기동](docs/images/01-server-start.png)

### 2. Postman — GET /sse 세션 획득
![GET /sse](docs/images/02-sse-session.png)

### 3. Postman — initialize · notifications/initialized
![initialize](docs/images/03-initialize.png)

### 4. Postman — tools/list
![tools/list](docs/images/04-tools-list.png)

### 5. Postman — tools/call
![evaluate_budget](docs/images/05-call-budget.png)
![get_weather](docs/images/06-call-weather.png)
![send_slack_approval](docs/images/07-call-slack.png)

### 6. Slack 승인 카드 수신
![Slack 카드](docs/images/08-slack-card.png)

### 7. 예외 폴백 (심화)
<!-- 없는 도시 / Webhook 미설정 시 응답 -->

## 확인한 것 / 한계
<!-- 실제로 확인한 범위만 적기 -->
