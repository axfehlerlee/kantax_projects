# 엔터프라이즈 RAG 실습

공통 모듈, 사내 규정 챗봇, 하이브리드 상품 추천, RAGAS 평가 API.

## 실행

프로젝트 루트에서 실행:

```sh
cp .env.example .env
# .env의 키·모델·DB 설정 후 의존성 설치
uv sync
uv run uvicorn src.main:app --reload
```

Swagger: http://127.0.0.1:8000/docs

OpenAI 텍스트 모델 기본값: `gpt-6-luna`. 챗봇 답변, 추천 검색어 재작성·재정렬, 평가셋 생성·RAGAS 채점에 동일한 모델 설정 사용. 임베딩 기본값은 `text-embedding-3-small` 유지.

기존 `.env`에 `LLM_MODEL`이 지정돼 있으면 기본값보다 우선하므로, Luna를 사용하려면 `LLM_MODEL=gpt-6-luna`로 변경. API 프로젝트의 모델 사용 권한 확인 필요.

## 실습 2

1. `POST /v1/recommend/catalog/sync`: `{"file_path":"data/korean_products.json","batch_size":100}`
2. `POST /v1/recommend/search/hybrid`: `{}`로 기본 검색 또는 가중치·검색어 변경
3. `POST /v1/recommend/personalized`: `{}`로 기본 활동 로그 기반 추천

개인화 요청의 `activity_log.preferred_category`와 `max_budget`을 통한 후보 제한.
상품 ID 기준 재적재 제외. 동일 ID의 가격·설명 갱신 및 삭제 동기화 미구현.
BM25의 정규식 토큰화 및 조회 후 Python 필터링, 벡터 검색의 JSONB 조건 필터링.
RRF의 원점수 평균 대신 검색 순위 결합. LLM 후보 번호 범위 확인·중복 제거.

## 실습 3

- `GET /v1/evaluations/dataset`: 최초 호출 시 기본 평가셋 JSON 생성
- `POST /v1/evaluations/run`: `{"pipeline_mode":"hybrid_rerank","score_threshold_for_failure":0.7}`
- `POST /v1/evaluations/regression`: `{"top_k":3}`

기본 평가셋은 제공된 상품 데이터의 모델별 스펙·가격에서 구성한 3문항.
이 초기 평가셋은 주로 모델 식별·사실 조회용이며, 복합 추론·문서 외 질문의 폭넓은 품질 검증은 별도 문항 추가 필요.
기존 `data/eval_golden_dataset.json`이 있으면 보존·재사용.

RAGAS `EvaluationDataset`에 실제 검색 문맥·생성 답변·기준 답변 전달.
설치 버전의 `evaluate`와 호환되는 지표 클래스 사용. collections 기반 새 지표는 별도 API이므로 혼용 제외.
평가 실패·비정상 점수는 오류 처리. 낮은 점수의 진단은 원인 후보이며 확정 판정 아님.
회귀 결과의 `regression_passed`는 네 지표의 하락 폭 0.02 이하 여부이며 모든 지표 향상 보장 아님.
기본·개선 파이프라인 모두 동일 카테고리·예산 조건 적용.

## 확인

```sh
LOGGING_MODE=info uv run python -m unittest discover -s tests -v
```

- 실제 상품 1,000건 적재 및 재요청 시 1,000건 건너뛰기 확인
- 실제 OpenAI 호출을 통한 하이브리드 검색·개인화 추천 HTTP 200 확인
- 추천 결과의 예산·카테고리 조건 및 중복 제거 확인
- 외부 호출 없는 회귀 검사: RRF 합산·필터·배치·실패 분류와 모델 설정·요청 본문 검증
- 추천 실행 결과: `data/recommend_verification.json`
- 평가 실행 결과: `data/regression_verification.json` (실행 완료 시 생성)

기준 소스: https://github.com/yonggyo1125/rag_practice (f050442).
Claude Code 교차검증은 로그인 만료로 미완료.

## 제출용 실행 화면 (2026-12-01)

