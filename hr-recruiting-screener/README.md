# 칸트물류 채용 서류 심사 · 면접 가이드 자동화 에이전트 (`hr-recruiting-screener`)

[칸트물류 면접 체험](https://kant-logistics-careers.vercel.app/) · [체험 방법과 이용 한도](SHOWCASE_LIVE.md)

본인의 텍스트 PDF로 면접 질문을 연습할 수 있습니다. 기본 연습은 규칙을 사용합니다. 실시간 검토가 열려 있을 때는 Claude Code와 Codex가 6개 역할을 나눠 검토 의견 5개와 면접 질문 3개를 만듭니다. 동일 IP 10분당 1건, 전체 시간당 최대 6건입니다.

> **4계층 클린 아키텍처 · 복합 멀티 에이전트(LangGraph) · Streamable HTTP MCP · Langfuse 중앙 프롬프트 & 트레이싱 · AsyncPostgresSaver 기반 서류 심사 및 대면 면접관 브리핑 시스템**

지원자의 이력서·포트폴리오에서 원문 페이지 근거가 검증된 사실을 추출하고, 사내 연봉 밴드 MCP를 조회한 뒤, **부서별 반복 채용 체크리스트(SOP)와 1~5점 척도**를 적용한 **실무 3명 · HR 2명의 다수결 찬반 토론**과 **최대 2회 조정**을 거쳐 서류 심사 위원장이 서류 단계 의견과 **대면 면접 질문 3개**를 확정합니다. 이 시스템은 **채용 여부를 결정하거나 표시하지 않습니다.** 대면 면접 후보로 분류된 지원자의 **만나는 이유·원문 근거 · 사람이 확인할 조건 · 맞춤 질문 3개**는 **대면 면접 현장용 브리핑 웹 화면**과 **Notion 심사 카드**에 같은 순서로 제공됩니다. AI 평가가 끝나면 HR 검토 대기로 저장됩니다. HR이 원문·조건·질문을 확인하고 공개를 승인해야 면접관 화면과 Notion에 전달됩니다. 미승인·보류·평가 미완료·서류 탈락은 면접관에게 보이지 않고 HR 운영 화면에만 남습니다.

---

## 1. 4계층 클린 아키텍처

모든 의존성은 **반드시 바깥 계층에서 안쪽 계층으로만** 향합니다(`infrastructure → adapters → application → domain`). `domain/`과 `application/`은 외부 프레임워크·DB·SDK를 전혀 import하지 않으며, AST 기반 아키텍처 테스트로 매 변경마다 경계 위반 0건을 검증합니다.

```mermaid
flowchart TD
    Infra["4. infrastructure/<br/>LangGraph · AsyncPostgresSaver · MCP Client · Langfuse SDK · CLI Runner · pypdf · Entrypoints"]
    Adapters["3. adapters/<br/>FastAPI/Jinja2 · Presenters · Pydantic Schemas · MCP Server · CliAgentProvider · Memory Adapters"]
    App["2. application/<br/>Use Cases (screening · ingestion · publishing · workflow_nodes) · Ports (Protocol) · PromptSession"]
    Domain["1. domain/<br/>Entities & Pure Business Rules (state · salary · evidence · rubric · review · card · errors)"]

    Infra --> Adapters
    Infra --> App
    Infra --> Domain
    Adapters --> App
    Adapters --> Domain
    App --> Domain
```

| 계층 | 경로 | 책임 | 외부 패키지 의존 |
| --- | --- | --- | --- |
| **1. Domain** | `src/hr_screener/domain/` | 공통 상태(`CandidateScreeningState`), UUIDv4 검증, 처우 비교(`SalaryStatus`), 원문 근거 매칭, 부서 체크리스트/점수 척도 조회(`rubric.py`), 합의·조정·다수결 판정·질문 검증(`review.py`), 다수결·점수·특이사항·카드 조립(`card.py`) | **없음** (Python 표준 라이브러리만) |
| **2. Application** | `src/hr_screener/application/` | 외부 경계 포트(`ports.py`), Langfuse 중앙 프롬프트 세션·버전 고정·재귀 PII 마스킹(`prompts.py`), 문서 수집(`ingestion.py`), 멱등 Notion 발행(`publishing.py`), 동기/비동기 심사 실행(`screening.py`), 워크플로우 단계 조율(`workflow_nodes.py`) | **없음** (Python 표준 라이브러리만) |
| **3. Adapters** | `src/hr_screener/adapters/` | FastAPI 컨트롤러·DTO·Jinja2 Presenter(`http/`), Streamable HTTP 처우 MCP 서버(`mcp/salary_server.py`), CLI 응답 정규화·트레이싱 어댑터(`agents/cli_provider.py`), 테스트용 메모리 저장소·프롬프트·트레이서(`memory/`) | `fastapi`, `jinja2`, `pydantic`, `mcp` |
| **4. Infrastructure** | `src/hr_screener/infrastructure/` | LangGraph 메인·서브그래프 조립(`graph/`), PostgreSQL + `AsyncPostgresSaver` & FastAPI `lifespan`(`persistence/`), 로컬 문서/PDF 파서(`files/`), CLI·MCP·Langfuse SDK 클라이언트(`clients/`), 실행 진입점(`entrypoints/`) | `langgraph`, `psycopg`, `pypdf`, `mcp`, `langfuse`, `uvicorn` |

---

## 2. 복합 멀티 에이전트 워크플로우

```mermaid
flowchart TD
    Start["POST /v1/candidate/screen · thread_id(UUIDv4)"] --> Sup["main_supervisor · 서류 심사 위원장"]
    Sup --> FactsReady{"resume_facts 확정 여부"}
    FactsReady -->|"최초 실행"| DocSub["Hierarchical Sub-graph · document_screening"]
    FactsReady -->|"재심의 (팩트 재사용)"| PeerSub["Peer Collaboration · peer_review"]

    subgraph DocTeam["서류 검증 서브팀 (Hierarchical)"]
        DocSub --> DocLead["document_lead (Sub-Supervisor)"]
        DocLead --> Parse["parse_resume_facts<br/>Drive/PDF 추출 · 근거 대조"]
        Parse --> DocLead
        DocLead --> Salary["verify_salary_band<br/>Streamable HTTP MCP"]
        Salary --> DocLead
        DocLead --> Verify["verify_documents · 팩트 확정"]
    end

    Verify --> PeerSub

    subgraph PeerTeam["교차 평가 네트워크 (실무 3 · HR 2)"]
        PeerSub --> PeerRoute{"최초 vs 재심의"}
        PeerRoute -->|"최초"| RTech["review_tech (Codex·Claude·Gemini)"]
        PeerRoute -->|"최초"| RHR["review_hr (Codex·Gemini)"]
        RTech --> DTech["debate_tech (직전 조정안 반영)"]
        RHR --> DTech
        RTech --> DHR["debate_hr (직전 조정안 반영)"]
        RHR --> DHR
        PeerRoute -->|"재심의"| DTech
        PeerRoute -->|"재심의"| DHR
    end

    DTech --> Cons["check_consensus"]
    DHR --> Cons
    Cons --> Route{"합의 도달 또는 조정 2회"}
    Route -->|"미도달 (< 2회)"| Rec["reconcile · 조정안 생성 · 횟수+1"]
    Rec --> Sup
    Route -->|"도달 또는 2회 상한"| Decide["supervisor_decide · 서류 심사 의견 확정"]
    Decide --> QGen["generate_interview_questions · 질문 3개"]
    QGen --> Card["compose_card · 다수결·점수·특이사항 조립"]
    Card --> Wait["저장 · HR 검토 대기 (AI 실행 종료)"]
    Wait --> Human{"HR · 원문·조건·질문 검토"}
    Human -->|"사유와 함께 보류"| Hold["HR 내부 보관 · 검토 기록 저장"]
    Hold --> Human
    Human -->|"명시적 공개 승인"| Pub["멱등 Notion 발행"]
    Pub --> End["면접관 브리핑 공개"]
```

### 부서별 반복 채용 업무(SOP)와 다수결 판정 규칙 (`fixtures/role_rubrics.json`)
- **실무 평가단 (3명: Codex · Claude Code · Gemini)**: `T1` 핵심 기술 스택 원문 실증 · `T2` 본인 설계 기여도/문제 해결 깊이 · `T3` 연차 대비 역량 정합성 · `T4` 운영·협업·온보딩 리스크 + **실무 기술 점수(1~5)**
- **HR 평가단 (2명: Codex · Gemini)**: `H1` 처우·연봉 밴드 정합성 · `H2` 근속 안정성/잦은 이직 사유 · `H3` 조직 적합도/협업 태도/고용 조건 · `H4` 문서 신뢰성·보안 경계 + **HR 적합도 점수(1~5)**
- **서류 심사 의견 규칙 (코드로 확정, 위원장 역할의 AI는 조정안·질문 작성)** — 내부 저장값(`합격`·`조건부합격`·`불합격`)은 화면·Notion에서 각각 "면접 진행 권고"·"조건 확인 후 면접 진행"·"대면 면접 대상 아님"으로 표시되며 채용 결정이 아닙니다:
  1. 실무 `reject` ≥ 2명(실무 과반) 또는 전체 `reject` ≥ 3명(전체 과반) → **불합격** *(대면 면접 제외)*
  2. 실무 또는 HR 중 한쪽의 유효 의견이 전혀 없으면(전원 호출 실패) → **평가 미완료** *(면접관 화면·Notion 발행 제외, HR 운영 화면의 "평가 미완료"에서 확인)*
  3. 유효 의견 전원 조건 없는 `approve` → **합격**
  4. 그 외 → **조건부합격** *(정규화된 확인 조건 합집합 + 잔여 이견·특이사항 기록)*
- **면접 질문 3개**: Q1 첫 사실의 원문 검증, Q2 평가에서 나온 확인 조건(처우 조건 우선 최대 3개, 없으면 협업 경험), Q3 후보별 후속 질문입니다. Q3는 원문 확인이 안 된 사실(두 번째 사실부터) → 연봉 상한 격차(조건이 이미 다루지 않을 때) → 두 번째 사실의 기술적 판단 순으로 고르고, 근거가 없으면 기본 문구를 씁니다. 입사·채용 여부는 묻지 않습니다. 위 구성은 코드 규칙(`demo`)입니다. `cli` 모드에서 면접 대상(합격·조건부합격)이면 위원장 역할의 Claude가 질문을 씁니다. 코드가 서류 사실(출처 포함)·처우 격차·평가 조건을 근거 목록으로 만들고, Claude는 근거 3개를 골라 이어지는 질문만 씁니다. 첫 질문은 서류 사실이어야 하고, 원문 미확인 사실과 연봉 상한 초과는 빠질 수 없습니다. 조정안도 평가자가 낸 조건 중에서만 고릅니다. 호출 실패, 중복, 근거에 없는 영문 용어·숫자, 심사 결과·입사 의사 표현이 있으면 코드 규칙으로 대체합니다. 한글로만 된 지어낸 전제는 이 대조로 걸러지지 않으므로 면접 전에 사람이 확인합니다. 판정은 어느 모드에서나 위 코드 규칙입니다.
- **심사 요청 화면**: HR 운영 화면(`/ops`)에서 지원자 정보와 PDF를 직접 제출하거나 기존 지원서·이력서 파일 이름으로 시작합니다. 심사 ID는 서버가 만들고, 제출하면 상세 화면으로 이동해 3초마다 새로 고칩니다. 마지막 진행 갱신 후 실행 제한 시간과 여유 60초를 넘기면 새로 고침을 멈추고 운영자 확인을 안내합니다(심사 취소나 실패 확정은 아님). 로컬 문서 소스는 `fixtures/`의 파일 이름을 자동 완성합니다. 제출 중 버튼과 중복 제출 이벤트를 막고, 뒤로 돌아오면 버튼을 복구합니다. 서버의 중복 요청 방지는 심사 ID 기준이므로 새 ID로 다시 제출하면 별도 심사입니다.
- **라운드별 토론 기록**: 브리핑 화면에서 최초 독립 평가와 회차별 응답을 펼쳐 봅니다. 회차마다 검토한 조정안, 직전 의견에서 바뀐 항목, 응답 실패를 표시합니다.
- **감사 기록**: 카드의 `audit`에 평가 방식(대역·실제 AI), 실제로 사용한 프롬프트의 버전(중단 후 재개한 심사는 재개 표시), 질문 작성 주체(AI·코드 규칙), Langfuse 연결 시 추적 번호를 남깁니다. 브리핑 화면의 "감사 기록"과 Notion 내부 기록에 표시합니다.
- **모델 사용량**: 실제 실행 결과가 보고한 모델 ID·입력/출력/캐시/추론 토큰·USD 비용을 Langfuse 생성 관측에 기록합니다. 입력·출력에 포함된 세부 토큰은 중복 집계하지 않습니다. 제공자가 보고하지 않은 모델·사용량·비용은 미상으로 유지하며, CLI의 보고 비용은 실제 청구액을 뜻하지 않습니다. Codex JSON 이벤트가 모델 ID를 제공하지 않으면 별칭으로 추정하지 않습니다.


---

## 3. Langfuse 중앙 프롬프트 관리 & 트레이싱

### ① 의사결정 프롬프트 6종 중앙화 + 버전 고정(Pinning)
모든 의사결정 프롬프트는 `hr-screener/{role}/{prompt_key}` 규약으로 Langfuse Prompt Registry에서 중앙 관리합니다.

| 프롬프트 키 | Langfuse 이름 (`backend` 기준) | 사용 단계 |
| --- | --- | --- |
| `tech_opinion` | `hr-screener/backend/tech-opinion` | 실무 독립 평가 (`review_tech`) |
| `hr_opinion` | `hr-screener/backend/hr-opinion` | HR 독립 평가 (`review_hr`) |
| `peer_debate` | `hr-screener/backend/peer-debate` | 교차 찬반 토론 · 조정안 반영 (`debate_tech` / `debate_hr`) |
| `reconcile` | `hr-screener/backend/reconcile` | 조정안 생성 (`reconcile`, `cli` 모드) |
| `supervisor_decide` | `hr-screener/backend/supervisor-decide` | 등록만 하고 호출하지 않음 (판정은 코드 규칙) |
| `interview_questions` | `hr-screener/backend/interview-questions` | 맞춤형 대면 면접 질문 3개 생성 (`cli` 모드) |

`PromptSession`은 심사 시작 시 6종 프롬프트의 `production` 버전을 한 번 고정하여, 재심의(1~2회) 도중 새 버전이 배포되어도 같은 버전을 씁니다. 중단된 심사를 재개하면 재개 시점의 버전을 다시 고정하며, 감사 기록에 재개된 심사로 표시합니다.

### ② Langfuse Observability Best Practices 적용
- **루트 트레이스 & 속성 전파**: `propagate_attributes(session_id=thread_id, user_id=owner, tags=["feature:recruiting-screener", "role:<role>"])` 아래 `screen-candidate`(`AGENT`) 루트 관측을 열고, LangGraph `CallbackHandler`를 결합해 모든 노드·서브그래프를 계층적으로 중첩합니다.
- **관측 타입 · 저카디널리티 명명**: `generate-tech-opinion` / `generate-hr-opinion` / `generate-peer-debate` / `generate-reconciliation` / `generate-interview-questions`(`GENERATION`, `model` 속성 분리 + Langfuse `TextPromptClient` 네이티브 프롬프트 링크), `extract-resume-facts` / `check-salary-band` / `publish-notion-card`(`TOOL`).
- **트레이스 스코어 5종**: `final_decision`, `consensus_reached`, `reconciliation_attempts`, `tech_avg_score`, `hr_avg_score`.
- **재귀 PII 마스킹**: `Langfuse(..., mask=langfuse_mask)`로 이메일·휴대전화·주민등록번호를 전송 전 전 계층 payload에서 일괄 마스킹합니다.

---

## 4. 대면 면접관 브리핑 화면 & API

| 엔드포인트 | 역할 |
| --- | --- |
| `POST /v1/candidate/screen` | UUIDv4 `thread_id` 검증, 소유자·입력 해시 선점(`401`/`404`/`409`/`422`/`504`), 동기/비동기(`arun_screening`) 전체 파이프라인 실행 |
| `GET /v1/candidate/{thread_id}/dossier` | 진행 상태(`202`/`200`), 토론 이력, 서류 심사 의견, 특이사항, 질문 3개, Notion 링크 조회 (불합격·판정 누락도 저장·조회 유지) |
| `POST /v1/candidate/{thread_id}/review` | HR 소유 그룹의 공개 검토. `action=approve/hold`, `expected_version` 필수. 승인에는 `confirmed=true`, 보류에는 `note` 필수. 동시 변경·승인 후 재검토는 `409`. 공개 승인 저장 뒤 Notion 발행 시도 |
| `POST /v1/candidate/{thread_id}/publish` | 완료 심사의 멱등 Notion 카드 발행(`thread_id:card_version`, 응답 유실 시 기존 페이지 대조). **HR 공개 승인을 마친 대면 면접 후보만 발행**합니다. 후보가 아니면 `409`(`not_eligible`), 미승인·보류면 `409`(`not_approved`)입니다. 완료되지 않은 심사의 `409`와는 응답 본문의 `status`로 구분합니다 |
| `GET /` | **면접관 보드**: 대면 면접 후보만 표시 |
| `GET /ops?scope=all\|review\|finalists\|pending\|rejected` | **HR 운영 화면**: 전체·대면 면접 후보·평가 미완료·서류 탈락 분류 (면접관 보드에는 노출되지 않음) |
| `GET /view/{thread_id}` | **대면 면접 현장 브리핑 화면**(후보만, 그 외 `403`): 상단 배너 → ① 왜 만나는가·원문 인용과 쪽수 → ② 면접에서 확인할 조건(평가자 조건·필수 확인·주의) → ③ 맞춤 질문 3개 → 참고 특이사항 → 접이식 원문·5인 평가 상세 |
| `GET /ops/view/{thread_id}` | HR 운영용 심사 기록 상세 (후보 여부와 무관) |
| `POST /ops/screen` | **화면 심사 접수**: 인증 실패 `401`, 교차 출처 제출 `403`, 문서 없음 `404`, 입력·문서 오류 `422`, 실행 시작 실패 `500`, 접수 성공 `303`으로 `/ops/view/{thread_id}` 이동. 입력 오류는 운영 화면에 안내하며 필수 필드 누락·길이 제한 오류는 요청 검증 응답으로 반환 |

---

## 5. 빠른 시작 및 실행 방법

### 사전 준비
```bash
uv sync
cp .env.example .env
# 필요한 기능만 .env에 설정 (DB·외부 연결은 선택)
```

파일럿·개발 웹 앱은 프로젝트 폴더의 `.env`를 평가 실행기·API 키·DB 설정보다 먼저 읽습니다. 이미 설정된 환경변수는 덮어쓰지 않으며, 함수에 직접 전달한 API 키·DB 주소·Langfuse 사용 여부가 우선합니다. 명시적인 공개 데모 진입점은 `.env`를 읽지 않습니다.

### 배포 모드 경계

`HR_SCREENER_RUNTIME_MODE`의 기본값은 `pilot`입니다. 빈 값·알 수 없는 값으로는 시작하지 않습니다.

| 모드 | 저장·평가 | 허용 범위 |
| --- | --- | --- |
| `public_demo` | 내장 합성 자료 3건·메모리·시연 응답 | 조회와 시연 로그인만. 업로드·심사·승인·Notion 발행은 서버에서 `403` |
| `pilot` (기본) | PostgreSQL·실제 CLI/Gemini 평가 | HR·면접관 별도 비밀 키, HR 승인 후 공개. 필수 설정 누락 시 시작 거부 |
| `development` (명시) | 기존 합성 개발·대역 주입·선택적 외부 연결 | 로컬 개발 및 자동 검사 전용. 공개 배포 모드가 아님 |

파일럿은 유효한 PostgreSQL URL, 같은 소유 그룹의 HR·면접관 키(각각 서로 다른 32자 이상), `HR_SCREENER_EVALUATOR=cli`, Codex·Claude 실행 파일, Gemini 키가 필요합니다. 설정 실패를 시연 키·가짜 평가·메모리 저장으로 바꾸지 않습니다. 키의 길이 검사는 무작위성을 보증하지 않으므로 별도로 생성한 비밀값을 사용합니다. 그룹 키 인증은 개인별 로그인과는 구분하며 후속 개발 대상입니다.

공개 데모는 별도 앱·메모리 저장소로 실행합니다. 파일럿의 DB·HR/면접관 키·Drive·Notion·Langfuse·OCR·평가 실행기 환경을 사용하지 않으며, 외부 자원을 직접 주입해도 시작을 거부합니다. 번들 합성 자료만 읽고 면접 후보 2건의 승인 예시를 미리 구성합니다. 화면에 합성 자료·시연 응답·승인 예시를 표시합니다. 실제 파일럿과 데모 프로세스의 환경·자격 증명은 배포에서도 분리해야 합니다.

### 테스트 DB 분리

실제 PostgreSQL 검사는 별도의 `HR_SCREENER_TEST_DATABASE_URL`만 사용합니다. 일반 실행 DB 주소로 대체하지 않습니다. 테스트 DB 이름은 `_test`로 끝나야 하며 접속 계정에 스키마 생성 권한이 필요합니다. 각 검사는 임시 스키마에서 실행하고 종료 후 그 스키마를 정리합니다.

```bash
# 별도 테스트 DB를 준비하고 .env의 HR_SCREENER_TEST_DATABASE_URL 설정 후 실행
uv run --env-file .env pytest -q
```

테스트 주소가 없으면 DB 검사를 건너뜁니다. 주소가 명시됐는데 형식·DB 이름·접속이 잘못됐으면 실패로 처리합니다. 비동기 심사 작업이 체크포인트 조회나 실행 중 취소되면 `pending`·`running` 기록을 `failed`로 남겨 같은 ID로 재개할 수 있습니다. HTTP 응답 대기 시간 초과는 작업을 취소하지 않으며 기존처럼 백그라운드에서 계속 진행합니다.

### ① 공개 합성 데모와 비공개 파일럿 실행
```bash
PYTHONPATH=src uv run python -m hr_screener.infrastructure.entrypoints.web --demo
```
- 접속: `http://127.0.0.1:8090` (기본 시연 로그인 키: `demo-key`, 담당자: `kant-hr`)
- `--demo`는 읽기 전용 합성 데모입니다. 같은 앱을 Uvicorn factory로 띄울 때는 `hr_screener.infrastructure.entrypoints.web:build_public_demo_app`을 사용합니다.
- 파일럿은 `.env.example`의 필수 설정을 채운 뒤 실행합니다. 합성 지원자를 미리 만들지 않으며 DB 미설정 시 시작을 거부합니다.
```bash
PYTHONPATH=src uv run python -m hr_screener.infrastructure.entrypoints.web
```

두 명령은 기본적으로 `127.0.0.1:8090`에서 실행하며 `--host`·`--port`로 변경합니다. 업로드·심사 폼의 합성 로컬 개발은 `HR_SCREENER_RUNTIME_MODE=development HR_SCREENER_EVALUATOR=demo`를 명시해 실행합니다. 공개 데모의 시연 키는 파일럿 인증으로 사용할 수 없습니다.

### ② Streamable HTTP 처우 조회 MCP 서버 실행
별도 터미널에서 서버를 실행합니다. 기본 주소는 `http://127.0.0.1:8765/mcp`이며, 제공하는 밴드는 합성 시연용 `fixtures/salary_bands.json`입니다.

```bash
PYTHONPATH=src uv run python -m hr_screener.infrastructure.entrypoints.salary_mcp
```

파일럿 또는 명시적인 개발 앱의 `.env`에 아래 선택 설정을 추가하고 웹 서버를 다시 시작합니다. **새로 요청한 심사**에 적용되며 공개 데모는 외부 MCP를 사용하지 않습니다.

```dotenv
HR_SCREENER_SALARY_MCP_URL=http://127.0.0.1:8765/mcp
```

- 주소를 설정하지 않거나 빈 값으로 두면 기존 내장 밴드로 조회합니다. 시작 시 생성하는 합성 지원자 3건은 항상 내장 밴드를 사용합니다.
- MCP 연결 실패·시간 초과·도구 오류는 내장 밴드로 대체하지 않고 `처우 확인 필요 — 사내 연봉 범위 재조회`로 남깁니다. 시연 HR은 조건부 의견과 재조회 조건을 유지합니다.
- 희망 연봉이 없으면 `입력 부족`으로 기록하고 시연 HR은 `희망 연봉 확인 필요` 조건을 남깁니다. 조건은 최종 카드와 면접 질문에 반영됩니다.
- 개발 모드의 MCP 설정은 평가 실행기 설정과 별개입니다. `HR_SCREENER_RUNTIME_MODE=development HR_SCREENER_EVALUATOR=demo`에서는 실제 MCP를 조회해도 AI 평가는 정해진 시연 응답을 사용합니다.

검증 범위: 합성 지원서/PDF로 동기·비동기 웹 앱의 로그인·신규 폼 제출·완료 조회·HTML 응답을 검사했습니다. 실제 로컬 HTTP MCP 서버가 내장 밴드와 다른 상한·정책 버전을 반환하도록 하여 부합·초과·입력 부족과 연결 실패를 확인했습니다. 웹 요청은 `TestClient`를 사용하며 실제 브라우저 조작이나 실제 AI 호출 검증은 포함하지 않습니다.

### ③ Langfuse 6종 프롬프트 중앙 등록 및 실트레이스 자가 감사
기본값은 `HR_SCREENER_LANGFUSE=off`입니다. `on`과 접속 키를 설정하면 웹의 신규 심사가 중앙 프롬프트와 트레이서를 사용합니다. 키만 채워서는 활성화되지 않습니다. 켠 상태에서 접속 설정·프롬프트 조회에 실패하면 조용히 로컬 프롬프트로 바꾸지 않습니다. 아래 등록 명령은 원격 프롬프트 버전을 생성하므로 대상 프로젝트를 확인하고 실행합니다.

정상 서버 종료 시 전송 버퍼를 비운 뒤 DB 자원을 닫습니다. 프로세스 강제 종료나 전송 서버 장애에서는 관측 유실이 생길 수 있습니다.

```bash
# 6종 의사결정 프롬프트 등록 + 버전 고정 조회·컴파일 검증
PYTHONPATH=src uv run python -m hr_screener.infrastructure.entrypoints.seed_langfuse

# S1 기준 사례 실트레이스 전송 + observations/scores API 되읽기 감사
PYTHONPATH=src uv run python -m hr_screener.infrastructure.entrypoints.run_traced_demo
```

### ④ 실제 평가자 호출 스모크 검증
```bash
PYTHONPATH=src uv run python -m hr_screener.infrastructure.entrypoints.verify_cli
```

| 평가자 | 호출 방식 | 확인 상태 |
| --- | --- | --- |
| **Claude Code** | `claude -p`에 도구·MCP·사용자 설정 차단 옵션 (stdin) | 실제 호출과 JSON 형식 검증 통과, 파일 읽기 차단 확인 |
| **Codex** | `codex exec --json`에 도구 기능 `--disable` (stdin). 없는 기능 이름이면 실행이 거부됨 | 합성 데이터 실제 호출·JSON 이벤트·사용량 수신 확인 |
| **Gemini** | Gemini API `generateContent` (도구 선언 없음) | 합성 데이터 실제 호출 통과 |

### ⑤ (선택) Google Drive 폴더에서 지원자 서류 읽기
기본값은 `fixtures/`의 로컬 파일입니다. Drive를 쓰려면 아래 순서로 설정합니다. **시험에는 합성 PDF만 사용하고 실제 지원자 서류는 올리지 않습니다.**

1. Google Cloud에서 프로젝트를 만들고 **Google Drive API**를 켭니다.
2. **서비스 계정**을 만들고 JSON 키를 내려받습니다. 키 파일은 저장소 밖(예: `~/.config/…`)에 두며 커밋하지 않습니다.
3. Drive에 서류 폴더를 만들고 서비스 계정 이메일(`client_email`)에 **뷰어(보기)** 권한으로만 공유합니다. 그 폴더에 PDF를 올립니다.
4. 폴더 주소 `…/folders/<폴더 ID>`의 `<폴더 ID>`와 각 PDF의 파일 ID(`…/file/d/<파일 ID>/…`)를 확인합니다.
5. `.env`에 다음을 설정하고 서버를 다시 시작합니다.
   ```bash
   HR_SCREENER_DOCUMENT_SOURCE=drive
   HR_SCREENER_DRIVE_FOLDER_ID=<폴더 ID>
   HR_SCREENER_DRIVE_CREDENTIALS_FILE=<서비스 계정 JSON 키 경로>
   ```
6. 심사 요청의 `resume_file`에 **Drive 파일 ID**를 넣습니다(`application_file`은 기존처럼 `fixtures/` 파일명).

읽기 규칙: 지정 폴더 **바로 아래**의 PDF만 허용합니다(하위 폴더·다른 폴더·휴지통·비PDF·20MB 초과는 거부). 파일 ID가 아닌 URL·경로는 Drive로 보내지 않고 거부하며, 어떤 이유로 실패해도 응답은 `404 문서를 찾을 수 없음` 하나입니다. 내려받은 내용은 메모리에서만 쓰고 디스크에 저장하지 않습니다. 근거 인용문은 심사 카드와 Notion 카드에 복제되며, Notion으로 보내기 전에 이메일·휴대전화·주민등록번호 형태를 가립니다(내부 저장·화면은 원문 유지).

폴더 지정: PDF는 `HR_SCREENER_DRIVE_FOLDER_ID` 폴더에 직접 올립니다. 하위 폴더에 올렸다면 PDF가 들어 있는 그 하위 폴더의 ID를 지정합니다.

### PDF 팩트 자동 구성
지원서 JSON에 `resume_facts`가 없으면 추출한 텍스트에서 구현·운영·근무 등 경력 표현이 있는 문단을 최대 20개 선별합니다. 줄바꿈 전후의 부정·조건을 분리하지 않고 빈 줄 사이의 문맥을 보존하며, 지시문 형태로 판별된 블록은 제외합니다. 문장을 요약하거나 내용을 보충하지 않고 원문과 페이지를 그대로 저장합니다. 미리 지정한 팩트 목록(빈 목록 포함)은 유지합니다. 일반 텍스트의 인용은 기존 원문 대조를 거치고, OCR 문장은 확인 필요로 남깁니다. 이미지에 텍스트가 없으면 OCR 설정이 필요합니다. 문단 단위 선별이므로 모든 경력·기술을 포괄하는 의미 분석은 아니며, 누락·추출 결과는 HR이 원문과 함께 확인합니다. 문서의 지시문은 심사 명령으로 실행하지 않습니다.

### ⑥ (선택) 이미지로만 된 PDF 읽기 (OCR)
기본값은 꺼짐이며, 글자가 없는 PDF는 `needs_ocr`로 남습니다. 켜려면 이 컴퓨터에 **Tesseract**와 한국어·영어 데이터를 설치합니다.

```bash
# macOS (Homebrew): brew install tesseract tesseract-lang
# Ubuntu: sudo apt-get install tesseract-ocr tesseract-ocr-kor
uv sync --extra ocr
PYTHONPATH=src HR_SCREENER_OCR=tesseract uv run --extra ocr python -m hr_screener.infrastructure.entrypoints.web
```

- 글자가 없는 쪽만 최대 10쪽까지 OCR로 읽습니다. 이미지는 메모리에서만 다루고 외부로 보내지 않습니다.
- **OCR 결과는 원문 근거로 인정하지 않습니다.** 인용문이 OCR 결과에서만 발견되면 "원문 확인 필요"로 두고 확인할 쪽을 알려 줍니다.
- OCR 오타를 감안해 8글자 이상 인용문은 80% 이상 비슷한 구간이 있으면 확인할 쪽으로 안내합니다(근거 인정에는 쓰지 않음). 숫자나 부정 표현이 다르면 안내하지 않습니다.
- 글자 인식은 틀릴 수 있고, 한 쪽에 수 초가 걸립니다. 글자와 이미지가 섞인 쪽은 OCR 대상이 아닙니다.

### ⑦ (선택) 실제 AI 평가자로 심사
기본값(`demo`)은 정해진 답을 하는 대역입니다. `cli`로 바꾸면 **새로 요청한 심사**를 이 컴퓨터에 로그인된 Codex·Claude Code CLI와 Gemini API가 평가합니다. `.env`에 `GEMINI_API_KEY`가 필요합니다. 시작할 때 만드는 합성 지원자 3명은 항상 대역 결과입니다.

```bash
PYTHONPATH=src HR_SCREENER_EVALUATOR=cli uv run python -m hr_screener.infrastructure.entrypoints.web
```

- 이력서 내용이 각 AI 서비스로 전송됩니다. 실제 지원자 서류를 쓰기 전에 처리 동의와 서비스 약관을 확인합니다.
- 심사 한 건에 최대 23번 호출해 수 분이 걸리고 사용량이 듭니다. 같은 단계의 평가자는 동시에 호출합니다. 600초를 넘으면 504를 반환하며 결과는 조회 경로에서 확인합니다.
- 소요 시간은 모델 응답·조정 횟수·API 한도에 따라 달라집니다. 완료 여부와 개별 호출 오류는 심사 카드·Langfuse 관측으로 확인합니다.
- 호출 하나의 제한은 120초입니다(Gemini는 재시도 포함). Gemini는 한도 초과·서버 오류·연결 실패일 때 한 번 다시 시도합니다.
- CLI는 도구를 끈 채 빈 임시 폴더에서 실행하고, 앱의 비밀 환경 변수는 넘기지 않습니다. 합성 호출 성공이 모든 파일 접근 시도의 차단을 보증하지는 않습니다. 시연 응답이나 문자열만 반환하는 실행기는 실제 모델 ID·사용량을 보고하지 않습니다.
- Gemini는 CLI 대신 API를 호출합니다. 도구를 선언하지 않은 텍스트 요청이라 파일이나 명령에 접근할 수 없습니다.
- **Gemini API 무료 등급은 입력과 응답이 Google 제품 개선에 쓰이고 사람이 검토할 수 있습니다**([약관](https://ai.google.dev/gemini-api/terms)). 합성 데이터에만 쓰고, 실제 서류는 결제가 연결된 프로젝트와 처리 동의를 확인한 뒤 사용합니다.

---

### 직접 입력·PDF 업로드와 역할 권한
HR 운영 화면에서 지원자 이름·직무·경력·희망 연봉과 PDF를 입력하면 기존 파일명이나 사전 팩트 JSON 없이 심사를 시작합니다. 새 심사 ID가 생성되고 상세 화면으로 이동합니다. PDF 파일은 20MB, 전체 multipart 본문은 추가 필드와 경계를 포함해 20MB+16KB로 제한합니다. `Content-Length` 없는 요청에도 본문 제한을 적용합니다. PDF 형식·입력 범위·지원 직무를 서버에서 검사하며, 원문 경력 블록을 얻지 못하면 OCR/원문 확인 안내와 함께 `422`로 보류합니다. 업로드는 메모리로 파이프라인에 전달하고 별도 원본 파일로 보관하지 않습니다.

같은 소유 그룹에 서로 다른 키를 지정합니다. 예를 들어 `HR_SCREENER_API_KEYS=team:YOUR_HR_KEY`, `HR_SCREENER_INTERVIEWER_KEYS=team:YOUR_INTERVIEWER_KEY` 형식입니다. 키가 중복되면 앱 시작을 거부합니다. HR은 해당 그룹의 심사·발행·운영 기록을 다루고 면접관은 해당 그룹의 면접 후보만 조회합니다. 다른 그룹의 심사 ID는 계속 `404`입니다.

`POST /v1/candidate/upload`도 같은 multipart 필드를 받으며 접수 시 `202`와 조회 경로를 반환합니다. API 호출자는 선택적으로 UUIDv4 `thread_id`를 지정해 동일 입력의 재요청을 대조할 수 있습니다. 이미 완료된 같은 요청은 `200`, 다른 입력은 `409`입니다. 기존 파일명 기반 API는 HR 권한으로 계속 사용할 수 있습니다.

### ⑧ 공식 원격 Notion MCP 발행
Notion Developer portal에서 **MCP 전용 토큰**을 발급하고 대상 데이터베이스에 이 연결의 읽기·생성 권한을 부여합니다. 내부 연결의 Notion REST API 토큰과는 다릅니다. MCP 토큰은 Business·Enterprise 워크스페이스 소유자가 발급할 수 있습니다([공식 연결 안내](https://developers.notion.com/guides/mcp/get-started-with-mcp)).

`.env`에 `HR_SCREENER_NOTION_TOKEN`과 `HR_SCREENER_NOTION_DATABASE_ID`를 설정합니다. 데이터소스가 여러 개면 데이터베이스 ID 대신 `HR_SCREENER_NOTION_DATA_SOURCE_ID` 하나를 지정합니다. 앱은 기존 데이터베이스의 속성이나 선택 옵션을 수정하지 않습니다.

앱의 `McpNotionClient`는 설치된 공식 Python MCP SDK로 `https://mcp.notion.com/mcp`에 Streamable HTTP 연결합니다. MCP `fetch`로 대상 스키마·본문 형식을 확인하고 `query-data-sources`로 기존 심사를 조회한 뒤 `create-pages`로 속성과 본문을 함께 전달합니다. 앱에서 Notion REST API를 직접 호출하거나 로컬 Node 서버를 설치하지 않습니다. 심사·발행 사용 사례는 기존 코드를 재사용합니다.

대상 데이터소스의 필수 속성은 다음과 같습니다. 제목 속성 이름은 자동으로 찾습니다.

| 속성 | Notion 종류 |
| --- | --- |
| 제목 속성 하나 | 제목 |
| 심사 ID, 직무 | 텍스트 |
| 카드 버전, 조정 횟수 | 숫자 |
| 서류 심사 의견 | 선택: `면접 진행 권고`, `조건 확인 후 면접 진행` |
| 면접 대상, 합의 여부 | 체크박스 |

연결된 동기·비동기 웹 앱은 AI 평가 결과를 HR 검토 대기로 저장합니다. HR 운영 상세에서 원문 근거·확인 조건·질문을 확인하고 공개를 승인하면 면접관 보드에 노출하고 Notion 발행을 시도합니다. 보류에는 사유가 필요하며 검토 이력이 보존됩니다. 발행 실패 시 공개 승인은 유지되고 상세의 재시도 버튼으로 다시 발행합니다. 시작할 때 만드는 시연 카드도 승인 전에는 공개하지 않습니다. 생성 전에 심사 ID·카드 버전으로 기존 페이지를 조회하고 응답이 유실되면 다시 대조합니다. 조회 실패·중복 페이지·속성 불일치는 새 페이지 생성 대신 확인 필요로 처리합니다. 토큰과 외부 오류 본문은 사용자 응답에 넣지 않습니다. 본문은 원문 태그와 Markdown 문법을 이스케이프해 저장하며, 블록 100개·단일 텍스트 10만 자·요청 500KB를 넘으면 생략 없이 발행을 보류합니다. 같은 앱의 동시 생성은 직렬화하며, 여러 프로세스 운용 시에는 공유 PostgreSQL 저장소가 필요합니다.

검증은 합성 MCP 서버의 실제 도구 호출과 동기·비동기 웹의 HR 승인 후 발행을 포함합니다. 외부 연결은 해당 MCP 토큰과 데이터베이스 권한을 설정한 뒤 합성 자료로 실발행·재요청·내용 일치를 확인합니다.

---

## 6. 보안 · 운영 가드레일
- **사람의 공개 승인**: AI 그래프는 카드 작성에서 끝납니다. HR 검토는 별도의 유스케이스이며 AI를 다시 호출하지 않습니다. 승인·보류 기록과 인증된 소유 그룹·시각·사유·버전을 저장하고, 원자적 버전 비교로 낡은 화면의 덮어쓰기를 거부합니다. 현재 키는 그룹 단위 인증이므로 실제 개인 검토자의 신원 인증을 제공하지는 않습니다. 공개 승인은 채용 결정이나 AI 원문의 수정이 아닙니다.
- **이전 기록**: HR 검토 기록이 없는 카드는 검토 대기로 취급합니다. 이미 만들어진 외부 Notion 페이지를 자동 삭제하거나 비공개로 바꾸지는 않습니다. 기존에 공유된 HTML 파일도 자동 회수되지 않습니다.

- **프롬프트 인젝션 경계**: 이력서 본문의 지시문은 명령이 아닌 데이터로만 취급하며, 검증된 `fact_id`만 근거 인용을 허용합니다.
- **판독 불가 문서 / 외부 도구 장애**: 이미지형 PDF는 `needs_ocr`, 처우 MCP 실패는 `처우 확인 필요 — 사내 연봉 범위 재조회`로 보존해 임의 추정을 차단합니다.
- **권한 분리 & 멱등성**: 타 소유자 `thread_id`는 존재 여부를 노출하지 않고 `404`, 동일 `thread_id`에 다른 입력 제출은 `409`, Notion 발행은 `thread_id:card_version` 키로 중복 생성을 방지합니다.
- **Drive 읽기 범위**: 서비스 계정은 공유받은 폴더만 볼 수 있고 읽기 전용입니다. 요청의 `resume_file`로 지정 폴더 밖 파일을 읽을 수 없으며, 키 파일과 폴더 ID는 환경 변수로만 받고 저장소에 두지 않습니다.
- **면접관 노출 경계**: 면접관 화면(`/`, `/view`)과 Notion 카드는 대면 면접 후보만 다룹니다. HR 키와 면접관 키는 서버에서 구분합니다. 면접관은 HR 승인된 후보만 조회하며 `/ops`·생성·발행 요청은 `403`, 미승인·보류·탈락·미완료 후보의 API/브리핑은 `404`로 차단합니다.
- **Notion 마스킹**: 발행 직전에 이메일·휴대전화(`+82` 포함)·주민등록번호 형태를 `[이메일]`·`[전화번호]`·`[주민번호]`로 바꿉니다. 지원자 이름과 직무는 면접관이 필요해 남기며, 집 주소·유선전화·계좌번호·사진 등은 가리지 못하는 패턴 기반 처리입니다.
- **Notion 속성**: 본문 상단은 서류 심사 결과 → 만나는 이유·원문 근거 → 사람이 확인할 조건 → 면접 질문 3개 순이며, 속성은 `서류 심사 의견`(표시 문구)·`면접 대상`을 씁니다. 실제 Notion 데이터베이스의 열 이름과 값 옵션을 같은 이름으로 맞춰야 합니다.

---

## 7. Credits
면접관 화면(`/`, `/view`)과 HR 운영 화면(`/ops`)의 디자인에 쓴 외부 자원입니다.

- **글꼴**: [Pretendard](https://github.com/orioncactus/pretendard) — SIL Open Font License 1.1. jsDelivr CDN의 가변 서브셋 CSS로 불러옵니다.
- **아이콘**: [Lucide](https://github.com/lucide-icons/lucide) — ISC License. 필요한 아이콘만 `templates/_icons.html`에 인라인 SVG로 넣었습니다(npm 빌드 없음).
- **디자인 참고**: Framer 컴포넌트(Switching Tabs Card, Floating Pill Nav)와 AI 디자인 레퍼런스(Cat care 대시보드)는 레이아웃·인터랙션 영감으로만 참고했으며, 코드나 에셋을 가져오지 않았습니다.
