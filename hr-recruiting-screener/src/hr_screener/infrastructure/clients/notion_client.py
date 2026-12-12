import asyncio
import json
import os
import re
import string
from contextlib import asynccontextmanager
from threading import Lock
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

MCP_URL = "https://mcp.notion.com/mcp"
MCP_VERSION = "2026-07-28"
PROPERTY_TYPES = {
    "심사 ID": "text",
    "카드 버전": "number",
    "직무": "text",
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


# MCP 페이지 식별자 변환: Notion 페이지 주소와 UUID의 일치 검사
def _page(row: dict[str, Any]) -> dict[str, str]:
    url = row["url"]
    parsed = urlsplit(url)
    match = re.search(
        r"([0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}|[0-9a-fA-F]{32})$",
        parsed.path,
    )
    if (
        parsed.scheme != "https"
        or parsed.hostname
        not in ("app.notion.com", "www.notion.so", "notion.so", "www.notion.com")
        or not match
    ):
        raise ValueError("Notion 페이지 주소 형식 오류")
    page_id = _identifier(match[1])
    if row.get("id") and _identifier(row["id"]) != page_id:
        raise ValueError("Notion 페이지 식별자 불일치")
    return {"page_id": page_id, "url": url}


# 본문 변환: 원문 문법·태그의 비활성화와 지원 블록 순서 보존
def _markdown(blocks: list[dict[str, Any]]) -> str:
    if len(blocks) > 100:
        raise ValueError("Notion 카드 블록 100개 제한 초과")
    prefixes = {
        "heading_2": "## ",
        "paragraph": "",
        "bulleted_list_item": "- ",
        "numbered_list_item": "1. ",
    }
    lines = []
    for block in blocks:
        text = block["text"]
        if block["type"] not in prefixes or len(text) > 100_000:
            raise ValueError("Notion 카드 본문 형식·길이 확인 필요")
        escaped = re.sub("([" + re.escape(string.punctuation) + "])", r"\\\1", text)
        lines.append(prefixes[block["type"]] + escaped.replace("\n", "\\\n"))
    return "\n\n".join(lines)


# 공식 원격 Notion MCP 어댑터: 읽기·생성과 기존 발행 식별자 대조
class McpNotionClient:
    def __init__(
        self,
        token: str,
        database_id: str | None = None,
        data_source_id: str | None = None,
        *,
        server: Any = None,
    ):
        if not token.strip() or bool(database_id) == bool(data_source_id):
            raise ValueError(
                "Notion MCP 토큰과 데이터베이스 또는 데이터소스 ID 하나 필요"
            )
        self._token = token
        self._database_id = _identifier(database_id) if database_id else None
        self._source_id = _identifier(data_source_id) if data_source_id else None
        self._server = server
        self._properties: dict[str, Any] | None = None
        self._markdown_ready = False
        self._create_lock = Lock()

    @asynccontextmanager
    async def _session(self):
        if self._server is not None:
            async with Client(self._server, mode=MCP_VERSION) as client:
                yield client
        else:
            async with httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {self._token}"}, timeout=30
            ) as http:
                transport = streamable_http_client(MCP_URL, http_client=http)
                async with Client(
                    transport, mode=MCP_VERSION, read_timeout_seconds=30
                ) as client:
                    yield client

    def _call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async def invoke():
            async with asyncio.timeout(45):
                async with self._session() as client:
                    cursor = None
                    while True:
                        catalog = await client.list_tools(cursor=cursor)
                        names = {tool.name for tool in catalog.tools}
                        selected = next(
                            (
                                value
                                for value in ("notion-" + name, name)
                                if value in names
                            ),
                            None,
                        )
                        if selected is not None:
                            break
                        cursor = catalog.next_cursor
                        if not cursor:
                            raise ValueError("Notion MCP 필수 도구 없음")
                    result = await client.call_tool(selected, arguments)
                if result.is_error:
                    raise RuntimeError("Notion MCP 도구 오류")
                data = result.structured_content
                if data is None:
                    texts = [
                        block.text for block in result.content if block.type == "text"
                    ]
                    if len(texts) != 1:
                        raise ValueError("Notion MCP 응답 형식 오류")
                    data = json.loads(texts[0])
                if not isinstance(data, dict):
                    raise ValueError("Notion MCP 응답 형식 오류")
                return data

        try:
            return asyncio.run(invoke())
        except Exception:
            raise RuntimeError(
                "Notion MCP 요청 실패: 연결·권한·대상 확인 필요"
            ) from None

    def _data_source(self) -> str:
        if self._source_id is None:
            data = self._call("fetch", {"id": self._database_id})
            sources = re.findall(
                r'<data-source url="collection://([0-9a-fA-F-]+)"', data.get("text", "")
            )
            if len(sources) != 1:
                raise ValueError(
                    "Notion 데이터소스가 여러 개이거나 없음: 대상 ID 직접 지정 필요"
                )
            self._source_id = _identifier(sources[0])
        return "collection://" + self._source_id

    # 대상 스키마 확인: 기존 데이터베이스의 속성·선택 옵션 변경 없는 검증
    def validate_schema(self) -> str:
        if self._properties is None:
            data = self._call("fetch", {"id": self._data_source()})
            match = re.search(
                r"<data-source-state>\s*(.*?)\s*</data-source-state>",
                data.get("text", ""),
                re.S,
            )
            if not match:
                raise ValueError("Notion 데이터소스 스키마 응답 확인 필요")
            properties = json.loads(match[1])["schema"]
            for name, kind in PROPERTY_TYPES.items():
                if properties.get(name, {}).get("type") != kind:
                    raise ValueError(f"Notion 속성 형식 확인 필요: {name} ({kind})")
            titles = [
                name
                for name, value in properties.items()
                if value.get("type") == "title"
            ]
            options = {
                item["name"] for item in properties["서류 심사 의견"].get("options", [])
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
        self.validate_schema()
        result = self._call(
            "query-data-sources",
            {
                "data": {
                    "mode": "rows",
                    "data_source_url": self._data_source(),
                    "limit": 2,
                    "filter": {
                        "type": "group",
                        "operator": "and",
                        "filters": [
                            {
                                "type": "property",
                                "property": "심사 ID",
                                "propertyType": "text",
                                "operator": "string_is",
                                "value": {"type": "exact", "value": thread_id},
                            },
                            {
                                "type": "property",
                                "property": "카드 버전",
                                "propertyType": "number",
                                "operator": "number_equals",
                                "value": {"type": "exact", "value": int(version)},
                            },
                        ],
                    },
                }
            },
        )
        rows = result.get("results")
        if (
            not isinstance(rows, list)
            or len(rows) > 1
            or result.get("has_more")
            or result.get("next_cursor")
        ):
            raise ValueError("Notion 발행 조회 결과 확인 필요")
        return _page(rows[0]) if rows else None

    def create_page(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._create_lock:
            title = self.validate_schema()
            existing = self.find_page(payload["key"])
            if existing is not None:
                return existing
            if not self._markdown_ready:
                self._call(
                    "fetch", {"id": "notion://docs/notion-flavored-markdown-spec"}
                )
                self._markdown_ready = True
            values = payload["properties"]
            properties = {title: values["지원자"]}
            for name, kind in PROPERTY_TYPES.items():
                value = values[name]
                properties[name] = (
                    ("__YES__" if value else "__NO__") if kind == "checkbox" else value
                )
            body = {
                "parent": {"data_source_id": self._data_source()},
                "allow_async": False,
                "pages": [
                    {
                        "properties": properties,
                        "content": _markdown(payload["children"]),
                    }
                ],
            }
            if len(json.dumps(body, ensure_ascii=False).encode()) > 500_000:
                raise ValueError("Notion 카드 요청 크기 제한 초과")
            result = self._call("create-pages", body)
            pages = result.get("pages")
            if not isinstance(pages, list) or len(pages) != 1:
                raise ValueError("Notion 생성 결과 확인 필요")
            return _page(pages[0])


# 실행 설정 기반 조립: 연결 미설정은 비활성, 부분 설정은 시작 오류
def create_notion_client() -> McpNotionClient | None:
    token = (os.environ.get("HR_SCREENER_NOTION_TOKEN") or "").strip()
    database = (os.environ.get("HR_SCREENER_NOTION_DATABASE_ID") or "").strip()
    source = (os.environ.get("HR_SCREENER_NOTION_DATA_SOURCE_ID") or "").strip()
    if not any((token, database, source)):
        return None
    return McpNotionClient(token, database or None, source or None)
