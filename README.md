# KANT AX Projects

Python, 프론트엔드, 백엔드, 데이터 분석 및 AI 애플리케이션을 모은 저장소입니다.

각 프로젝트 폴더에서 기능과 실행 방법을 확인할 수 있습니다.

## KANT CH5 제출 증빙

각 GIF는 1분 미만입니다. 과제 이름을 누르면 해당 시연으로 이동합니다.

| 과제 | 실행 흐름 | 확인한 결과 |
| --- | --- | --- |
| [공통 · FastMCP](enterprise-mcp-server/README.md#mcp) | [연결 → 예산 초과 → 강릉 날씨 → Slack 승인 카드 발송 · 23.08초](enterprise-mcp-server/docs/demos/common-mcp.gif) | [Postman 데스크톱 4단계](enterprise-mcp-server/README.md#postman-desktop) · [Slack 카드 한 건 발송](enterprise-mcp-server/README.md#postman-slack) |
| [1 · 사내 규정 챗봇](enterprise-mcp-server/README.md#policy) | [문서 분할 → 중복 건너뛰기 → 재택근무 코어타임과 인용 · 19.10초](enterprise-mcp-server/docs/demos/policy-chatbot.gif) | 최초 적재 1건, 재요청 생략 1건. 인사팀 규정 1쪽에서 근거 확인 |
| [2 · 스마트 여행 플래너](enterprise-mcp-server/README.md#planner) | [강릉 당일치기 생성 → 승인 대기 → 화면 승인 → 일정 확정 · 23.90초](enterprise-mcp-server/docs/demos/travel-planner.gif) | [여행 계획·승인·롤백](enterprise-mcp-server/README.md#planner-live) · [이전 Slack 버튼 실측](enterprise-mcp-server/README.md#slack-live) |
| [3 · 팝업 마케팅팀](enterprise-mcp-server/README.md#marketing) | [팀장의 판단 근거 → 트렌드 분석 → 바이럴 카피 완성 · 21.65초](enterprise-mcp-server/docs/demos/marketing.gif) | HTTP 201 · `COMPLETED` · [팀장이 조기 종료를 보정한 이유](enterprise-mcp-server/README.md#marketing-live) |
| [4 · 팝업 신사업 추진본부](enterprise-mcp-server/README.md#business) | [본부 위임 → 디저트 기획과 원가 산정 → 본부 최종 검토 · 21.60초](enterprise-mcp-server/docs/demos/business.gif) | HTTP 201 · `LAUNCH_READY` · [실제 모델 실행 원가율 24.5%](enterprise-mcp-server/README.md#business-live) |

**GIF 실행 범위** · 2026-12-30에 로컬에서 실행했습니다. 여행 플래너는 브라우저 화면을 캡처했고, 나머지 네 편은 실제 요청·응답과 로그를 애니메이션으로 편집했습니다. 여행·마케팅·신사업은 로컬 구현본으로 실행했습니다. 마케팅·신사업 API 구현은 이후 통합했고 합성 모델과 격리 PostgreSQL로 재검증했습니다.

**실제 모델과 도구 실행 · GIF와 별도 시연** · [Postman 데스크톱](enterprise-mcp-server/README.md#postman-desktop) · [실제 Slack 발송](enterprise-mcp-server/README.md#postman-slack) · [Langfuse 실행 목록](enterprise-mcp-server/README.md#langfuse-live) · [여행](enterprise-mcp-server/README.md#planner-live) · [마케팅](enterprise-mcp-server/README.md#marketing-live) · [신사업](enterprise-mcp-server/README.md#business-live)

[![Langfuse에서 확인한 여행 일정 생성과 승인·롤백, 마케팅팀과 신사업 본부의 실행 5건](enterprise-mcp-server/docs/evidence/live/langfuse-traces.png)](enterprise-mcp-server/README.md#langfuse-live)

Postman에서 예산·날씨·Slack 도구를 호출했습니다. 예산 초과 실습 카드 **한 건**을 Slack으로 전송했고, Slack이 HTTP 200으로 수락했습니다. 여행·마케팅·신사업은 기존 모델 설정을 사용했고, Langfuse에서 실행 5건과 모델 호출 11건을 확인했습니다.

[여행 플래너 Slack 승인·반려 기록](enterprise-mcp-server/README.md#slack-live)은 다른 두 일정으로 진행한 버튼 실습입니다. 챗봇은 별도 RAG 과제입니다.

**CH5 과제 1 제출 증빙**에는 [12월 1일 챗봇 실행 캡처](rag-enterprise-api/docs/images/ch4-chatbot-2026-12-01.png)도 포함합니다. 기존 파일명은 `ch4-`로 시작하며, 12월 30일에 같은 예시 규정으로 다시 실행한 결과는 위 GIF에서 확인할 수 있습니다.

[워크플로우 실행 방법과 과제별 검증 기준](enterprise-mcp-server/README.md) · [제출 전 점검](enterprise-mcp-server/README.md#submission)

## Tech Stack

### Languages
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
![HTML5](https://img.shields.io/badge/HTML5-E34F26?style=for-the-badge&logo=html5&logoColor=white)
![CSS3](https://img.shields.io/badge/CSS3-1572B6?style=for-the-badge&logo=css&logoColor=white)
![SQL](https://img.shields.io/badge/SQL-336791?style=for-the-badge)

### Frontend
![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![Next.js](https://img.shields.io/badge/Next.js-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)
![Jinja2](https://img.shields.io/badge/Jinja2-B41717?style=for-the-badge&logo=jinja&logoColor=white)

### Backend & Database
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-D71F00?style=for-the-badge&logo=sqlalchemy&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3FCF8E?style=for-the-badge&logo=supabase&logoColor=white)
![JWT](https://img.shields.io/badge/JWT-000000?style=for-the-badge&logo=jsonwebtokens&logoColor=white)

### Data & AI
![Pandas](https://img.shields.io/badge/Pandas-150458?style=for-the-badge&logo=pandas&logoColor=white)
![NumPy](https://img.shields.io/badge/NumPy-013243?style=for-the-badge&logo=numpy&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?style=for-the-badge&logo=scikitlearn&logoColor=white)
![Jupyter](https://img.shields.io/badge/Jupyter-F37626?style=for-the-badge&logo=jupyter&logoColor=white)

### Tools & Infrastructure
![Git](https://img.shields.io/badge/Git-F05032?style=for-the-badge&logo=git&logoColor=white)
![GitHub](https://img.shields.io/badge/GitHub-181717?style=for-the-badge&logo=github&logoColor=white)
![VS Code](https://img.shields.io/badge/VS_Code-007ACC?style=for-the-badge&logo=visualstudiocode&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-232F3E?style=for-the-badge&logo=amazonwebservices&logoColor=white)
![uv](https://img.shields.io/badge/uv-DE5FE9?style=for-the-badge&logo=uv&logoColor=white)

## 프로젝트 목록

| 프로젝트 | 기술 스택 | 주요 구현 |
|---|---|---|
| [Polyglot Voice Mail Agent](./polyglot-voice-mail-agent/README.md) | Python, Gemini, LangGraph, FastAPI, PostgreSQL | 음성 메모로 영문 메일 작성, 수신자 확인, 초안 보완 및 승인 후 모의 발송 |
| [Polyglot Voice Mail Agent · Google 버전](./polyglot-voice-mail-agent-goolgever/README.md) · [클라우드 대시보드](https://polyglot-voice-mail.fastapicloud.dev/) · [시연 영상](./polyglot-voice-mail-agent-goolgever/media/dashboard-voice-demo.mp4) | Python 3.14, OpenAI 음성 인식, Google OAuth, Gmail·Calendar API, PostgreSQL | 외부 브라우저 음성 명령, 6개 언어 메일 양식·Gmail 발송, 중복 확인, 계정별 이력·초안 체크포인트 음성 복원·음성 일정 전용 캘린더 |
| [Enterprise RAG API](./rag-enterprise-api/) | FastAPI, LangChain, PGVector, BM25, RAGAS | 규정 챗봇·상품 추천·정량 평가 및 회귀 비교 |
| [Board API Assignment](./board_api_assignment/) | FastAPI, Python, PostgreSQL, SQLAlchemy, JWT, Jinja2 | DDD 기반 게시판 API 및 웹 UI |
| [Next.js Todo](./react_next_application/chapter07-2/) | Next.js, TypeScript, Supabase | 할 일 CRUD, 이메일 인증, 사용자별 RLS |
| [React / Next Application](./react_next_application/) | React, Next.js, TypeScript | 프론트엔드 응용 과제 |
| [TypeScript Advanced](./typescript_advanced/) | TypeScript | 타입스크립트 심화 학습 |
| [Shopping Mall Backend](./shopingmall_backend/) | Python, Supabase, SQL | 회원·상품·주문 CRUD 및 RLS |
| [Todo List](./todolist/) | HTML, CSS, JavaScript | 할 일 관리 및 localStorage |
| [Sparta Community Mockup](./sparta_mockup/) | HTML, CSS | 커뮤니티 정적 웹페이지 |
| [Python Final Project](./python_final_project/) | Python | 객체지향 도서 관리 시스템 |
| [Machine Learning Assignment](./final_assignment/) | Python, Jupyter | 당뇨병 데이터 분석 및 머신러닝 |

---

## 주요 프로젝트 — Polyglot Voice Mail Agent

음성 메모에서 수신자와 영문 초안을 추출합니다. 동명이인이면 소속과 이메일을 보고 수신자를 선택합니다. 초안 평가와 보완이 끝나면 CLI에서 직접 승인하거나 API가 보낸 Slack 링크에서 승인·거절할 수 있습니다.

API는 작업 단계를 PostgreSQL에 저장합니다. 서버 재시작 후 승인 대기 중인 작업을 이어갈 수 있고, 과거 초안을 수정해 새로 승인받아도 원래 이력은 보존됩니다. 최종 발송은 모의 처리합니다. [실행 방법과 검증 범위](./polyglot-voice-mail-agent/README.md)

---

## 주요 프로젝트 — Enterprise RAG API

**FastAPI 한 앱에 사내 규정 챗봇, 상품 추천, RAGAS 평가를 연결한 실습**

### 기술 구성

- **Backend** · Python, FastAPI, LangChain
- **Database & Search** · PostgreSQL, PGVector, BM25, RRF
- **Evaluation** · RAGAS

### 주요 기능

- **사내 규정 챗봇** · 청킹 결과 비교, 문서 해시로 중복 적재 방지, 답변에 규정 출처 표시
- **상품 추천** · 상품 카탈로그 배치 적재, BM25와 벡터 검색의 순위 결합, 활동 로그·예산·카테고리 기반 추천
- **RAGAS 평가** · 같은 평가셋에서 벡터 검색과 하이브리드 검색·리랭킹을 비교하고, 지표별 점수와 회귀 판정 확인

### 구현 및 검증

상품 1,000건을 적재하고, 같은 데이터를 다시 요청했을 때 1,000건 모두 건너뛰는 걸 확인했습니다.

초기 평가셋 3문항에서 검색 정밀도(Context Precision)는 0.7778에서 1.0000으로 올랐지만, 답변 충실도와 관련성이 내려가 회귀 판정은 `false`였습니다. PR 리뷰를 반영해 기존 규정 파일 보존, 청크 겹침 검증, 빈 평가셋·채점 결과 오류 처리도 추가했습니다.

[실행 방법과 평가 결과 보기](./rag-enterprise-api/README.md)

---

## 주요 프로젝트 — FastAPI Board API

**DDD 4계층 아키텍처를 적용한 게시판 백엔드와 Jinja2 웹 UI**

### 기술 구성

- **Backend:** FastAPI, Python
- **Database:** PostgreSQL, SQLAlchemy
- **Authentication:** JWT
- **Frontend:** Jinja2, HTML, CSS, JavaScript
- **Design:** AsyncTicket 프로젝트의 CSS 디자인 재사용
- **Architecture:** Domain / Application / Infrastructure / Presentation

### 주요 기능

- 회원가입 및 로그인·로그아웃
- JWT 기반 인증과 역할별 접근 제어
- 게시판 생성 및 조회
- 회원·비회원 게시글 CRUD
- 게시글 댓글 CRUD
- 관리자·회원·비회원 권한 분리
- 예외 처리 및 입력값 검증

### Jinja2 웹 UI

AsyncTicket 프로젝트의 디자인 요소를 재사용하여 게시판을 브라우저에서 확인할 수 있도록 구성했습니다.

- 게시판 목록
- 게시글 목록
- 게시글 상세 및 댓글 조회
- 게시글 검색 및 빈 결과 화면
- 모바일 반응형 레이아웃

**구현 상태:** 로컬 환경에서 조회 UI와 실제 PostgreSQL 데이터 연결을 검증했습니다. 로그인·글쓰기·수정·삭제 웹 UI는 후속 구현 범위입니다.

**배포** · [게시판 열기](https://43.202.122.94/boards)

---

## 개발 과정에서 중요하게 다룬 내용

### 1. 아키텍처 설계

DDD 계층별 책임을 분리하고, 의존성 주입을 통해 API 요청과 비즈니스 로직을 연결했습니다.

### 2. 데이터베이스 무결성

ORM 모델과 실제 PostgreSQL 스키마를 비교하고, 기존 데이터를 보존하면서 오류를 점검했습니다.

### 3. 인증과 보안

JWT 비밀키를 환경변수로 관리하고, 회원·비회원의 권한과 비밀번호 검증을 분리했습니다.

### 4. 테스트와 검증

Swagger 기반 API 테스트, 오류·권한 검증, 회귀 테스트 및 Jinja2 화면 확인을 진행했습니다. 로컬에서 확인한 결과와 새 환경에서 아직 검증하지 않은 항목은 구분합니다.

---

## 개발 및 제출 원칙

- API 키, JWT 비밀키, 비밀번호 및 `.env` 파일을 공개하지 않습니다.
- 기존 프로젝트와 데이터베이스를 임의로 변경하지 않습니다.
- 구현 완료와 테스트 완료를 구분하여 기록합니다.
- 팀·튜터 저장소는 허가된 범위에서만 사용합니다.
- GitHub에는 실행에 필요한 소스와 문서를 중심으로 정리합니다.

---

**KANT AX Track | Learning by Building**

기술을 학습하고 실제 프로젝트에 적용하면서, 설계와 검증 과정을 함께 기록합니다.
