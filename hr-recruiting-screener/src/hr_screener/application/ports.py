from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Any, Protocol


# 모델 실행 결과: 응답 본문 및 제공자가 보고한 모델·사용량·USD 비용
@dataclass(frozen=True)
class AgentResult:
    text: str
    model: str | None = None
    usage_details: dict[str, int] | None = None
    cost_details: dict[str, float] | None = None
    error: str | None = None


AgentRunner = Callable[[str, str], str | AgentResult]

# 처우 조회 함수 시그니처: 직무·연차·희망 연봉을 받아 처우 상태 딕셔너리 반환
SalaryLookup = Callable[[str, float | None, int | None], dict[str, Any]]

# PDF 페이지 추출 함수 시그니처: 바이트를 받아 페이지별 텍스트·상태 목록 반환
PdfExtractor = Callable[[bytes], list[dict[str, Any]]]


# 문서 수집 인터페이스: 파일 식별자를 받아 내용과 메타데이터 반환 (Drive MCP·로컬 어댑터가 구현)
class DocumentSource(Protocol):
    def fetch(self, file_ref: str) -> dict[str, Any]: ...


# 프롬프트 템플릿 인터페이스: Langfuse 프롬프트 객체와 동일한 형태
class PromptTemplate(Protocol):
    name: str
    version: int

    def compile(self, **variables: Any) -> str: ...


# 프롬프트 저장소 인터페이스: 이름·라벨·고정 버전으로 조회 및 등록
class PromptStore(Protocol):
    def get(
        self, name: str, label: str = "production", version: int | None = None
    ) -> PromptTemplate: ...

    def upsert(
        self,
        name: str,
        template: str,
        labels: tuple[str, ...] = ("production",),
    ) -> PromptTemplate: ...


# Notion 클라이언트 인터페이스: 발행 식별자로 기존 페이지 조회, 페이지 생성
class NotionClient(Protocol):
    def find_page(self, key: str) -> dict[str, Any] | None: ...

    def create_page(self, payload: dict[str, Any]) -> dict[str, Any]: ...


# 실행·발행 저장소 인터페이스: PostgreSQL·메모리 저장소가 공통 구현
class RunStore(Protocol):
    def init_schema(self) -> None: ...

    def save(
        self,
        thread_id: str,
        status: str,
        current_stage: str | None = None,
        last_error: str | None = None,
        target_role: str | None = None,
        dossier: dict[str, Any] | None = None,
    ) -> None: ...

    def claim(
        self,
        thread_id: str,
        owner: str,
        input_hash: str,
        target_role: str | None = None,
    ) -> tuple[bool, dict[str, Any]]: ...

    def transition(
        self, thread_id: str, from_statuses: list[str], to_status: str
    ) -> bool: ...

    def save_review(
        self, thread_id: str, expected_version: int, review: dict[str, Any]
    ) -> bool: ...

    def load(self, thread_id: str) -> dict[str, Any] | None: ...

    def list_runs(self, owner: str) -> list[dict[str, Any]]: ...

    def delete(self, thread_id: str) -> None: ...

    def claim_publication(
        self, key: str, thread_id: str, card_version: int
    ) -> tuple[bool, dict[str, Any]]: ...

    def save_publication(
        self,
        key: str,
        status: str,
        page_id: str | None = None,
        url: str | None = None,
        last_error: str | None = None,
    ) -> None: ...

    def load_publication(self, key: str) -> dict[str, Any] | None: ...


# 관측 단위 핸들: generation·tool 실행 결과를 기록하는 최소 인터페이스
class ObservationHandle(Protocol):
    def update(
        self,
        *,
        output: Any = None,
        metadata: dict[str, Any] | None = None,
        level: str | None = None,
        status_message: str | None = None,
        model: str | None = None,
        usage_details: dict[str, int] | None = None,
        cost_details: dict[str, float] | None = None,
    ) -> None: ...


# 트레이스 핸들: 심사 1건의 루트 트레이스 출력·점수·콜백 제공
class TraceHandle(Protocol):
    trace_id: str | None

    def callbacks(self) -> list[Any]: ...

    def set_output(self, output: Any) -> None: ...

    def score(
        self,
        name: str,
        value: float | str,
        *,
        data_type: str | None = None,
        comment: str | None = None,
    ) -> None: ...


# 트레이싱 포트: Langfuse·메모리 트레이서가 구현 (application 계층은 구체 SDK를 알지 않음)
class ScreeningTracer(Protocol):
    def trace_screening(
        self,
        thread_id: str,
        candidate: dict[str, Any],
        owner: str | None = None,
    ) -> AbstractContextManager[TraceHandle]: ...

    def observe_generation(
        self,
        *,
        name: str,
        model: str | None,
        prompt: PromptTemplate | None,
        input_data: Any,
        metadata: dict[str, Any] | None = None,
    ) -> AbstractContextManager[ObservationHandle]: ...

    def observe_tool(
        self,
        *,
        name: str,
        input_data: Any,
        metadata: dict[str, Any] | None = None,
    ) -> AbstractContextManager[ObservationHandle]: ...

    def flush(self) -> None: ...
