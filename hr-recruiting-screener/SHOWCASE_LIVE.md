# 칸트물류 면접 체험

[체험 사이트](https://kant-logistics-careers.vercel.app/)에서 백엔드 엔지니어, 데이터 분석가, AI 엔지니어 중 한 직무를 선택합니다. 실제 채용 접수와 판정에는 사용하지 않습니다.

| 방식 | 처리 내용 |
| --- | --- |
| 기본 연습 | 직무와 직무 항목, 경력 연수, 희망 연봉을 LangGraph 규칙으로 검토합니다. 외부 AI에 전송하지 않습니다. |
| 가상 사례 7건 | 합성 자료로 미리 작성한 Gemini 메모와 질문을 표시합니다. |
| 실시간 AI | 연결된 시간에만 이용할 수 있습니다. Claude Code와 Codex가 실무 3개, HR 2개, 위원장 1개 역할을 담당합니다. |

실시간 검토에서 Codex는 구현 근거·장애 대응·처우 조건을, Claude Code는 직무 적합성·협업·위원장 조정을 담당합니다. 다섯 검토 역할에서 각각 의견과 토론 응답을 확인한 뒤, 위원장이 면접 질문 3개를 작성합니다. 여섯 역할은 두 모델을 공유합니다. 내부 판정은 공개하지 않습니다. 실패한 검토를 예제 결과로 대체하지 않습니다.

## 이용 한도와 데이터

- 본인 텍스트 PDF만 지원합니다. 최대 5MB, 20쪽입니다. 암호가 있거나 이미지로만 구성된 파일은 사용할 수 없습니다. PDF 원본과 파일명은 브라우저 밖으로 보내지 않습니다.
- 실시간 검토에 사용할 문장은 1 ~ 3개, 문장당 8 ~ 180자입니다. 식별 정보 자동 검사는 완전하지 않습니다. 이름, 회사명, 연락처를 직접 지우고 동의한 뒤 시작하세요. 수정한 문장과 원래 쪽수, 직무와 직무 항목이 서버를 거쳐 두 AI에 전달됩니다. 기본 연습에서 기입한 연차와 희망 연봉은 실시간 검토에 전달하지 않습니다.
- 동일 IP 10분당 1건, 전체 시간당 최대 6건입니다. IPv6는 /64 단위이며 공용 네트워크 사용자는 한도를 공유할 수 있습니다. 접수 후 실패한 작업도 포함됩니다. 한 번에 1건 처리하고 1건까지 대기합니다.
- 결과는 완료 후 15분간 같은 IP와 접수번호로 조회합니다. 처리 중에는 화면을 유지하세요. 작업과 한도는 단일 워커의 메모리에만 있으며 재시작하면 초기화됩니다. 조회 포함 분당 IP당 40회, 전체 180회입니다.
- 한 건당 최대 24회 실행기를 호출합니다. 이 수치는 금액 한도가 아닙니다. 역할별 요청 제한은 최대 120초입니다. 시작 후 600초가 지나면 새 호출을 시작하지 않습니다.

## 검증

2026년 12월 15일 합성 PDF 1건에서 경험 2개를 추출했습니다. 48.16초 동안 실제 실행기 23회 호출로 6개 역할, 의견 5개, 조정 2회, 맞춤 질문 3개와 첫 질문의 원문 근거를 확인했습니다. Gemini는 호출하지 않았습니다. 이 측정은 비공개 워커에서 진행했으며 방문자의 대기 시간을 보장하지 않습니다.

오프라인 테스트는 프로젝트 루트에서 실행합니다. Python 3.12 이상과 Node.js가 필요합니다.

```sh
PYTHONPATH=src:. python -m pytest -q tests/test_showcase_engine.py tests/test_showcase_live.py
node --test tests/test_showcase_ui.cjs
```

유료 검증은 자동 실행하지 않습니다. 합성 검증용 모듈은 실행 전 별도 승인과 CLI 인증이 필요합니다. 사용자 홈의 Library/Application Support/KantShowcase 아래 pdf-dual-v1.lock은 접수 기록이며 pdf-dual-v1.json은 성공 기록입니다. 기록을 지우거나 검증을 반복하지 않습니다.

## 배포

1. GitHub 자동 배포는 빌드 시 graph-files.json에 있는 공통 모듈만 ../src에서 복사합니다. 수동 배포는 프로젝트 루트에서 `python scripts/stage_showcase.py`를 실행합니다. 출력한 임시 폴더의 내용만 Vercel 프로젝트의 `hr-recruiting-screener/showcase` 경로에 배치합니다. 워커·CLI·HR 화면·인증 정보는 포함하지 않습니다. 설치는 `npm install`, 빌드는 `npm run build`, 출력 폴더는 `public`입니다.
2. 기본 연습은 `/api/screen`을 사용합니다. `GET /api/live`는 모델을 호출하지 않고 두 모델과 6개 역할을 사용하는 워커 연결 상태만 확인합니다. 연결이 끊기면 실시간 접수는 닫히고 기본 연습은 계속 열립니다.
3. 운영 승인과 검증이 끝난 경우에만 Claude Code·Codex 인증이 있는 전용 환경에서 워커를 실행합니다. HR 서비스의 환경 파일, DB, Notion에 연결하지 않습니다. 서버 두 곳에만 동일한 32바이트 난수의 소문자 64자리 hex `SHOWCASE_BRIDGE_KEY`를 둡니다.
4. 워커에는 `SHOWCASE_ALLOW_PAID=1`을 설정합니다. `PYTHONPATH=src:. python -m uvicorn showcase.worker:factory --factory --host 127.0.0.1 --port 8094 --workers 1 --no-access-log`로 실행합니다. HTTPS 중계 대상은 워커의 인증된 POST /public/jobs 및 /public/status 두 경로로 한정합니다.
5. Vercel 운영 환경에 `SHOWCASE_WORKER_HOST`(호스트명만), `SHOWCASE_BRIDGE_KEY`, `SHOWCASE_ENABLED=1`을 설정하고 다시 배포합니다. Vercel에서 전달하는 IP를 HMAC으로 변환합니다. 단일 IP가 없으면 접수를 거절합니다. 운영 URL에서 GET /api/live 응답의 ready가 true인지 확인합니다. 중단 시 중계를 종료합니다.

## Mac mini에서 실시간 검토 열기

운영용 Mac mini에서 본인 계정으로 Claude Code와 Codex, Tailscale, Vercel에 로그인합니다. Node.js와 uv 또는 프로젝트 가상환경이 필요합니다. Vercel CLI가 없으면 npx를 사용합니다. 이 실행 경로는 기존 합성 PDF의 검증 요약과 역할 구성을 대조하며 이력서 원문이나 API 키를 복사하지 않습니다.

프로젝트 루트에서 아래 명령을 용도에 따라 하나만 실행합니다.

| 명령 | 작업 |
| --- | --- |
| `zsh scripts/kant-mini.zsh` | 기기, 합성 검증 기록, CLI 로그인과 Tailscale 상태만 확인합니다. |
| `zsh scripts/kant-mini.zsh --publish` | 운영 연결 승인을 받은 뒤 사용합니다. Mac mini의 기기 도메인을 Tailscale Funnel로 공개하고 인증된 심사 API를 연결합니다. 지정된 Vercel 프로젝트의 운영용 중계 키, 호스트, 활성화 값 3개를 설정하고 기존 운영 배포를 다시 빌드합니다. |
| `zsh scripts/kant-mini.zsh --serve` | 같은 기기에서 같은 키와 주소로 재시작할 때 씁니다. Vercel 설정은 변경하지 않습니다. |

기존 중계가 하나만 있고 미니의 HTTPS 443 루트가 정확히 `http://127.0.0.1:8094`로 연결되며 공개 Funnel이 허용됐다면 그대로 재사용합니다. 임시 세션과 백그라운드 설정 모두 확인합니다. 다른 서비스나 추가 경로가 있으면 변경 없이 종료합니다. 중계를 재사용한 경우 심사 서버를 종료해도 기존 Funnel이 남기 때문에 해당 포트를 다른 용도로 사용하지 마세요.

승인을 기다리는 중에 심사 서버가 먼저 종료된 경우, 기존 중계 창은 유지하고 새 터미널에서 `zsh scripts/kant-mini.zsh --publish`를 실행합니다. 인증된 HTTPS 응답이 있을 때만 Vercel 환경 변수를 설정합니다.

정상 연결은 운영 사이트의 `GET /api/live`가 HTTP 200과 `{"ready":true}`를 반환해야 확인됩니다. 상태 확인은 AI 검토를 시작하지 않습니다. 터미널과 네트워크 연결을 유지하세요. Ctrl+C로 종료하거나 미니가 잠들면 실시간 검토를 이용할 수 없습니다. 기본 연습은 계속 이용할 수 있습니다.
