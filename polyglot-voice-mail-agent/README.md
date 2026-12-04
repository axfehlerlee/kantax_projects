# Polyglot Voice Mail Agent

한국어로 남긴 녹음을 영문 메일 초안으로 바꿔 주는 앱입니다. 예를 들어 “사토 유키에게 선적 미팅을 요청해 줘”라고 녹음하면, 앱이 주소록에서 받는 사람을 찾고 영어로 제목과 본문을 씁니다. 마지막에 내가 내용을 확인하고 승인합니다.

기본판은 **모의 발송**까지 체험할 수 있습니다. 화면에 발송 완료가 표시되어도 상대방에게 실제 이메일이 가지 않습니다.

## 기술 스택

![Python 3.14](media/badges/python.svg)
![uv](media/badges/uv.svg)
![FastAPI](media/badges/fastapi.svg)
![Pydantic](media/badges/pydantic.svg)
![Gemini 3.5 Flash-Lite](media/badges/gemini.svg)
![LangChain](media/badges/langchain.svg)
![LangGraph](media/badges/langgraph.svg)
![PostgreSQL](media/badges/postgresql.svg)
![Jinja2](media/badges/jinja2.svg)

| 쓰는 곳 | 기술 | 앱에서 하는 일 |
| --- | --- | --- |
| 화면 | HTML, CSS, JavaScript · Jinja2 | 브라우저에서 녹음을 고르고 초안을 확인합니다. Jinja2는 미팅 미리보기와 승인 페이지를 만듭니다. |
| 웹 서버 | FastAPI · Uvicorn | 브라우저가 보낸 녹음 파일과 승인 요청을 받아 처리합니다. |
| 음성 분석과 메일 작성 | Google Gemini 3.5 Flash-Lite · LangChain | Gemini가 녹음을 읽고 영문 메일을 작성·검토합니다. LangChain은 앱에서 모델을 호출할 때 쓰입니다. |
| 작업 순서 | LangGraph | 수신자 선택이나 승인이 필요하면 작업을 멈추고, 사용자가 답하면 다음 단계로 넘어갑니다. |
| 저장 | PostgreSQL · Psycopg | 서버가 초안과 진행 단계를 저장해 나중에 같은 작업을 이어갈 수 있습니다. |
| 데이터 확인 | Pydantic | 앱에 들어온 요청과 AI의 응답에 필요한 항목이 있는지 확인합니다. |
| 실행 환경 | Python 3.14 · uv | Python으로 앱을 실행하고 uv로 필요한 라이브러리를 설치합니다. |

## 앱 시연 · 22초

[![녹음 파일을 고르고 영문 메일을 승인하는 시연 영상 열기](media/recording-preview.jpg)](media/recording-demo.mp4)

[22초 영상 보기](media/recording-demo.mp4)

## 앱은 이렇게 사용해요

1. **녹음을 고릅니다.** WAV, MP3, M4A 파일 중 하나를 선택하고 **녹음 분석하기**를 누릅니다. 최대 크기는 20 MB입니다.
2. **받는 사람을 확인합니다.** 주소록에 같은 이름이 둘 이상이면 회사와 이메일 주소를 보고 고릅니다. 한 명만 일치하면 바로 초안으로 넘어갑니다.
3. **영문 초안을 읽습니다.** 받는 사람, 제목, 본문을 확인합니다. 앱은 요청이 분명한지, 말투가 공손한지, 기한이 잘 드러나는지 살펴보고 필요하면 최대 두 번 고쳐 씁니다.
4. **승인하거나 거절합니다.** **승인하고 모의 발송**을 누르면 결과가 표시됩니다. **거절**을 누르면 그 작업이 끝납니다.

## 내 컴퓨터에서 앱 열기

**처음 한 번 준비할 것**은 Python 설치 도구 `uv`, 녹음을 분석할 Gemini API 키, 작업 내용을 저장할 PostgreSQL 데이터베이스입니다. 아래 명령은 이 README가 있는 폴더에서 실행합니다.

**1. 앱에 필요한 프로그램을 설치합니다.**

```sh
uv python install 3.14
uv sync --locked
```

**2. 같은 폴더의 `.env` 파일에 연결 정보를 적습니다.** 아래 값은 예시입니다. 자신의 API 키와 데이터베이스 접속 주소로 바꿉니다.

```dotenv
GOOGLE_API_KEY=여기에_Gemini_API_키
VOICE_MAIL_DATABASE_URL=postgresql://사용자:비밀번호@localhost:5432/데이터베이스이름
```

데이터베이스는 미리 만들어 두세요. 앱이 처음 열릴 때 필요한 표를 만들기 때문에, 접속 계정에는 표를 만들고 수정할 권한이 필요합니다. 내 컴퓨터에서 녹음 화면을 쓸 때는 `VOICE_MAIL_API_TOKEN`, `APPROVAL_BASE_URL`, `SLACK_APPROVAL_WEBHOOK_URL`을 비워 둡니다.

