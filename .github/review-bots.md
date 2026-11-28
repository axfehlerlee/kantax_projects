# PR 검토 구성

- Codex: 저장소에 기존 연결된 ChatGPT Codex Connector의 자동 PR 리뷰
- Codecov: RAG 단위 테스트 커버리지 XML 업로드 및 PR 댓글·상태 검사
- Dependabot: RAG·게시판 uv 의존성과 GitHub Actions 주간 업데이트
- Gitleaks: B팀과 동일한 공식 배포 버전·체크섬 기반 비밀정보 검사
- RAG quality: Python 문법, Ruff 오류 검사, 추천·평가 스키마 Mypy, 외부 API 없는 단위 테스트

Codecov 업로드 인증은 공식 Action의 OIDC 사용. 장기 토큰 복사 불필요.
Codecov 앱의 해당 저장소 접근 및 서비스 활성화는 GitHub 설치 설정에서 별도 확인 필요.
Dependabot 설정은 기본 브랜치에 병합된 뒤 적용. 자동 병합 설정 없음.

기존 게시판 워크플로는 게시판 폴더에서 테스트 실행하여 RAG 테스트의 다른 의존성 수집 방지.
