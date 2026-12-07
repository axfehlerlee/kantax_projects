# Polyglot Voice Mail Agent · Google 버전

짧은 한국어 음성 명령으로 메일을 작성하고, 확인 후 Gmail 발송과 Google 캘린더 저장까지 이어가는 업무 대시보드입니다. 보낸 메일과 저장한 일정은 계정별 이력으로 남고, 음성 일정 전용 캘린더를 대시보드 안에서 볼 수 있습니다.

**[운영 대시보드 열기](https://polyglot-voice-mail.fastapicloud.dev/)** · [기본 워크플로 버전](../polyglot-voice-mail-agent/README.md) · [기존 시연 영상](media/dashboard-voice-demo.mp4)

## 바로 사용하기

1. 운영 대시보드 주소를 **외부 Chrome 브라우저**에서 엽니다. 외부 브라우저의 실제 마이크 입력은 수동 실행 성공 결과로 확인했습니다.
2. 서버에 허용된 Google 계정으로 로그인합니다.
3. 마이크를 누르고 주소록에 있는 이름과 용건을 말합니다. 예: “사토상에게 선적 관련 메일을 보내줘”.
4. 회사·직함·이메일을 보고 수신자를 고른 뒤 용건을 선택합니다.
5. 초안을 확인하고 “보내줘”라고 말합니다. 처음 사용하는 계정은 Google에서 메일 발송 권한을 먼저 허용하고, 돌아온 뒤 발송을 요청합니다.
6. “일정표에도 넣을까요?”에 동의하면 날짜·시각·소요 시간을 입력하고 “저장해줘”라고 말합니다. 처음에는 캘린더 사용 권한 확인이 필요합니다.

메일 발송 후 일정 추가를 취소했더라도 완료 화면의 **일정 작성 이어가기**로 다시 열 수 있습니다. 마이크로 “일정표에 넣어줘”라고 말해도 됩니다. 메일을 다시 발송하지 않으며, 날짜·시각 확인과 “저장해줘” 요청 후에 일정을 저장합니다. 이미 저장한 일정에는 이 버튼이 표시되지 않습니다.

로그인은 본인 확인이며, Gmail 발송과 캘린더 사용은 각각 별도 승인입니다. 메일은 선택한 Google 계정으로 발송하고 일정도 같은 계정의 `Polyglot 음성 일정` 전용 캘린더에 저장합니다. 배포된 앱은 등록된 계정만 사용할 수 있으며, 다른 계정으로 운영하려면 아래 설정으로 별도 실행하세요.

## 짧게 말하며 진행하기

마이크를 누르고 한 가지 요청을 말한 뒤 잠시 멈추세요. 첫 문장에 모든 정보를 넣을 필요는 없습니다. 날짜와 시각도 나누어 입력할 수 있습니다. 화면의 입력란과 버튼으로도 같은 작업을 할 수 있습니다.

| 화면 | 요청 예시 | 다음 동작 |
| --- | --- | --- |
| 대시보드 | “사토상에게 메일”, “사토상에게 선적 관련 메일 보내줘” | 주소록에서 수신자 확인 |
| 대시보드 | “주소록 보여줘” | 전체 후보 표시 |
| 수신자 선택 | “서윤”, “한서윤에게 메일”, “두 번째”, “호시 물류” | 이름·회사·후보 번호로 선택 |
| 용건 선택 | “약속 시간”, “추가 선적 물품” | 해당 양식으로 초안 작성 |
| 메일 초안 | “보내줘”, “이대로 발송해 주세요” | 현재 초안 발송 후 일정 추가 질문 |
| 일정 추가 질문 | “응”, “달력에도 넣어 주세요” | 새 일정 화면 표시 |
| 일정 입력 | “내일” → “오후 두 시 반” → “30분” | 날짜·시작 시각·소요 시간 입력 |
| 일정 저장 | “저장해줘”, “이대로 등록해 주세요” | 저장 후 완료 팝업 표시 |
| 중복 확인 | “그래도 보내줘”, “그래도 저장해줘”, “취소” | 명시적으로 진행하거나 돌아가기 |
| 미팅 편집기 | “도쿄 오후 4시로 바꿔 줘”, “소요 시간 45분” | 변경 전후를 확인하고 양식에 적용 |

같은 이름의 후보는 회사나 번호로 구분합니다. 요청이 불분명하면 작성 여부를 다시 묻고, 일치하는 이름이 없으면 주소록에서 직접 선택할 수 있습니다. 인식 가능한 명령은 현재 화면에 따라 달라집니다.

일정 입력의 기준 지역은 서울 또는 도쿄입니다. 연도를 생략한 날짜는 선택한 시간대의 올해로, “내일”과 “모레”는 그 시간대의 날짜를 기준으로 계산합니다.

## 마이크 팝업과 권한

| 팝업 상태 | 의미와 사용법 |
| --- | --- |
| 마이크를 여는 중이에요 | 입력 장치를 준비하는 중입니다. |
| 듣고 있어요 | 녹음 중입니다. 말한 뒤 잠시 멈추거나 **말하기 마치기**를 누르세요. |
| 말씀을 처리하고 있어요 | 음성을 처리하거나 다음 화면을 준비하는 중입니다. 결과를 기다리면 됩니다. |
| 마이크 사용이 차단됐어요 | 권한 안내를 확인한 뒤 **권한 허용 후 다시 시도**를 누르세요. |
| 음성 입력을 마치지 못했어요 | 입력 장치·연결 상태를 확인하고 다시 시도하거나 직접 입력하세요. |

듣기·처리·오류 안내는 메일 작성 단계, 미팅 편집기, 일정 확인 화면에 공통으로 적용됩니다. 녹음 오류가 나도 팝업은 유지되며, 자동으로 녹음을 다시 시작하지 않습니다. **듣기 취소**로 녹음을 중단하거나 받아쓰기 결과의 후속 동작을 취소할 수 있습니다. 발송·저장 요청을 이미 보낸 뒤에는 결과를 확인하세요.

내장 브라우저에서는 마이크가 차단될 수 있습니다. 오류 팝업의 **앱 주소 복사**로 주소를 복사해 외부 Chrome에서 여세요. 권한은 Chrome 주소창의 사이트 설정과 Mac의 **시스템 설정 → 개인정보 보호 및 보안 → 마이크**에서 확인할 수 있습니다. 입력 장치가 맞는지도 확인하세요.

운영 앱은 말한 구간을 OpenAI에 보내 한국어 텍스트로 변환한 뒤, 현재 화면의 명령으로 처리합니다. 음성 사용료는 서버에 연결한 OpenAI 프로젝트에 청구됩니다.

## 메일·일정·중복 확인

- **메일 초안**: 일정 조율과 추가 선적 양식을 제공합니다. 제목과 본문은 발송 전에 수정할 수 있습니다.
- **언어**: `country`가 한국·일본·독일·프랑스·스페인이면 영문과 현지어를 함께 작성하고, 미국 또는 국가 정보가 없으면 영문을 작성합니다. 일본어는 비즈니스 경어 양식입니다.
- **품목**: **정해진 시간이나 품목 입력**에서 지정합니다. 자유 입력 품목은 자동 번역하지 않으므로 전달할 언어로 입력하세요.
- **일정**: 메일 발송 후 일정 추가에 동의하면 새 일정을 작성합니다. 이 흐름은 참석자 초대 없이 개인 일정으로 저장합니다.
- **미팅 편집기**: 실제 운영 주소록을 사용하고, 현재 선택한 미팅 또는 계정의 최근 저장 이력을 불러옵니다. 서울·도쿄 시간 비교, 변경 내용 확인, 참석자 초대 여부 선택을 제공합니다.

| 중복 확인 대상 | 비교 기준 | 확인 범위 |
| --- | --- | --- |
| 메일 | 같은 계정의 수신자·제목·본문 전체 | 이 앱의 발송 이력. 본문 원문 대신 비교용 지문 보관 |
| 일정 | 제목·시작과 종료 시각·참석자·설명·장소 | 현재 Google 음성 일정 전용 캘린더 |

중복이 있으면 확인 팝업을 띄우고 실행을 멈춥니다. 돌아가서 수정하거나 **그래도 보내기·저장하기**를 선택할 수 있습니다. 음성으로도 “그래도 보내줘·그래도 저장해줘”라는 명시적 요청이 필요합니다.

메일 지문 도입 전의 이력은 수신자·제목이 같으면 본문 비교가 불가능함을 알리고 확인을 요청합니다. Gmail 전체 보낸편지함을 검색하는 기능은 포함하지 않습니다. 중복 조회가 실패하면 발송·저장을 진행하지 않으며, 일정 조회만 실패한 경우에는 내용을 수정해 다시 요청할 수 있습니다. 실제 발송·저장 결과가 불확실한 경우에는 화면 안내에 따라 기존 요청의 결과부터 확인하세요.

## 대시보드에 남는 기록

Google 캘린더를 연결하면 계정별 `Polyglot 음성 일정` 캘린더를 한 번 생성하고 재사용합니다. 대시보드는 이 앱에서 만든 일정만 표시하며, 이전·다음 달과 날짜별 일정을 확인할 수 있습니다. 반복 일정과 종일 일정을 포함하며 표시 시각은 서울 기준입니다. 조회한 Google 일정은 화면에만 표시합니다. 기본 캘린더의 기존 일정은 옮기거나 지우지 않습니다. 전용 캘린더에 직접 추가한 일반 일정은 표시하지 않습니다.

기존 연결 계정도 전용 캘린더 생성 권한(`calendar.app.created`)을 다시 허용해야 할 수 있습니다. 캘린더를 만드는 도중 응답이 끊겨 생성 여부가 불확실하면 자동으로 다시 만들지 않고 연결 확인 안내를 표시합니다. Google이 사용량 제한으로 명확히 거절한 경우에는 잠시 후 다시 시도할 수 있습니다.

메일·일정 처리 이력은 PostgreSQL에 계정별로 보관합니다. 제목, 수신자, 처리 시각, 미팅 시각, Google 처리 ID를 표시하며 최근 20건과 전체 완료 건수를 확인할 수 있습니다. 요청을 먼저 기록하고 Google 성공 응답을 받았을 때만 완료로 표시합니다. 불확실한 메일은 자동 재발송하지 않습니다.

미팅 편집기에서 이전 일정을 불러올 때는 연락처의 원래 식별값으로 수신자를 복원합니다. 식별값이 없는 이전 이력은 이메일·이름으로 한 명이 확인될 때만 선택하며, 동명이인 등으로 모호하면 다시 선택해야 합니다.

DB 이력은 서버 재시작과 재로그인 후에도 유지됩니다. 다른 계정의 이력은 표시하지 않습니다. 연습 연락처의 모의 작업과 이력 기능 도입 전의 Gmail·캘린더 기록은 실제 처리 이력에 자동으로 포함되지 않습니다.

## 초안 체크포인트 조회와 음성 복원

초안을 만들거나 수정하면 `refine_draft → critique_draft → request_approval` 노드가 실행되고 승인 대기에서 멈춥니다. 이 그래프의 보완 노드는 사용자가 지정한 제목·본문 수정을 적용하며, 평가 노드는 수신자·제목·본문 형식을 검사합니다. AI가 어조나 업무 품질을 채점하는 녹음 파일 워크플로와는 별도입니다.

- **초안 변경 이력**에서 제목·본문, `thread_id`, `checkpoint_id`, 다음 노드인 `next`를 확인합니다.
- “초안 이력 보여 줘”, “이전 초안으로 돌아가 줘”, “두 번째 초안으로 돌아가 줘”로 조회·복원할 수 있습니다.
- “평가 직전으로 돌아가서 제목을 선적 일정 확인으로 바꿔 줘”처럼 복원과 제목 수정을 함께 요청할 수 있습니다. 평가 직전과 보완 직전 저장 지점을 지원합니다.
- 복원은 원래 이력을 보존한 새 분기를 만들고 승인을 초기화합니다. 복원 후 내용을 확인하고 별도로 보내기를 승인해야 합니다.
- 다른 화면에서 작업이 바뀌면 오래된 `expected_head` 요청을 거절합니다. 현재 수신자가 달라진 저장 지점도 자동 적용하지 않습니다.
- 아직 발송을 요청하지 않은 저장 초안은 재로그인·서버 재시작 후 **이 초안 이어서 검토**로 다시 열 수 있습니다. 발송을 요청했거나 결과 확인이 필요한 초안은 먼저 발송 이력을 확인해야 합니다.

운영에서는 기존 이력 DB 연결을 사용하는 `PostgresSaver`가 계정별 체크포인트를 보관합니다. 연습 모드는 `InMemorySaver`를 사용하므로 서버 종료 후 이력이 사라집니다. 저장된 초안은 본인 계정에서만 조회할 수 있습니다. 이미 보낸 메일 회수나 저장된 일정 취소는 포함하지 않습니다.

| 요청 | 동작 |
| --- | --- |
| `GET /mail/checkpoints` | 계정별 초안과 저장 지점 화면 |
| `GET /mail/checkpoints/json?thread=작업ID` | 저장 지점의 상태·다음 노드·부모 ID 조회 |
| `POST /mail/checkpoints/restore` | 저장 지점을 선택해 복원 |
| `POST /mail/checkpoints/command` | 복원 명령과 제목·본문 수정 적용 |
| `POST /mail/checkpoints/reopen` | 발송 전 저장 초안 다시 열기 |

조회와 변경은 Google 로그인·허용 계정 검사를 거칩니다. 변경 요청은 현재 화면의 CSRF 값과 저장 지점 검증이 필요합니다. 기존 `/v1/voice-mail` 녹음 작업 API는 별도 진입점에서 사용합니다.

## 연습 주소록과 다국어 양식

[data/sample_contacts.json](data/sample_contacts.json)에 6개국 합성 연락처를 두 명씩 제공합니다. 이름·회사·직함·이메일과 호칭 별칭이 포함됩니다.

| 국적 | 합성 인물 |
| --- | --- |
| 한국 | 한서윤, 류도현 |
| 일본 | Yuki Sato · Aoba Trading, Yuki Sato · Hoshi Logistics |
| 미국 | Avery Brooks, Morgan Reed |
| 독일 | Lena Müller, Felix Weber |
| 프랑스 | Camille Moreau, Émile Laurent |
| 스페인 | Lucía Vega, Mateo Ríos |

기본 설정에서 연습 연락처를 선택하면 메일과 일정은 모의 처리됩니다. 아래의 테스트 수신함 설정을 명시적으로 켜면 합성 연락처도 실제 발송 대상으로 바뀝니다. 실제 발송은 비공개 설정에 등록한 실제 연락처로 진행하세요. 국적 표시는 합성 인물의 연습용 속성이며 초안 언어는 연락처의 `country`를 기준으로 결정합니다.

양식은 [templates/email](templates/email/)의 en·ko·ja·de·fr·es Jinja2 파일에서 관리합니다. 언어마다 일정 조율과 추가 선적 제목·본문을 변경할 수 있습니다.

## 실행 확인 범위

| 확인 항목 | 확인 방법과 범위 |
| --- | --- |
| 외부 브라우저 실행·실제 마이크 입력 | 실사용 결과에 따른 수동 실행 성공 확인. 자동 검사 결과와 구분 |
| 실제 다국어 메일·캘린더 | 받은편지함의 제목·영어/현지어 본문과 Google 일정의 날짜·시간을 대조하는 확인 절차. 실제 계정 설정 필요. 음성 인식 검사와 별도 수행 |
| 중복 일정·마이크 오류 안내 | 운영 화면에서 기존 일정 중복 팝업, 권한 거절 안내 유지·재시도 확인 |
| 기능 회귀 | 상태 전이·이력·중복·실패 후 재시도·전용 캘린더·테스트 수신함·국제어 제목의 합성 기능 검사 통과 |
| 표현·양식·브라우저 흐름 | 이름 표현 108개, 합성 연락처 12명별 양식, 모바일 음성 여정과 녹음 업로드·권한 거절 후 재시도를 합성 입력·모의 외부 응답으로 검사 |

모든 문장·발음·기기·운영체제의 인식률을 보장하지 않습니다. 합성 검사와 실제 Google 연동 결과는 구분합니다. [기존 23초 시연 영상](media/dashboard-voice-demo.mp4)은 이전 화면의 연습 모드와 합성 음성 시연이며 현재 운영 화면 전체를 보여 주는 영상은 아닙니다.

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
| Python 3.14 · uv | 서버 로직과 Python 환경·의존성 관리 |
| FastAPI · Uvicorn · a2wsgi | 웹 실행과 기존 WSGI 대시보드 연결 |
| HTML · CSS · JavaScript | 모바일 대응 화면, 팝업과 음성 명령 처리 |
| Jinja2 | 웹 화면과 6개 언어 이메일 양식 렌더링 |
| MediaRecorder · Web Audio API | 브라우저 녹음과 무음 감지 |
| OpenAI gpt-transcribe · Requests | 서버에서 한국어 음성 받아쓰기 요청 |
| Google OAuth 2.0 · google-auth | 허용 계정 로그인과 Google API 권한 확인 |
| Gmail API · Google Calendar API | 다국어 메일 발송, 계정별 전용 캘린더 생성·조회·일정 저장 |
| PostgreSQL · psycopg | 계정별 처리 이력·캘린더 연결값·메일 중복 비교용 지문 보관 |
| FastAPI Cloud | 대시보드 호스팅과 비공개 설정 관리 |
| Web Speech API | 로컬 연습 모드의 브라우저 음성 인식과 안내 음성 |
| Gemini · LangChain · LangGraph | 녹음 파일 분석, 초안 평가·보완, 승인 대기와 재개 |
| LangGraph PostgreSQL Checkpointer · Pydantic | 작업·승인 상태 저장과 API 데이터 검증 |

## 로컬에서 연습하기

Python 3.14와 [uv](https://docs.astral.sh/uv/getting-started/installation/)를 준비한 뒤 실행합니다.

```sh
cd polyglot-voice-mail-agent-goolgever
uv python install 3.14
uv sync --locked
VOICE_MAIL_MODE=demo uv run --locked python web_preview.py
```

Windows PowerShell에서는 마지막 명령을 다음과 같이 실행합니다.

```powershell
$env:VOICE_MAIL_MODE = "demo"
uv run --locked python web_preview.py
```

외부 브라우저에서 [로컬 대시보드](http://127.0.0.1:8000/)를 여세요. 연습 모드는 실제 메일·일정을 전송하지 않습니다. 브라우저의 한국어 음성 인식 지원이 필요하며 직접 입력도 사용할 수 있습니다. 서버 종료는 `Ctrl+C`입니다.

### 한 수신함으로 다국어 실제 발송 확인

비공개 설정 `VOICE_MAIL_TEST_RECIPIENT`에 실제 수신 주소를 지정하면 주소록의 인물·회사·국적·식별값을 보존하면서 모든 표시·발송 주소를 그 수신함으로 연결합니다. 실제 발송 모드에서는 합성 연락처도 실제 메일을 보내며, 화면에 이를 표시합니다. 명시적 연습 모드에서는 모의 발송을 유지합니다. 연락처별 메일 언어는 비공개 `VOICE_MAIL_CONTACT_COUNTRIES_JSON`의 연락처 식별값과 국가 코드로 보완할 수 있습니다. 설정을 비우면 원래 주소록의 이메일을 다시 사용합니다. 국가 보완 코드에는 KR·JP·US·DE·FR·ES를 사용합니다. 잘못된 수신 주소나 국가 설정은 읽기 오류로 처리합니다. 실제 주소와 개인별 설정은 저장소에 넣지 마세요.

## 실제 계정으로 실행하기

### Google·OpenAI·DB 설정

Google Cloud에서 Gmail API와 Google Calendar API를 사용 설정하고 OAuth 동의 화면과 **웹 애플리케이션** 클라이언트를 만듭니다. 테스트 상태의 OAuth 앱은 사용할 계정을 테스트 사용자로 등록해야 합니다. 승인된 리디렉션 URI는 실행 주소의 `/auth/google/callback`으로 지정합니다. [Google OAuth 설정](https://developers.google.com/identity/protocols/oauth2/web-server)

로컬 `.env` 또는 호스팅의 비공개 설정에 다음 값을 준비합니다. 예시의 값은 실제 설정으로 바꾸세요.

```dotenv
VOICE_MAIL_MODE=live
VOICE_MAIL_OWNER_EMAIL=owner@example.invalid
OPENAI_API_KEY=replace_with_your_key
GOOGLE_CLIENT_ID=replace_with_your_client_id
GOOGLE_CLIENT_SECRET=replace_with_your_client_secret
GOOGLE_REDIRECT_URI=http://127.0.0.1:8000/auth/google/callback
DATABASE_URL=replace_with_postgresql_connection_url
VOICE_MAIL_CONTACTS_FILE=/absolute/path/to/contacts.json
```

OpenAI 키에는 `gpt-transcribe`와 오디오 요청 권한이 필요합니다. [OpenAI 음성 인식 안내](https://developers.openai.com/api/docs/guides/speech-to-text)

여러 계정을 허용하려면 `VOICE_MAIL_ALLOWED_EMAILS`에 이메일을 쉼표로 구분해 지정합니다. 기존 `VOICE_MAIL_OWNER_EMAIL` 계정도 계속 허용됩니다. Google 테스트 사용자 목록과 앱의 허용 목록 양쪽에 등록해야 합니다. 실제 이메일 목록과 자격증명은 Git에 넣지 않습니다.

운영 호스팅에서는 Neon 연동이 제공하는 비공개 `DATABASE_URL`을 사용합니다. 별도 PostgreSQL은 `VOICE_MAIL_HISTORY_DATABASE_URL`로 지정할 수 있습니다. 로컬 검사에만 사용할 SQLite 파일은 저장소 밖 경로를 `VOICE_MAIL_HISTORY_SQLITE_PATH`로 명시할 수 있습니다.

### 실제 주소록

회사 주소록은 저장소 밖의 UTF-8 JSON 파일로 준비하고 `VOICE_MAIL_CONTACTS_FILE`로 연결합니다. 호스팅에서는 파일 대신 같은 JSON 배열을 비공개 `VOICE_MAIL_CONTACTS_JSON`에 넣을 수 있습니다.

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

위 연락처는 형식 예시입니다. `name`, `company`, `title`, `email`은 필수이며 별칭은 목록입니다. `given_name`, `family_name`으로 성과 이름을 구분할 수 있습니다. 기존 한글 세 글자 이름은 성 한 글자와 이름 두 글자로 나누므로 복성은 두 필드를 명시하세요. 일본어 이름은 `ja_name`으로 지정할 수 있습니다.

Google 연락처를 자동으로 가져오는 기능은 포함하지 않습니다. 실제 주소록과 `.env`는 Git 추적에서 제외하세요.

### 로컬 실행과 HTTPS 배포

```sh
uv run --locked --env-file .env python web_preview.py
```

HTTPS 호스팅에서는 `GOOGLE_REDIRECT_URI`와 Google의 승인된 리디렉션 URI를 `https://서비스주소/auth/google/callback`으로 맞추고 다음 진입점을 실행합니다.

```sh
uv run --locked --env-file .env uvicorn cloud_dashboard:app --host 0.0.0.0 --port 8000 --workers 1 --no-access-log
```

호스팅이 환경변수를 제공하면 `--env-file .env`를 생략합니다. 포트는 호스팅 설정에 맞춥니다. 운영 진입점은 실제 발송 모드, 허용 계정, HTTPS Google 로그인, 이력 저장소 설정이 필요합니다. 상태 확인 경로는 `/health`입니다.

프로세스와 인스턴스는 하나씩 사용합니다. 로그인·Google 연결 권한·작성 중인 초안은 서버 메모리에 있으므로 재시작·재배포 후 다시 연결하고 새 초안을 작성해야 합니다. DB에 저장된 완료 이력과 초안 체크포인트는 유지됩니다. 아직 발송을 요청하지 않은 저장 초안은 초안 변경 이력에서 다시 열 수 있습니다.

## 헥사고날 구조

도메인은 메일·일정의 규칙과 상태를, 애플리케이션은 작업 순서를 담당합니다. 외부 서비스는 포트로 요청하고 `bootstrap.py`가 실제 구현을 연결합니다.

아래는 주요 파일을 표시한 구조입니다. 외부 서비스 호출은 `adapters/outbound`, 웹·콘솔 입력은 `adapters/inbound`에 둡니다.

```text
polyglot-voice-mail-agent-goolgever/
├── domain/                         # 외부 서비스와 독립적인 규칙·상태
│   ├── shipping.py                # 연락처 식별값·이름·국가 검증
│   ├── mail_flow.py               # 메일·일정 작성 상태
│   ├── activity.py                # 처리 이력 데이터
│   ├── calendar.py                # 일정 초안과 저장 전 검증
│   └── duplicates.py              # 중복 확인·명시적 승인 규칙
├── application/
│   ├── ports.py                    # 외부 기능 계약
│   ├── shipping_mail.py            # 주소록 검색과 다국어 초안
│   ├── mail_actions.py             # 선택·발송·일정 저장
│   ├── activity_journal.py         # 외부 실행 전후 이력 기록
│   ├── draft_history.py            # 초안 이력·복원·재승인
│   ├── voice_calendar.py           # 전용 캘린더 생성·재사용
│   ├── calendar_view.py            # 월간 달력과 날짜별 일정
│   └── transcription.py            # 받아쓰기 결과 검증
├── adapters/
│   ├── inbound/
│   │   ├── web/
│   │   │   ├── dashboard.py       # 대시보드·미팅 편집기 요청
│   │   │   ├── mail_controller.py # 메일 작성·발송·일정 요청
│   │   │   ├── audio_request.py   # 녹음 업로드 검증
│   │   │   └── api.py             # 작업·승인 API
│   │   └── cli/                   # 녹음 파일·콘솔 입력
│   └── outbound/
│       ├── google_identity.py     # Google 로그인·서비스 권한
│       ├── google_mail.py         # Gmail·다국어 MIME 전송
│       ├── google_events.py       # 전용 캘린더·일정 생성·조회
│       ├── dashboard_checkpoints.py # LangGraph·계정별 체크포인터
│       ├── sql_calendars.py       # 계정별 전용 캘린더 연결값 저장
│       ├── sql_activity.py        # 처리 이력·중복 비교값 저장
│       ├── file_contacts.py       # 주소록·테스트 수신함 설정
│       ├── openai_transcription.py # 음성 받아쓰기
│       └── jinja_mail_templates.py # 다국어 메일 양식 렌더링
├── templates/
│   ├── email/                      # 6개 언어 양식
│   ├── checkpoint_history.html    # 초안 저장 지점·복원 화면
│   ├── calendar_month.html        # 전용 캘린더 월간 화면
│   ├── activity_history.html      # 계정별 처리 이력
│   └── voice_feedback.js           # 공통 마이크 상태·오류 팝업
├── data/sample_contacts.json       # 합성 주소록
├── bootstrap.py                    # 포트와 운영 구현 연결
├── web_preview.py                  # 로컬 웹 진입점
├── cloud_dashboard.py              # 클라우드 웹 진입점
├── api.py                          # 통합 API 진입점
├── run_voice_mail.py                # 녹음 파일 CLI 진입점
├── pyproject.toml
└── uv.lock
```

```mermaid
flowchart LR
    Web[웹·API·CLI 입력] --> UseCase[애플리케이션 유스케이스]
    UseCase --> Domain[도메인 규칙·상태]
    UseCase --> Port[포트 계약]
    Out[Google·OpenAI·SQL 등 외부 어댑터] -. 구현 .-> Port
    Bootstrap[bootstrap.py] --> UseCase
    Bootstrap --> Out
```

도메인과 애플리케이션은 Google·OpenAI·FastAPI·Jinja2를 직접 가져오지 않습니다. 발송 요청은 웹 어댑터의 계정·요청 검증을 거쳐 `MailActions.send`로 전달되며, 운영에서는 주입된 Gmail 어댑터를 호출합니다. 자동 검사에서는 외부 구현을 모의 구현으로 교체합니다.

캘린더 연결은 `VoiceCalendar`가 `CalendarBindings` 포트로 계정별 연결값을 확인하고, 새 연결일 때만 `CalendarCreator` 포트로 생성을 요청합니다. `bootstrap.py`가 각각 SQL 저장소와 Google 캘린더 구현을 연결합니다. 일정 조회·저장에는 여기서 확인한 같은 캘린더 식별값을 전달합니다.

## 다른 진입점

- **녹음 파일 분석**: `GOOGLE_API_KEY`를 설정한 뒤 `uv run --locked --env-file .env python run_voice_mail.py uploads/sample.wav`로 Gemini 분석과 승인 후 모의 발송 흐름을 실행합니다.
- **작업·승인 API**: `VOICE_MAIL_DATABASE_URL`에 PostgreSQL 주소를 설정하고 `uv run --locked --env-file .env uvicorn api:app --port 8001 --no-access-log`로 실행합니다. [기본 워크플로 실행 안내](../polyglot-voice-mail-agent/README.md)

## 문제가 생기면

| 증상 | 확인할 내용 |
| --- | --- |
| 로그인 후 접근 거절 | Google 테스트 사용자 등록과 앱의 허용 계정 설정 |
| 마이크 팝업에 권한 차단 표시 | 외부 Chrome에서 열기, 사이트·운영체제 마이크 권한 허용 |
| 듣고 있지만 목소리가 안 잡힘 | 입력 장치, 시스템 입력 음량, 선택한 마이크 확인 |
| 처리 중 음성 서버 오류 | 네트워크, OpenAI 프로젝트의 키·모델 권한·잔액·요청 한도 |
| 이름을 못 찾음 | 한국어 별칭·회사명 확인 또는 주소록에서 직접 선택 |
| 중복 확인 팝업 | 기존 내용을 확인한 뒤 돌아가서 수정하거나 명시적으로 진행 |
| 발송 결과가 불확실하다는 안내 | 같은 계정의 Gmail 보낸편지함에서 먼저 결과 확인 |
| 이력 저장소 연결 안내 | 비공개 DB 설정과 연결 상태 확인 |
| Google의 redirect_uri_mismatch | Google 등록 URI·서버 설정·실제 접속 주소의 호스트·포트·경로 일치 |
| 서버 재시작 후 로그인 화면 | 다시 로그인하고 Gmail·캘린더 사용 권한 확인 |