**3. 앱을 실행합니다.** 아래 명령을 실행한 터미널은 열어 둡니다.

```sh
uv run --locked --env-file .env uvicorn api:app --host 127.0.0.1 --port 8001
```

**4. 브라우저에서 녹음 화면을 엽니다.** 녹음을 고르고 분석 버튼을 누르면 파일을 Gemini로 보내 분석합니다. 분석 요청이 끝나면 앱이 만든 업로드 사본을 지웁니다. [내 컴퓨터에서 녹음 화면 열기](http://127.0.0.1:8001/recording)

## 다른 방법으로 써 보기

- **터미널에서 메일 작성하기** — `uploads/sample.wav`에 녹음을 넣고 아래 명령을 실행합니다. 초안을 읽고 `y`를 입력하면 모의 발송합니다. `n`이나 Enter를 누르면 거절합니다. 터미널 방식의 작업 기록은 프로그램을 닫을 때 사라집니다.

  ```sh
  uv run --locked --env-file .env python run_voice_mail.py uploads/sample.wav
  ```

- **미팅 시간 직접 입력하기** — 아래 명령을 실행하고 미리보기를 엽니다. 받는 사람과 시간을 입력하면 서울·도쿄 시각, 일정 초안, 영문 메일을 함께 볼 수 있습니다. [미팅 미리보기 열기](http://127.0.0.1:8000)

  ```sh
  uv run --locked python web_preview.py
  ```

## 코드는 어디에 있나요?

메일을 보내려면 **지금 보고 있는 버전의 초안**을 승인해야 합니다. 승인 후 제목이나 본문을 고치면 다시 승인을 받습니다. 이 규칙을 앱 중심에 두고, 화면과 외부 서비스를 바깥에 연결한 방식을 **헥사고날 구조**라고 합니다.

| 위치 | 맡은 일 |
| --- | --- |
| [domain](./domain/) | 주소록에서 사람을 찾고, 초안 버전과 승인 버전이 일치하는지 판단합니다. |
| [application](./application/) | 초안 작성·보완·발송을 조율합니다. 모델과 발송 함수를 바꿔 연결할 수 있습니다. |
| [adapters/inbound](./adapters/inbound/) | 브라우저와 터미널에서 받은 요청을 처리합니다. |
| [adapters/workflow](./adapters/workflow/) | LangGraph로 단계를 연결하고, 사람의 선택이 필요할 때 기다렸다가 이어 갑니다. |
| [adapters/outbound](./adapters/outbound/) | Gemini 분석, Slack 알림, 모의 발송 등 외부 작업을 담당합니다. |
| [composition.py](./composition.py) | 앱이 사용할 모델과 발송 함수를 연결합니다. |

## 개발자를 위한 설정

브라우저에서 쓰는 앱은 작업마다 번호를 붙여 PostgreSQL에 진행 상황을 저장합니다. 서버를 다시 켜도 이 번호로 초안을 찾아 이어서 처리할 수 있습니다. 과거 초안을 수정하면 새 버전이 생기고, 수정한 내용은 다시 승인해야 합니다.

<details>
<summary>API 사용법, 이전 초안 수정, Slack 승인 설정 펼치기</summary>

### 다른 프로그램에서 메일 작업 시작하기

WAV·MP3·M4A 파일을 서버의 녹음 폴더에 넣고 상대 경로를 전달합니다. 기본 폴더는 `uploads`이며 `VOICE_MAIL_AUDIO_DIR`로 바꿀 수 있습니다. `VOICE_MAIL_API_TOKEN`을 설정하면 모든 운영 요청에 `Authorization: Bearer <토큰>`이 필요합니다. 토큰과 `APPROVAL_BASE_URL`이 모두 비어 있으면 서버가 같은 컴퓨터에서 로컬 주소로 보낸 요청만 받습니다.

아래 예시에서 토큰을 사용한다면 `curl`을 실행하는 셸에도 `VOICE_MAIL_API_TOKEN`을 설정하세요. 로컬에서 토큰 없이 실행할 때는 `Authorization` 헤더를 생략할 수 있습니다.

```sh
curl --request POST 'http://127.0.0.1:8001/v1/voice-mail/process' \
  --header "Authorization: Bearer ${VOICE_MAIL_API_TOKEN}" \
  --header 'Content-Type: application/json' \
  --data '{"thread_id":"sample-01","audio_path":"sample.wav"}'
```

아래 경로는 모두 `/v1/voice-mail`로 시작합니다. `{thread_id}`에는 실행 요청의 작업 ID를 넣습니다. `<현재 ID>`는 응답의 `checkpoint_id`, 이력 조회 후에는 `latest.checkpoint_id`에 들어 있는 UUID입니다.

| 요청 | 본문 또는 쿼리 | 결과 |
| --- | --- | --- |
| `POST /process` | JSON `{"thread_id":"sample-01","audio_path":"sample.wav"}` | 새 작업을 실행합니다. 같은 ID와 같은 녹음으로 다시 요청하면 대기 또는 종료 상태를 확인할 수 있습니다. |
| `GET /{thread_id}/history` | 없음 | `latest`와 체크포인트 목록 `history`를 가져옵니다. 각 이력에는 `next`와 `parent_checkpoint_id`가 있습니다. |
| `POST /{thread_id}/recipient` | JSON `{"checkpoint_id":"<현재 ID>","email":"recipient@example.com"}` | `awaiting_recipient`일 때 `pending.candidates`에 있는 실제 후보 주소를 선택합니다. |
| `POST /{thread_id}/notify?checkpoint_id=<현재 ID>` | 본문 없음 | 현재 승인 대기 건의 Slack 알림을 다시 요청합니다. |
| `POST /{thread_id}/time-travel` | 아래 JSON 예시 | 선택한 과거 초안에서 새 버전을 만듭니다. |

### 과거 초안 수정과 재실행

이력에서 수신자가 확정된 체크포인트를 선택합니다. `checkpoint_id`에는 선택한 과거 UUID를, `expected_head`에는 이력을 읽은 시점의 최신 UUID를 넣습니다. 평가 직전인 `next: ["critique_draft"]`에서는 `subject`와 `body` 중 바꿀 값을 전달합니다.

```json
{"checkpoint_id":"<평가 직전 ID>","expected_head":"<현재 ID>","subject":"Meeting agenda","body":"Could you review the agenda?"}
```

보완 직전인 `next: ["refine_draft"]`에서는 `feedback`을 바꿀 수 있습니다.

```json
{"checkpoint_id":"<보완 직전 ID>","expected_head":"<현재 ID>","feedback":"요청할 작업과 기한을 첫 문장에 명시"}
```

수정한 초안은 다시 승인해야 합니다. 최신 체크포인트가 바뀌었으면 서버가 `409`를 반환하므로 이력을 다시 조회합니다.

### Slack에서 초안 승인하기

Slack으로 승인 요청을 전달하려면 다음 환경 변수를 API 서버에 설정합니다.

| 변수 | 값 |
| --- | --- |
| `SLACK_APPROVAL_WEBHOOK_URL` | 승인 담당자가 보는 채널의 Slack Incoming Webhook URL |
| `APPROVAL_BASE_URL` | 승인자가 접근할 승인자가 열 수 있는 HTTPS 주소. 도메인까지만 입력 |
| `APPROVAL_SIGNING_SECRET` | 서명에 사용할 32바이트 이상의 별도 비밀값 |
| `APPROVAL_LINK_TTL_SECONDS` | 유효 시간(초). 기본값 900, 허용 범위 1~86400 |
| `VOICE_MAIL_API_TOKEN` | 운영 API에 사용할 별도 Bearer 토큰 |

승인 대기에 도달하면 응답의 `notification`에 Slack 전달 결과가 표시됩니다. `sent`는 웹훅 성공 응답을 받았다는 뜻입니다. `configuration_required`이면 설정을 확인하고, `delivery_failed`이면 웹훅과 연결 상태를 확인합니다. 두 경우 모두 작업은 승인 대기를 유지합니다. 설정을 적용한 뒤 현재 체크포인트로 `/notify`를 호출해 다시 보낼 수 있습니다.

링크를 가진 사람은 해당 초안을 열고 결정할 수 있으며, 서버는 Slack 사용자 신원을 확인하지 않습니다. 공개 프록시는 `GET /v1/voice-mail/approvals/{token}`과 같은 경로의 `POST`만 전달하도록 설정합니다. GET은 초안을 표시하고, 페이지의 버튼은 쿼리 `?decision=approve` 또는 `?decision=reject`로 POST를 보냅니다. 프록시와 모니터링 로그에서는 승인 경로의 토큰과 인증 헤더를 가립니다.

만료된 링크에는 `410`, 이미 처리되었거나 이전 분기에 속한 링크에는 `409`가 반환됩니다. 링크가 만료되면 작업 이력에서 현재 승인 대기를 확인한 뒤 `/notify`로 새 링크를 받습니다. 같은 체크포인트에 링크를 다시 발급하면 먼저 발급한 링크도 원래 만료 시각 또는 해당 승인 처리 시점까지 유효합니다.

</details>

## 확인한 동작

기본판 테스트 42개에서 예시 입력과 PostgreSQL을 사용해 작업 복구, 초안 수정, 만료된 승인 링크, 중복 승인 처리를 확인했습니다. 이 테스트에서는 Gemini와 Slack의 응답을 대신 만들어 사용했습니다. 실제 Slack 채널에서 승인 링크를 여는 과정은 별도 확인이 필요합니다. [검증 내용 보기](https://github.com/axfehlerlee/kantax_projects/pull/19)