[실행 코드 `d656d4a`](https://github.com/axfehlerlee/kantax_projects/commit/d656d4a8b91b3e5ce91158d79c6b076715d61950). 별도 로컬 테스트 DB에서 서버를 기동하고 cURL로 호출. 아래 이미지는 실제 실행 로그와 응답을 터미널에 표시한 화면 캡처.

### 공통 설정·사내 규정 챗봇

FastAPI 초기화 및 표준 HTTP 422, 100/500자 청킹 비교, 1차 적재 1건·동일 요청 스킵 1건, 재택근무 코어타임 10:00~16:00과 인용 [1] 확인.

![FastAPI 초기화·422·청킹·증분 인덱싱·출처 포함 답변 실제 캡처](docs/images/ch4-chatbot-2026-12-01.png)

### 하이브리드 상품 추천

100건 단위로 상품 1,000건 적재, 동일 요청 1,000건 스킵. 지정 코드 `16ZD90SP-KR0193` 검색 1위와 개인화 추천 응답 확인.

![1,000건 배치 적재·정확 모델코드 1위·개인화 추천 실제 캡처](docs/images/ch4-recommend-2026-12-01.png)

### RAGAS 정량 평가·회귀 통과

Golden QA 3문항 조회, `vector_only`에서 QA-002의 `RETRIEVAL_FAILURE` 확인. 같은 질문·조건(`top_k=3`, 카테고리·예산)에서 비교. 두 경로의 가격·사양 답변은 검색된 정확 모델의 원문 필드로만 구성하고, RAGAS 채점은 `gpt-6-luna`, 임베딩은 `text-embedding-3-small` 사용. 기존 회귀 허용 하락 폭 0.02 유지.

![Golden QA 3문항·RETRIEVAL_FAILURE·regression_passed true 실제 캡처](docs/images/ch4-evaluation-2026-12-01.png)

| 지표 | Vector 기본 | Hybrid + 리랭킹 | 변화 |
|---|---:|---:|---:|
| Context Precision | 0.7778 | 1.0000 | +0.2222 |
| Context Recall | 1.0000 | 1.0000 | +0.0000 |
| Faithfulness | 1.0000 | 1.0000 | +0.0000 |
| Answer Relevancy | 0.9282 | 0.9245 | -0.0037 |

**HTTP 200 · `regression_passed: true`.** 검색 정밀도 개선, 충실도·재현율 유지, 관련성은 0.0037 하락해 허용 범위 안. 이 결과는 3문항과 이번 실행 설정에 한정.

## 실제 RAGAS 실행 결과 · Luna 재실행 (2026-12-01) · 개선 전

- 실행 코드: [`7350dec`](https://github.com/axfehlerlee/kantax_projects/commit/7350dec8e866c7f9eb5dc6beead3ed07e3d2c982)
- 기준 질문 3개, `top_k=3`, 같은 카테고리·예산 조건에서 비교. 기존 상품 인덱스 1,000건은 읽기 전용으로 사용.
- 답변 생성·채점: `gpt-6-luna`. 임베딩: `text-embedding-3-small`.

실제 재실행 로그와 API 응답을 터미널에 표시한 화면 캡처.

![RAGAS 터미널 캡처: 기준 질문 3개, 회귀 API HTTP 200, 평균 점수와 회귀 판정](docs/images/ragas-luna-terminal-2026-12-01.png)

| 지표 | Vector 기본 | Hybrid + 리랭킹 | 변화 |
|---|---:|---:|---:|
| Context Precision | 0.7778 | 1.0000 | +0.2222 |
| Context Recall | 1.0000 | 1.0000 | +0.0000 |
| Faithfulness | 1.0000 | 0.7989 | -0.2011 |
| Answer Relevancy | 0.8605 | 0.7360 | -0.1245 |

**API 실행 성공(HTTP 200), 회귀 품질 기준 미통과(`regression_passed=false`).** 하이브리드에서 검색 정밀도는 올랐지만, 답변 충실도와 관련성은 허용 하락 폭(0.02)을 넘음. 문항별 자동 진단에서 QA-002의 검색 실패는 하이브리드에서 해소됐지만 QA-003은 답변 관련성 기준에 미달. 자동 진단은 원인 후보이며, 3문항으로 전반적인 성능 우위를 판단하지 않음.

## 이전 RAGAS 결과 · 모델 기본값 변경 전

아래 수치는 모델 기본값 변경 전 저장한 실행 결과이며, Luna로 재측정한 값은 아님. 3문항, top_k=3, 동일 카테고리·예산 조건:

| 지표 | Vector 기본 | Hybrid + 리랭킹 |
|---|---:|---:|
| Context Precision | 0.7778 | 1.0000 |
| Context Recall | 1.0000 | 1.0000 |
| Faithfulness | 1.0000 | 0.7616 |
| Answer Relevancy | 0.8738 | 0.7346 |

회귀 판정은 `false`. 검색 정밀도 상승에도 생성 지표 하락 발생.
이는 평가 시스템의 실행 실패가 아니라 비교 결과이며, 개선 방식의 품질 우위를 입증한 결과가 아님.
LLM 채점의 변동성과 작은 초기 평가셋의 범위 한계 존재.
