# Polyglot Voice Mail Agent

업무용 음성 메모를 영문 메일 초안으로 바꾸는 에이전트입니다. 받는 사람과 내용을 확인하고 승인하면 콘솔에 **모의 발송** 결과를 기록합니다. FastAPI로 시작한 작업은 서버를 재시작해도 `thread_id`로 이력을 읽고 대기 중인 작업을 이어갈 수 있습니다.

## 앱 시연 · 22초

[![시연 영상 열기 · 녹음에서 찾은 수신자 후보를 보여 주는 앱 화면](media/recording-preview.jpg)](media/recording-demo.mp4)

[영상 보기 (MP4)](media/recording-demo.mp4) · 한국어 녹음 선택 → 동명이인 중 수신자 선택 → 영문 초안 확인 → 승인 후 모의 발송

## 기본 구현 범위

| 단계 | 동작 |
| --- | --- |
| 1. 상태와 저장 | `VoiceMailState`에 전사문, 수신자, 주소록, 초안, 평가·승인 결과를 담습니다. API에서는 LangGraph가 PostgreSQL에 단계별 상태를 저장합니다. |
| 2. 음성 분석과 수신자 확인 | Gemini가 WAV·MP3·M4A 녹음에서 수신자, 영문 제목과 본문을 추출합니다. 주소록에서 한 명만 일치하면 자동 확정하고, 동명이인이면 소속과 주소를 보여 주고 선택을 기다립니다. 이름과 이메일이 모두 미등록이고 녹음에 유효한 이메일이 명시되면 해당 작업의 주소록에 추가합니다. |
| 3. 평가·보완과 승인 | 공손한 어조, 마감 기한의 명확성, 요청의 간결성을 1~5점으로 평가합니다. 4점 이상이거나 두 번 보완하면 최종 승인을 기다립니다. 승인하면 모의 발송하고, 거절하면 종료합니다. |
| 4. 실행과 이력 조회 | `POST /v1/voice-mail/process`로 작업을 시작하고 `GET /v1/voice-mail/{thread_id}/history`에서 최종 초안, 갱신된 주소록과 각 체크포인트를 조회합니다. |

음성 분석·평가·보완 지시문은 한 파일에서 관리합니다. API의 승인 요청은 Slack 링크로 전달할 수 있습니다. 과거 체크포인트에서 제목·본문 또는 보완 피드백을 바꿔 재실행하는 **Time Travel**은 원래 이력을 보존하며, 수정된 초안에는 새 승인이 필요합니다. [프롬프트](./pipeline/prompts.py) · [그래프 흐름](./pipeline/workflow.py)

## 폴더 구조

- `pipeline/` 음성 분석, 프롬프트, 초안 평가·보완과 그래프 상태
- `mail/` 주소록, 메일 초안, 승인과 모의 발송
- `meetings/` 미팅 시간과 시간대 처리
- `templates/` 웹 화면 양식

루트의 `api.py`, `web_preview.py`, `run_voice_mail.py`에서 API, 웹 미리보기, CLI를 각각 실행합니다.

## 실행

프로젝트 디렉터리에서 Python 3.14와 잠긴 의존성을 설치합니다. 음성 처리에는 `GOOGLE_API_KEY`가 필요합니다. 아래 CLI·API 예시는 프로젝트의 로컬 `.env`에서 환경 변수를 읽습니다.

```sh
uv python install 3.14
uv sync --locked
```

터미널에서 바로 실행하려면 녹음 파일을 지정합니다. 동명이인이 있으면 후보 번호를 선택하고, 수신자·제목·본문을 확인한 다음 `y`로 승인합니다. `n` 또는 Enter는 거절입니다. CLI의 체크포인트는 해당 프로세스의 메모리에 보관됩니다.

```sh
uv run --locked --env-file .env python run_voice_mail.py uploads/sample.wav
```

API는 PostgreSQL에 작업 상태와 초안 이력을 저장합니다. `VOICE_MAIL_DATABASE_URL`에 접속 문자열을 설정합니다. 접속 역할에는 데이터베이스 연결, 대상 스키마 사용, 체크포인트 테이블·인덱스 생성, 기존 테이블 마이그레이션 및 읽기·쓰기 권한이 필요합니다. 전용 데이터베이스와 그 소유 역할을 사용할 수 있습니다. 서버가 시작할 때 체크포인트 스키마를 초기화합니다.

```sh
mkdir -p uploads
uv run --locked --env-file .env uvicorn api:app --host 127.0.0.1 --port 8001
```

### 브라우저에서 미팅 초안 보기

