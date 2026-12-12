import json
import os
from contextlib import nullcontext
from threading import Lock
from typing import Any
from uuid import UUID

import httpx

API_ROOT = "https://api.notion.com/v1"
API_VERSION = "2026-12-01"
PROPERTY_TYPES = {
    "심사 ID": "rich_text",
    "카드 버전": "number",
    "직무": "rich_text",
    "서류 심사 의견": "select",
    "면접 대상": "checkbox",
    "합의 여부": "checkbox",
    "조정 횟수": "number",
}


def _identifier(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, AttributeError) as exc:
        raise ValueError("Notion 대상 ID 형식 오류") from exc


# Notion 텍스트 변환: API 항목 길이 제한에 맞춘 분할 및 원문 순서 보존
def _rich_text(text: str) -> list[dict[str, Any]]:
    if len(text) > 100_000:
        raise ValueError("Notion 텍스트 길이 제한 초과")
    return [
        {"type": "text", "text": {"content": text[start : start + 1_000]}}
        for start in range(0, len(text), 1_000)
    ]


# Notion API 어댑터: 단일 페이지 생성과 심사 ID·카드 버전 기반 멱등 조회
class HttpNotionClient:
    def __init__(
        self,
        token: str,
        database_id: str | None = None,
        data_source_id: str | None = None,
        client: httpx.Client | None = None,
    ):
        if not token.strip() or bool(database_id) == bool(data_source_id):
            raise ValueError("Notion 토큰과 데이터베이스 또는 데이터소스 ID 하나 필요")
        self._token = token
        self._database_id = _identifier(database_id) if database_id else None
        self._source_id = _identifier(data_source_id) if data_source_id else None
        self._client = client
        self._properties: dict[str, Any] | None = None
        self._create_lock = Lock()

    def _request(self, method: str, path: str, body=None) -> dict[str, Any]:
        context = (
            nullcontext(self._client)
            if self._client is not None
            else httpx.Client(timeout=20)
        )
        try:
            with context as client:
                response = client.request(
                    method,
                    API_ROOT + path,
                    headers={
                        "Authorization": f"Bearer {self._token}",
                        "Notion-Version": API_VERSION,
                    },
                    json=body,
                    timeout=20,
                )
                response.raise_for_status()
                result = response.json()
            if not isinstance(result, dict):
                raise ValueError("Notion 응답 형식 오류")
            return result
        except (httpx.HTTPError, ValueError):
            raise RuntimeError("Notion 요청 실패") from None

    def _data_source(self) -> str:
        if self._source_id is None:
            sources = self._request("GET", f"/databases/{self._database_id}").get(
                "data_sources", []
            )
            if len(sources) != 1:
                raise ValueError(
                    "Notion 데이터소스가 여러 개이거나 없음: 대상 ID 직접 지정 필요"
                )
            self._source_id = _identifier(sources[0]["id"])
        return self._source_id

    # 대상 스키마 확인: 기존 데이터베이스의 속성·선택 옵션 변경 없는 검증
    def validate_schema(self) -> str:
        if self._properties is None:
            data = self._request("GET", f"/data_sources/{self._data_source()}")
            properties = data.get("properties", {})
            for name, kind in PROPERTY_TYPES.items():
                if properties.get(name, {}).get("type") != kind:
                    raise ValueError(f"Notion 속성 형식 확인 필요: {name} ({kind})")
            titles = [
                name
                for name, value in properties.items()
                if value.get("type") == "title"
            ]
            options = {
                item["name"]
                for item in properties["서류 심사 의견"]
                .get("select", {})
                .get("options", [])
            }
            if (
                len(titles) != 1
                or not {"면접 진행 권고", "조건 확인 후 면접 진행"} <= options
            ):
                raise ValueError(
                    "Notion 제목 속성과 서류 심사 의견 선택 옵션 확인 필요"
                )
            self._properties = properties
        return next(
            name
            for name, value in self._properties.items()
            if value.get("type") == "title"
        )

    def find_page(self, key: str) -> dict[str, Any] | None:
        thread_id, separator, version = key.rpartition(":")
        if not separator or not version.isdigit() or int(version) < 1:
            raise ValueError("Notion 발행 식별자 형식 오류")
        thread_id = _identifier(thread_id)
        result = self._request(
            "POST",
            f"/data_sources/{self._data_source()}/query",
            {
                "filter": {
                    "and": [
                        {"property": "심사 ID", "rich_text": {"equals": thread_id}},
                        {"property": "카드 버전", "number": {"equals": int(version)}},
                    ]
                },
                "page_size": 2,
            },
        )
        pages = result.get("results", [])
        if len(pages) > 1 or result.get("has_more"):
            raise ValueError("같은 발행 식별자의 Notion 페이지 중복 확인 필요")
        if not pages:
            return None
        return {"page_id": pages[0]["id"], "url": pages[0]["url"]}

    def create_page(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._create_lock:
            return self._create_page(payload)

    def _create_page(self, payload: dict[str, Any]) -> dict[str, Any]:
        blocks = []
        for block in payload["children"]:
            kind = block["type"]
            if kind not in {
                "heading_2",
                "paragraph",
                "bulleted_list_item",
                "numbered_list_item",
            }:
                raise ValueError("지원하지 않는 Notion 블록 종류")
            blocks.append(
                {
                    "object": "block",
                    "type": kind,
                    kind: {"rich_text": _rich_text(block["text"])},
                }
            )
        # 하나의 생성 요청으로 완전한 본문 전달: 중간 페이지의 완료 오인 방지
        if len(blocks) > 100:
            raise ValueError("Notion 카드 블록 100개 제한 초과")
        title_property = self.validate_schema()
        existing = self.find_page(payload["key"])
        if existing is not None:
            return existing
        values = payload["properties"]
        properties = {title_property: {"title": _rich_text(values["지원자"])}}
        for name, kind in PROPERTY_TYPES.items():
            value = values[name]
            if kind == "rich_text":
                value = _rich_text(value)
            elif kind == "select":
                value = {"name": value}
            properties[name] = {kind: value}
        body = {
            "parent": {"type": "data_source_id", "data_source_id": self._data_source()},
            "properties": properties,
            "children": blocks,
        }
        if len(json.dumps(body, ensure_ascii=False).encode()) > 500_000:
            raise ValueError("Notion 카드 요청 크기 제한 초과")
        page = self._request("POST", "/pages", body)
        return {"page_id": page["id"], "url": page["url"]}


# 실행 설정 기반 조립: 연결 미설정은 비활성, 부분 설정은 시작 오류
def create_notion_client() -> HttpNotionClient | None:
    token = (os.environ.get("HR_SCREENER_NOTION_TOKEN") or "").strip()
    database = (os.environ.get("HR_SCREENER_NOTION_DATABASE_ID") or "").strip()
    source = (os.environ.get("HR_SCREENER_NOTION_DATA_SOURCE_ID") or "").strip()
    if not any((token, database, source)):
        return None
    return HttpNotionClient(token, database or None, source or None)
