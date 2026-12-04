# Polyglot Voice Mail Agent · Google 연동판

한국어로 선적 미팅을 요청하면 주소록에서 수신자를 고르고 메일 초안을 작성할 수 있습니다. 초안을 확인한 뒤 Gmail로 보내고, 원하면 같은 계정의 Google 캘린더에 미팅을 저장합니다. 수신 국가가 일본이면 영문 본문에 일본어 경어 본문을 덧붙입니다.

## 먼저 연습 모드로 실행하기

연습 모드에서는 예시 주소록을 사용하고 메일 발송과 일정 저장을 화면에서 체험합니다. Google 계정, API 키, 데이터베이스 없이 시작할 수 있습니다.

1. 저장소를 내려받고 최상위 폴더에서 터미널을 엽니다. `uv`가 없다면 먼저 설치하세요. [uv 설치 안내](https://docs.astral.sh/uv/getting-started/installation/)
2. 아래 명령으로 Google 버전 폴더에 들어가 Python 3.14와 필요한 패키지를 설치합니다.

   ```sh
   cd polyglot-voice-mail-agent-goolgever
   uv python install 3.14
   uv sync --locked
   ```

3. 같은 폴더에서 대시보드를 실행합니다.

   **macOS · Linux**

   ```sh
   VOICE_MAIL_MODE=demo uv run --locked python web_preview.py
   ```

   **Windows PowerShell**

   ```powershell
   $env:VOICE_MAIL_MODE = "demo"
   uv run --locked python web_preview.py
   ```

4. 브라우저에서 대시보드를 열고 **연습 모드 · 모의 발송 및 저장**이 보이는지 확인합니다. 터미널을 열어 둔 채 사용하고, 종료할 때는 `Ctrl+C`를 누르세요. [로컬 대시보드 열기](http://127.0.0.1:8000/)

## 마이크로 메일 한 통 보내기

[![대시보드 마이크를 사용하는 23초 시연](media/dashboard-voice-preview.jpg)](media/dashboard-voice-demo.mp4)

[23초 시연 영상 보기](media/dashboard-voice-demo.mp4) · 연습 모드에서 합성 음성을 인식하고, 인식된 단어를 고쳐 메일과 일정을 만드는 예시입니다.

대시보드의 마이크를 누르고 브라우저의 마이크 사용을 허용하세요. **듣고 있어요**가 보이면 말할 차례입니다. 첫 요청은 글로 입력할 수 있고, 이후 선택과 저장도 화면의 버튼으로 진행할 수 있습니다. 발송·저장 명령이 확정되지 않았다는 안내가 뜨면 다시 말하거나 해당 버튼을 누르세요.

| 현재 화면 | 이렇게 말해 보세요 | 다음 동작 |
| --- | --- | --- |
| 업무 대시보드 | “사토 유키에게 선적 미팅 메일 써 줘” | 새 메일 창에 주소록 후보가 표시됩니다. |
| 수신자 선택 | “두 번째” | 목록의 두 번째 수신자를 선택합니다. 회사·직함·이메일을 먼저 확인하세요. |
| 미팅 용건 | “추가 선적 물품” 또는 “약속 시간” | 선택한 용건에 맞는 제목과 본문이 열립니다. |
| 메일 초안 | “보내줘” | 화면에 보이는 제목과 본문으로 발송하고 “일정표에도 넣을까요?”라고 묻습니다. |
| 일정 추가 질문 | “응” 또는 “일정표에 넣어줘” | 새 일정 화면이 열립니다. “아니요”라고 하면 메일 발송으로 마칩니다. |
| 새 일정 | “3월 18일 오전 10시, 45분” | 선택한 시간대를 기준으로 시작 시각은 10시, 소요 시간은 45분으로 입력됩니다. |
| 입력 내용 확인 | “저장해줘” | 확인한 날짜와 시간으로 일정을 저장합니다. |

품목이나 시간이 정해졌다면 용건을 고르기 전에 **정해진 시간이나 품목 입력**을 펼치세요. 품목명은 입력한 표기 그대로 본문에 들어갑니다. 제목과 본문은 발송 전에 수정할 수 있습니다. 일정에서 연도를 생략하면 선택한 시간대의 올해로 입력됩니다.

## 실제 Gmail로 보내고 캘린더에 저장하기

Google에서 발신 계정을 고르고, 앱이 그 계정으로 메일을 보내거나 일정을 저장하도록 허용하는 방식입니다. 이미 설정된 `.env`와 주소록이 있다면 3단계부터 진행하세요.

### 1. Google Cloud에서 연결 준비

- 한 Google Cloud 프로젝트에서 **Gmail API**와 **Google Calendar API**를 사용 설정합니다. [Google API 사용 설정](https://developers.google.com/workspace/guides/enable-apis)
- OAuth 동의 화면을 구성합니다. 외부 사용자용 앱을 테스트 상태로 운영한다면 사용할 Google 계정을 테스트 사용자에 추가하세요. [동의 화면 설정](https://developers.google.com/workspace/guides/configure-oauth-consent)
- **웹 애플리케이션** 유형의 OAuth 클라이언트를 만들고 승인된 리디렉션 URI에 `http://127.0.0.1:8000/auth/google/callback`을 등록합니다. 발급된 클라이언트 ID와 보안 비밀번호를 다음 단계에서 사용합니다. [OAuth 클라이언트 만들기](https://developers.google.com/workspace/guides/create-credentials)

### 2. 주소록과 설정 파일 준비

실제 주소록은 저장소 밖의 `contacts.json`에 UTF-8로 저장합니다. 아래는 형식 예시입니다. 실제 발송할 때는 받을 수 있는 이메일 주소와 수신자의 정보로 바꾸세요.

```json
[
  {
    "name": "Yuki Sato",
    "company": "Aoba Trading",
    "title": "무역 담당",
    "email": "sato@example.com",
    "aliases": ["사토 유키"],
    "country": "JP",
    "ja_name": "佐藤 由紀"
  }
]
```

`name`, `company`, `title`, `email`은 필수입니다. 한국어로 부를 이름은 `aliases`에, 회사 별칭은 `company_aliases`에 목록으로 적을 수 있습니다. `country`를 `JP`로 설정하면 일본어 본문도 생성되며, `ja_name`은 그 본문에서 사용할 수신자 이름입니다.

Google 버전 폴더의 `.env`에 다음 값을 설정합니다. 기존 파일이 있으면 해당 항목만 추가하거나 수정하세요.

```dotenv
VOICE_MAIL_MODE=live
GOOGLE_CLIENT_ID=발급받은_클라이언트_ID
GOOGLE_CLIENT_SECRET=발급받은_클라이언트_보안_비밀번호
GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/auth/google/callback
VOICE_MAIL_CONTACTS_FILE=~/.config/polyglot-mail/contacts.json
```

`VOICE_MAIL_CONTACTS_FILE`에는 앞에서 저장한 주소록의 실제 경로를 넣으세요. `.env`와 실제 주소록은 로컬에서 관리합니다.

### 3. 발신 계정 선택과 결과 확인

연습 서버를 `Ctrl+C`로 종료하고 **새 터미널**을 Google 버전 폴더에서 엽니다. 기존 환경 파일을 다른 곳에 보관한다면 아래 명령의 `.env` 자리에 그 경로를 넣으세요.

```sh
uv run --locked --env-file .env python web_preview.py
```

1. **실제 발송 · 연결한 Google 계정 사용** 표시를 확인합니다. **Gmail 연결**을 눌러 발신 계정을 선택하고 메일 보내기 권한을 허용합니다. [로컬 대시보드 열기](http://127.0.0.1:8000/)
2. 수신자와 초안을 확인하고 **보내기**를 누르거나 “보내줘”라고 말합니다. 발송한 메일은 선택한 계정의 Gmail **보낸편지함**에서 확인할 수 있습니다.
3. 일정 추가에 동의하고 날짜·시간대·소요 시간을 확인한 뒤 저장합니다. 처음이면 **Google 캘린더 연결 후 일정 저장**에서 발신 계정으로 권한을 허용하세요. 일정은 그 계정의 **기본 캘린더**에 메일 제목으로 등록됩니다.

## 다른 실행 방법

- **참석자에게 캘린더 초대도 보내기** — 대시보드의 **미팅 편집기 열기**에서 서울·도쿄의 시간을 비교하고, 개인 일정 저장 또는 참석자 초대를 선택할 수 있습니다. [미팅 편집기](http://127.0.0.1:8000/meeting)
- **녹음 파일에서 초안 만들기** — WAV·MP3·M4A 파일을 Gemini로 분석하려면 `.env`에 `GOOGLE_API_KEY`를 설정합니다. 예를 들어 파일을 `uploads/sample.wav`에 두고 `uv run --locked --env-file .env python run_voice_mail.py uploads/sample.wav`를 실행합니다. 이 경로에서는 승인한 메일의 발송을 모의 처리합니다.
- **작업 이력과 승인 API 사용하기** — PostgreSQL 데이터베이스를 준비하고 `.env`에 접속 주소 `VOICE_MAIL_DATABASE_URL`을 추가합니다. 아래 명령은 대시보드와 API를 함께 실행합니다. 녹음 분석, Slack 승인 링크, 이전 초안에서 다시 시작하는 방법은 기본판 문서에서 확인할 수 있습니다. [운영 API](../polyglot-voice-mail-agent/README.md#다른-프로그램에서-메일-작업-시작하기) · [이전 초안에서 재실행](../polyglot-voice-mail-agent/README.md#과거-초안-수정과-재실행) · [Slack 승인 링크](../polyglot-voice-mail-agent/README.md#slack에서-초안-승인하기)

  ```sh
  uv run --locked --env-file .env uvicorn api:app --host 127.0.0.1 --port 8001 --no-access-log
  ```

  [API와 함께 실행한 대시보드](http://127.0.0.1:8001/) · [API 문서](http://127.0.0.1:8001/docs)

  로컬 연습 모드에서는 대시보드의 **녹음 파일로 메일 작성**에서 파일을 올려 분석할 수도 있습니다. [녹음 화면 실행 조건](../polyglot-voice-mail-agent/README.md#내-컴퓨터에서-앱-열기)

## 실행 중 막힐 때

| 화면이나 메시지 | 확인할 곳 |
| --- | --- |
| 마이크가 보이지 않거나 짧은 응답을 놓침 | Chrome에서 대시보드의 마이크 권한을 확인하세요. **한국어 음성 인식 설치** 버튼이 보이면 누르세요. “응”은 “일정표에 넣어줘”로도 말할 수 있습니다. |
| `Address already in use` | 같은 포트에서 실행 중인 대시보드가 있다면 그 화면을 사용하세요. 모드를 바꿀 때는 기존 서버를 실행한 터미널에서 `Ctrl+C`로 종료한 뒤 다시 실행하세요. |
| Google 로그인에서 `redirect_uri_mismatch` | Google에 등록한 리디렉션 URI와 `GOOGLE_REDIRECT_URI`가 경로까지 정확히 같은지 확인하세요. 대시보드도 그 주소의 호스트와 포트로 여세요. |
| 발송 결과를 확인하라는 안내 | 같은 계정의 보낸편지함에서 수신자와 제목을 먼저 확인하세요. 서버를 다시 시작했거나 연결이 만료됐다면 대시보드에서 Google 계정을 다시 연결하세요. |