다음 명령을 실행하면 브라우저에서 수신자·주제·기준 시간대·미팅 시각을 직접 입력할 수 있습니다. 확인 화면에는 서울과 도쿄의 시작·종료 시각, 일정 초안과 영문 메일 초안이 표시됩니다. 이 화면은 초안 미리보기까지 제공합니다. [로컬 미리보기 열기](http://127.0.0.1:8000)

```sh
uv run --locked python web_preview.py
```

## 운영 API

WAV·MP3·M4A 파일을 서버의 녹음 폴더에 넣고 상대 경로를 전달합니다. 기본 폴더는 `uploads`이며 `VOICE_MAIL_AUDIO_DIR`로 바꿀 수 있습니다. `VOICE_MAIL_API_TOKEN`을 설정하면 모든 운영 요청에 `Authorization: Bearer <토큰>`이 필요합니다. 토큰과 `APPROVAL_BASE_URL`이 모두 비어 있으면 서버가 루프백에서 받은 루프백 호스트 요청만 허용합니다.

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
| `POST /{thread_id}/time-travel` | 아래 JSON 예시 | 선택한 과거 초안에서 새 분기를 실행합니다. |

### 과거 초안 수정과 재실행

이력에서 수신자가 확정된 체크포인트를 선택합니다. `checkpoint_id`에는 선택한 과거 UUID를, `expected_head`에는 이력을 읽은 시점의 최신 UUID를 넣습니다. 평가 직전인 `next: ["critique_draft"]`에서는 `subject`와 `body` 중 바꿀 값을 전달합니다.

```json
{"checkpoint_id":"<평가 직전 ID>","expected_head":"<현재 ID>","subject":"Meeting agenda","body":"Could you review the agenda?"}
```

보완 직전인 `next: ["refine_draft"]`에서는 `feedback`을 바꿀 수 있습니다.

```json
{"checkpoint_id":"<보완 직전 ID>","expected_head":"<현재 ID>","feedback":"요청할 작업과 기한을 첫 문장에 명시"}
```

새 분기는 다시 최종 승인을 받습니다. 최신 체크포인트가 바뀌었으면 서버가 `409`를 반환하므로 이력을 다시 조회합니다.

## Slack 승인 링크

Slack으로 승인 요청을 전달하려면 다음 환경 변수를 API 서버에 설정합니다.

| 변수 | 값 |
| --- | --- |
| `SLACK_APPROVAL_WEBHOOK_URL` | 승인 담당자가 보는 채널의 Slack Incoming Webhook URL |
| `APPROVAL_BASE_URL` | 승인자가 접근할 공개 HTTPS 원점. 경로와 쿼리를 제외한 주소 |
| `APPROVAL_SIGNING_SECRET` | 서명에 사용할 32바이트 이상의 별도 비밀값 |
| `APPROVAL_LINK_TTL_SECONDS` | 유효 시간(초). 기본값 900, 허용 범위 1~86400 |
| `VOICE_MAIL_API_TOKEN` | 운영 API에 사용할 별도 Bearer 토큰 |

승인 대기에 도달하면 응답의 `notification`에 Slack 전달 결과가 표시됩니다. `sent`는 웹훅 성공 응답을 받았다는 뜻입니다. `configuration_required`이면 설정을 확인하고, `delivery_failed`이면 웹훅과 연결 상태를 확인합니다. 두 경우 모두 작업은 승인 대기를 유지합니다. 설정을 적용한 뒤 현재 체크포인트로 `/notify`를 호출해 다시 보낼 수 있습니다.

링크를 가진 사람은 해당 초안을 열고 결정할 수 있으며, 서버는 Slack 사용자 신원을 확인하지 않습니다. 공개 프록시는 `GET /v1/voice-mail/approvals/{token}`과 같은 경로의 `POST`만 전달하도록 설정합니다. GET은 초안을 표시하고, 페이지의 버튼은 쿼리 `?decision=approve` 또는 `?decision=reject`로 POST를 보냅니다. 프록시와 모니터링 로그에서는 승인 경로의 토큰과 인증 헤더를 가립니다.

만료된 링크에는 `410`, 이미 처리되었거나 이전 분기에 속한 링크에는 `409`가 반환됩니다. 링크가 만료되면 작업 이력에서 현재 승인 대기를 확인한 뒤 `/notify`로 새 링크를 받습니다. 같은 체크포인트에 링크를 다시 발급하면 먼저 발급한 링크도 원래 만료 시각 또는 해당 승인 처리 시점까지 유효합니다.

## 검증 범위

기본 구현은 합성 입력과 실제 PostgreSQL을 사용한 로컬 테스트 42개를 통과했습니다. 서버 프로세스를 다시 시작한 뒤 승인 대기 중인 초안을 열고 모의 발송 결과와 주소록을 조회했습니다. 만료된 링크, 수정 전 링크, 중복 승인도 검사했습니다. 이 검증에서는 Gemini 응답과 Slack 전송을 테스트 대역으로 처리했습니다. 실제 Slack 채널에서 공개 HTTPS 승인 페이지를 여는 흐름은 운영 설정 후 확인할 항목입니다. [기본 구현 PR #19](https://github.com/axfehlerlee/kantax_projects/pull/19)

## 녹음 파일로 메일 작성

로컬 API 서버를 실행한 뒤 브라우저에서 `http://127.0.0.1:8000/recording`을 엽니다. 이 화면은 로컬 운영자 모드에서 사용하며 `VOICE_MAIL_API_TOKEN`, `APPROVAL_BASE_URL`, `SLACK_APPROVAL_WEBHOOK_URL`은 미설정 상태여야 합니다. WAV, MP3 또는 M4A 파일(최대 20 MB)을 선택하면 Gemini 분석이 시작됩니다. 필요한 경우 수신자를 고른 뒤 영문 초안을 승인하면 모의 발송 결과를 확인할 수 있습니다. 업로드 사본은 분석 요청이 끝나면 삭제됩니다.
