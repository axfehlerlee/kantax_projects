# Polyglot Voice Mail Agent · Google 버전

짧은 한국어 요청으로 수신자를 고르고 메일 초안을 작성하는 업무 대시보드입니다. 내용을 확인한 뒤 Gmail로 보내고, 원하면 같은 Google 계정의 기본 캘린더에 일정을 추가합니다.

**클라우드 대시보드 — [polyglot-voice-mail.fastapicloud.dev](https://polyglot-voice-mail.fastapicloud.dev/)** · [기본 워크플로 버전](../polyglot-voice-mail-agent/README.md)

배포된 대시보드는 서버에 등록한 Google 계정으로 로그인해야 사용할 수 있습니다. 다른 계정으로 실행하려면 아래 설정을 사용해 별도로 구동하세요.

## 기술 스택

![Python 3.14](media/badges/python.svg)
![uv](media/badges/uv.svg)
![FastAPI](media/badges/fastapi.svg)
![Uvicorn](media/badges/uvicorn.svg)
![a2wsgi](media/badges/a2wsgi.svg)
![HTML](media/badges/html.svg)
![CSS](media/badges/css.svg)
![JavaScript](media/badges/javascript.svg)
![Jinja2](media/badges/jinja2.svg)
![OpenAI gpt-transcribe](media/badges/openai.svg)
![Google OAuth 2.0](media/badges/google-oauth.svg)
![google-auth](media/badges/google-auth.svg)
![Gmail API](media/badges/gmail.svg)
![Google Calendar API](media/badges/google-calendar.svg)
![MediaRecorder](media/badges/mediarecorder.svg)
![Web Audio API](media/badges/web-audio.svg)
![Web Speech API](media/badges/web-speech.svg)
![Requests](media/badges/requests.svg)
![FastAPI Cloud](media/badges/fastapi-cloud.svg)
![Gemini 3.5 Flash-Lite](media/badges/gemini.svg)
![LangChain](media/badges/langchain.svg)
![LangGraph](media/badges/langgraph.svg)
![PostgreSQL](media/badges/postgresql.svg)
![psycopg](media/badges/psycopg.svg)
![LangGraph PostgreSQL Checkpointer](media/badges/postgres-checkpointer.svg)
![Pydantic](media/badges/pydantic.svg)

| 기술 | 사용 용도 |
| --- | --- |
| Python 3.14 · uv | 서버 로직, Python 환경과 의존성 관리 |
| FastAPI · Uvicorn · a2wsgi | HTTPS 서버 진입점과 기존 WSGI 대시보드 연결 |
| HTML · CSS · JavaScript | 모바일 대응 화면, 팝업, 버튼과 음성 명령 처리 |
| Jinja2 | 서버 화면과 6개 언어 이메일 양식 렌더링 |
| MediaRecorder · Web Audio API | 브라우저 녹음과 무음 감지 |
| OpenAI gpt-transcribe · Requests | 서버에서 한국어 음성 받아쓰기 요청 |
| Google OAuth 2.0 · google-auth | 허용 계정 로그인과 Google API 접근 권한 확인 |
| Gmail API · Google Calendar API | 선택한 계정으로 메일 발송, 월간 일정 조회와 중복 확인 후 일정 저장 |
| PostgreSQL · psycopg | 계정별 발송·저장 이력과 메일 중복 비교용 지문 보관 |
| FastAPI Cloud | 대시보드 호스팅과 비공개 환경변수 관리 |
| Web Speech API | 로컬 연습 모드의 브라우저 음성 인식과 안내 음성 |

녹음 파일 분석과 작업·승인 API를 실행할 때는 다음 기술도 사용합니다.

| 기술 | 사용 용도 |
| --- | --- |
| Gemini · LangChain | 녹음 파일에서 수신자와 이메일 초안 추출, 초안 평가·보완 |
| LangGraph | 작업 단계 연결, 승인 대기와 재개, 이전 상태에서 재실행 |
| PostgreSQL · psycopg · LangGraph PostgreSQL Checkpointer | 작업 상태·승인 이력 저장 |
| Pydantic | API 입력과 모델 응답의 데이터 형식 검증 |

## 사용 흐름

마이크를 누르고 말한 뒤 잠시 멈추면 다음 화면으로 넘어갑니다. 듣는 동안에는 “듣고 있어요”, 받아쓰기와 화면 전환 중에는 “말씀을 처리하고 있어요” 팝업이 표시됩니다. 같은 말을 반복하지 말고 결과를 기다려 주세요. 팝업에서 말하기를 마치거나 취소할 수 있습니다. 미팅 편집기와 일정 확인 화면에도 적용됩니다. 직접 입력과 화면 버튼도 사용할 수 있습니다.

마이크 권한이 거절되거나 녹음이 실패하면 오류 팝업이 유지됩니다. 안내를 확인하고 **권한 허용 후 다시 시도**를 선택하세요. Chrome의 사이트 설정과 Mac의 마이크 설정에서 사용 권한을 확인할 수 있습니다. 내장 브라우저에서 계속 차단되면 **앱 주소 복사**로 주소를 복사해 Chrome에서 여세요. 오류 후에는 자동으로 녹음을 다시 시작하지 않습니다.

| 화면 | 짧은 요청 예시 | 결과 |
| --- | --- | --- |
| 대시보드 | “사토상에게 메일”, “사토상에게 선적 관련 메일을 보내줘” | 주소록의 회사·직함·이메일로 수신자 확인 |
| 대시보드 | “주소록 보여줘” 또는 **주소록에서 선택** | 전체 주소록 표시 |
| 수신자 선택 | “한서윤에게 메일”, “서윤”, “두 번째”, “호시 물류” | 해당 후보 선택 |
| 용건 선택 | “약속 시간”, “물건을 조금 더 실어 줘” | 일정 조율 또는 추가 선적 양식으로 초안 작성 |
| 메일 초안 | “보내줘”, “이대로 발송해 주세요” | 현재 초안 발송 후 일정 추가 질문 |
| 일정 추가 | “응”, “달력에도 넣어 주세요” | 새 일정 화면 표시 |
| 일정 입력 | “내일” → “오후 두 시 반” → “한 시간” | 날짜·시작 시각·소요 시간을 나눠 입력 |
| 일정 확인 | “이대로 등록해 주세요” | 표시된 내용으로 저장 후 완료 팝업 |
| 중복 확인 | “그래도 보내줘”, “그래도 저장해줘” 또는 “취소” | 같은 내용 확인 후 명시적으로 진행하거나 돌아가기 |

첫 요청에 모든 정보를 담을 필요가 없습니다. “사토상”처럼 이름만 말해 시작할 수 있고, 성, 이름, 전체 이름으로 선택할 수 있으며 같은 이름의 후보가 여러 명이면 회사나 번호로 구분합니다. 작성 의도가 불확실하면 먼저 작성 여부를 확인합니다. 주소록에서 찾지 못한 이름은 전체 목록에서 직접 선택합니다.

인식하는 표현은 현재 화면에 따라 달라집니다. 아직 대응하지 못하는 표현은 화면 안내와 버튼으로 이어갈 수 있습니다. 일정의 시각 기준은 서울 또는 도쿄 중 선택하며, 연도를 생략한 날짜는 선택한 시간대의 올해로 입력합니다. “내일”과 “모레”도 그 시간대를 기준으로 계산합니다.

## 메일과 일정

- **초안** — 일정 조율·추가 선적 양식을 제공합니다. 제목과 본문은 발송 전에 수정할 수 있습니다. 한국·일본·독일·프랑스·스페인 연락처에는 영문과 현지어 본문을 함께 작성하고, 미국 연락처에는 영문을 작성합니다. 일본어는 비즈니스 경어 양식입니다.
- **품목** — **정해진 시간이나 품목 입력**에서 입력합니다. 품목 표기는 입력한 그대로 본문에 들어갑니다.
- **발송** — 수신자와 초안 확인 후 발송 버튼 또는 명시적인 발송 명령으로 진행합니다. 처음이면 Gmail 연결을 요청합니다.
- **일정** — 발송 후 일정 추가에 동의하면 새 일정을 작성합니다. 기본 캘린더에 저장하며 이 흐름에서는 참석자 초대 알림을 보내지 않습니다.
- **미팅 편집기** — `/meeting`에서 서울·도쿄 시각 비교와 참석자 초대 선택을 사용할 수 있습니다.

## 6개국 연습 주소록

[data/sample_contacts.json](data/sample_contacts.json)에 한국·일본·미국·독일·프랑스·스페인 국적의 합성 연락처를 두 명씩 제공합니다. 이름·회사·직함·이메일·호칭 별칭이 포함되며, 일본의 사토 유키 두 명은 회사로 구분합니다.

| 국적 | 합성 인물 |
| --- | --- |
| 한국 | 한서윤, 류도현 |
| 일본 | Yuki Sato · Aoba Trading, Yuki Sato · Hoshi Logistics |
| 미국 | Avery Brooks, Morgan Reed |
| 독일 | Lena Müller, Felix Weber |
| 프랑스 | Camille Moreau, Émile Laurent |
| 스페인 | Lucía Vega, Mateo Ríos |

연습 연락처는 화면에 표시됩니다. 선택하면 발송과 일정 저장은 모의로 처리됩니다. 실제 주소록을 연결한 서버에서도 연습 연락처를 함께 선택할 수 있습니다. 국적 표시는 합성 인물의 연습용 속성이며, 초안 언어는 연락처의 `country`를 기준으로 결정합니다.

## 헥사고날 구조

도메인 규칙은 표준 라이브러리만 사용합니다. 애플리케이션 유스케이스는 외부 기능을 포트로 요청하고, 실행 시 bootstrap.py가 실제 어댑터를 연결합니다.

```text
polyglot-voice-mail-agent-goolgever/
├── domain/                         # 메일·연락처·일정·상태와 검증 규칙
│   ├── mail_flow.py
│   ├── shipping.py
│   ├── contacts.py
│   ├── calendar.py
│   └── errors.py
├── application/                    # 유스케이스와 외부 포트
│   ├── ports.py                    # 주소록·양식·메일·일정·음성 계약
│   ├── shipping_mail.py            # 주소록 검색과 다국어 초안 작성
│   ├── mail_actions.py             # 선택·작성·발송·일정 저장
│   └── transcription.py            # 음성 전사와 응답 검증
├── adapters/
│   ├── inbound/
│   │   ├── web/                    # HTTP 요청·OAuth 흐름·화면 응답
│   │   └── cli/                    # 녹음 파일 실행과 콘솔 입력
│   └── outbound/                   # Google·OpenAI·Gemini·LangGraph·파일 구현
├── data/
│   └── sample_contacts.json        # 6개국 합성 주소록
├── templates/
│   └── email/                      # 6개 언어 이메일 양식
├── bootstrap.py                    # 포트와 운영 구현의 연결
├── web_preview.py                  # 로컬 웹 실행 진입점
├── cloud_dashboard.py              # 클라우드 웹 실행 진입점
├── api.py                          # 통합 API 실행 진입점
├── run_voice_mail.py                # 녹음 파일 CLI 실행 진입점
├── pyproject.toml
└── uv.lock
```

```mermaid
flowchart LR
    Web[웹·API·CLI 입력 어댑터] --> UseCase[애플리케이션 유스케이스]
    UseCase --> Domain[도메인 규칙·상태]
    UseCase --> Port[포트 계약]
    Out[외부 서비스·파일 어댑터] -. 구현 .-> Port
    Bootstrap[bootstrap.py] --> UseCase
    Bootstrap --> Out
```

예를 들어 발송 요청은 웹 어댑터에서 계정·동의·요청 버전을 확인한 뒤 MailActions.send로 전달합니다. 유스케이스는 도메인 상태를 갱신하고 MailSender 포트로 발송을 요청합니다. 운영에서는 Gmail 구현이 연결되고, 회귀 검사에서는 모의 구현으로 교체합니다. 실제 호출은 유스케이스에서 주입받은 어댑터로 이어지며, 코드 의존성은 어댑터에서 내부 계약을 향합니다.

도메인과 애플리케이션은 Google·OpenAI·FastAPI·Jinja2를 직접 가져오지 않습니다. HTTP 상태 코드 변환·로그인 콜백은 입력 어댑터가, 외부 요청·파일 읽기·양식 렌더링은 출력 어댑터가 담당합니다. 실행 파일 이름과 위 실행 명령은 그대로 사용할 수 있습니다.

## 로컬에서 실행

Python 3.14와 [uv](https://docs.astral.sh/uv/getting-started/installation/)를 준비합니다.

```sh
cd polyglot-voice-mail-agent-goolgever
uv python install 3.14
uv sync --locked
VOICE_MAIL_MODE=demo uv run --locked python web_preview.py
```

Windows PowerShell에서는 마지막 명령 대신 아래를 실행합니다.

```powershell
$env:VOICE_MAIL_MODE = "demo"
uv run --locked python web_preview.py
```

[로컬 대시보드](http://127.0.0.1:8000/)를 열면 연습 모드로 사용할 수 있습니다. 서버 종료는 `Ctrl+C`입니다. 연습 모드는 브라우저의 한국어 음성 인식 지원이 필요하며 직접 입력도 가능합니다.

## 실제 계정과 OpenAI 음성 인식 연결

Google Cloud에서 Gmail API와 Google Calendar API를 사용 설정하고 OAuth 동의 화면과 **웹 애플리케이션** 클라이언트를 만듭니다. 테스트 상태의 OAuth 앱은 사용할 Google 계정을 테스트 사용자로 등록해야 합니다. 리디렉션 URI는 실행 주소의 `/auth/google/callback`으로 등록합니다. [Google OAuth 설정](https://developers.google.com/identity/protocols/oauth2/web-server)

폴더의 로컬 `.env` 또는 호스팅 서비스의 비공개 설정에 다음 항목을 준비합니다.

```dotenv
VOICE_MAIL_MODE=live
VOICE_MAIL_OWNER_EMAIL=owner@example.invalid
OPENAI_API_KEY=replace_with_your_key
GOOGLE_CLIENT_ID=replace_with_your_client_id
GOOGLE_CLIENT_SECRET=replace_with_your_client_secret
GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/auth/google/callback
```

`VOICE_MAIL_OWNER_EMAIL`을 로그인할 본인 계정으로 바꾸세요. API 키는 `gpt-transcribe`를 사용할 수 있는 프로젝트에서 발급합니다. 모델 권한과 키의 오디오 요청 권한을 확인하세요. 설정을 호스팅에 저장한 뒤에는 재배포해야 적용됩니다.

여러 테스트 계정을 허용하려면 비공개 설정 `VOICE_MAIL_ALLOWED_EMAILS`에 이메일을 쉼표로 구분해 넣으세요. 기존 `VOICE_MAIL_OWNER_EMAIL` 계정도 계속 허용됩니다. Google 인증 플랫폼의 테스트 사용자 목록과 앱의 허용 목록 양쪽에 등록되어야 사용할 수 있습니다. 실제 이메일 목록은 저장소에 넣지 않습니다. 각 사용자는 자신의 Google 계정으로 Gmail과 캘린더를 따로 연결하며, 다른 사용자의 작성 화면과 연결 권한은 공유되지 않습니다.

실제 주소록은 저장소 밖의 UTF-8 JSON 파일로 관리하고 `VOICE_MAIL_CONTACTS_FILE`에 경로를 지정합니다. 호스팅에서는 동일한 JSON 배열을 비공개 설정 `VOICE_MAIL_CONTACTS_JSON`으로 넣을 수 있습니다.

```json
[
  {
    "name": "Alex Example",
    "company": "Example Company",
    "title": "Shipping coordinator",
    "email": "alex@example.invalid",
    "aliases": ["알렉스"],
    "company_aliases": ["예시 회사"],
    "country": "US"
  }
]
```

이름과 성은 선택 필드 `given_name`, `family_name`으로 지정할 수 있습니다. 기존 한글 세 글자 이름은 성 한 글자와 이름 두 글자로 나누어 지원하므로 복성은 두 필드로 명시하세요.

위 주소는 형식 예시입니다. 실제 주소록에는 수신자의 정보를 넣으세요. `name`, `company`, `title`, `email`은 필수이고 별칭은 목록입니다. `country`는 국가 코드이며, 일본 수신자는 `ja_name`도 지정할 수 있습니다. `.env`와 실제 주소록은 Git에 포함하지 않습니다.

로컬 실행은 다음과 같습니다.

```sh
uv run --locked --env-file .env python web_preview.py
```

## 메일과 일정 이력

Google 캘린더를 연결하면 대시보드 안에서 기본 캘린더의 월간 화면을 볼 수 있습니다. 이전 달·다음 달로 이동하거나 날짜를 눌러 그날의 일정을 확인하세요. 반복 일정과 종일 일정을 포함하고 시각은 서울 기준입니다. 조회한 Google 일정은 화면에만 표시하며 이력 DB에 복사하지 않습니다. 이력 DB에는 이 앱에서 발송·저장한 작업만 남습니다.

대시보드에서 로그인한 계정의 메일 발송 이력과 캘린더 저장 이력을 확인할 수 있습니다. 제목, 수신자, 처리 시각, 미팅 시각과 Google 처리 ID를 PostgreSQL에 보관합니다. 서버 재시작과 재로그인 후에도 유지되며, 다른 계정의 이력은 표시하지 않습니다. 각 목록에는 최근 20건과 전체 완료 건수가 표시됩니다.

요청을 먼저 기록한 다음 Google에 전송하고, 성공 응답의 ID를 받았을 때만 완료로 표시합니다. 불확실한 결과는 확인 대상으로 남으며 메일을 자동 재발송하지 않습니다. 연습 연락처의 모의 발송과 저장은 실제 이력에 포함하지 않습니다. 이력 기능 연결 전의 Gmail·캘린더 전체 기록을 자동으로 가져오는 기능은 포함하지 않습니다.

메일 발송 전에는 같은 계정의 앱 이력에서 수신자·제목·본문 전체의 중복을 확인합니다. 본문 원문 대신 비교용 지문을 보관합니다. 지문 도입 전 이력은 수신자·제목이 같으면 본문 비교가 불가능함을 알리고 확인을 요청합니다. Gmail 전체 보낸편지함을 검색하는 기능은 포함하지 않습니다. 일정은 저장 전에 현재 Google 기본 캘린더에서 제목·시작과 종료 시각·참석자·설명·장소가 같은 항목을 확인합니다. 중복 확인이 실패하면 저장하지 않습니다. 중복 팝업에서 돌아가서 수정하거나 “그래도 보내기·저장하기”를 선택할 수 있습니다. 음성으로는 “그래도 보내줘·그래도 저장해줘”라는 명시적 요청이 필요합니다.

미팅 편집기는 운영 주소록의 실제 수신자를 사용하고, 현재 선택한 미팅이나 해당 계정의 최근 저장 이력을 입력값으로 불러옵니다. 날짜·시간이 고정된 샘플 주소로 이동하지 않습니다.

호스팅에서는 Neon 연동으로 관리되는 비공개 `DATABASE_URL`을 사용합니다. 별도 PostgreSQL은 `VOICE_MAIL_HISTORY_DATABASE_URL`로 지정할 수 있습니다. 저장소 설정이 없는 운영 서버는 발송 화면을 열지 않습니다. 로컬 검사는 저장소 밖 경로를 `VOICE_MAIL_HISTORY_SQLITE_PATH`에 명시하여 SQLite를 사용할 수 있습니다. 실제 DB 파일과 접속 정보는 Git에 넣지 않습니다.

## HTTPS 서버 배포

서버의 `GOOGLE_REDIRECT_URI`와 Google에 등록한 URI를 배포한 HTTPS 주소의 `/auth/google/callback`으로 맞춥니다. 위 비공개 설정을 등록하고 다음 진입점으로 실행합니다.

```sh
uv run --locked --env-file .env uvicorn cloud_dashboard:app --host 0.0.0.0 --port 8000 --workers 1 --no-access-log
```

호스팅에서 환경변수를 직접 제공하면 `--env-file .env`를 생략합니다. 포트는 호스팅의 요구에 맞게 지정합니다. 세션과 작성 중인 초안은 메모리에 있으므로 프로세스와 인스턴스는 하나씩 사용합니다. 재시작·재배포 후에는 다시 로그인해야 하며 작성 중인 초안은 복구되지 않습니다. 상태 확인 경로는 `/health`입니다.

HTTPS 실제 계정 화면은 브라우저에서 짧게 녹음한 뒤 서버가 OpenAI의 `gpt-transcribe`로 한국어를 받아씁니다. 앱은 받아쓴 문장과 현재 화면을 바탕으로 다음 동작을 선택합니다. 음성 사용료는 연결한 OpenAI 프로젝트에 청구됩니다. [OpenAI 음성 인식](https://developers.openai.com/api/docs/guides/speech-to-text)

## 다른 진입점

- **녹음 파일 분석** — `GOOGLE_API_KEY`를 설정한 뒤 `uv run --locked --env-file .env python run_voice_mail.py uploads/sample.wav`로 Gemini 분석과 승인 후 모의 발송 흐름을 실행합니다.
- **작업·승인 API** — `VOICE_MAIL_DATABASE_URL`에 PostgreSQL 접속 주소를 설정하고 `uv run --locked --env-file .env uvicorn api:app --port 8001 --no-access-log`로 실행합니다. [기본 워크플로 실행 안내](../polyglot-voice-mail-agent/README.md)
- **시연 영상** — [23초 연습 모드 영상](media/dashboard-voice-demo.mp4)은 이전 화면에서 합성 음성으로 작동을 시연합니다. 현재 화면의 음성 입력은 위 설명을 기준으로 사용하세요.

## 문제 해결

| 증상 | 확인할 항목 |
| --- | --- |
| 로그인 후 접근 거절 | Google 테스트 사용자 등록과 앱의 `VOICE_MAIL_OWNER_EMAIL` 또는 `VOICE_MAIL_ALLOWED_EMAILS` 포함 여부 |
| Google의 `redirect_uri_mismatch` | 승인된 URI, `GOOGLE_REDIRECT_URI`, 브라우저 접속 주소의 호스트·포트·경로 |
| 마이크 열기 실패 | 브라우저와 운영체제의 마이크 권한, 입력 장치, HTTPS 연결 |
| OpenAI 사용 권한 안내 | 서버 키의 소속 프로젝트, `gpt-transcribe` 허용, 오디오 요청 권한, 변경 후 재배포 |
| OpenAI 사용 한도 안내 | 프로젝트 잔액과 요청 한도 |
| 이름을 못 찾음 | 한국어 별칭과 회사명 확인 또는 **주소록에서 선택** 사용 |
| 발송 결과 확인 안내 | 같은 계정의 Gmail 보낸편지함에서 수신자와 제목 확인 |
| 서버 재시작 후 로그인 화면 | 다시 로그인하고 새 초안 작성 |

## 언어별 양식 관리

[templates/email](templates/email/)의 en·ko·ja·de·fr·es Jinja2 파일에서 일정 조율·추가 선적 제목과 본문을 관리합니다. 품목과 시간은 선택한 언어의 양식에 삽입합니다. 자유 입력 품목을 자동 번역하는 기능은 없으므로 품목명은 수신자에게 전달할 표기로 입력하세요.

## 검증 범위

한국어 실제 마이크 입력의 운영 서버 받아쓰기 성공과 짧은 사토 호칭의 주소록 후보 전환을 확인했습니다. 합성 주소록 12명은 운영 화면에서도 확인했습니다. 표현별 화면 전환, 나눠 말하는 일정 입력, 발송·저장 호출은 합성 음성과 모의 외부 응답으로 검사했습니다. 성·이름·전체 이름 및 메일 선택 표현 108개, 수신자·용건 재선택과 각 언어의 두 가지 양식을 합성 데이터로 검사했습니다. 새 표현 전체의 실제 발음·기기별 인식률과 실제 Gmail·Calendar 연동 결과는 별도 확인이 필요합니다.
