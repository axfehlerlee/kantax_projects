from tests.test_api import approve
import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from mcp.server.mcpserver import MCPServer

from hr_screener.application.publishing import build_notion_payload, publish_card
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.infrastructure.clients.notion_client import (
    PROPERTY_TYPES,
    McpNotionClient,
    _page,
    create_notion_client,
)
from hr_screener.infrastructure.entrypoints import web
from tests.test_notion import completed

DATABASE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SOURCE = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
PAGE = {
    "id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    "url": "https://www.notion.so/cccccccccccc4ccc8ccccccccccccccc",
}


class NotionMCP:
    def __init__(self, prefix="notion-"):
        self.requests = []
        self.pages = []
        self.created = []
        self.fail_query = False
        self.lose_response = False
        self.schema = {name: {"type": kind} for name, kind in PROPERTY_TYPES.items()}
        self.schema["제목"] = {"type": "title"}
        self.schema["서류 심사 의견"]["options"] = [
            {"name": name} for name in ("면접 진행 권고", "조건 확인 후 면접 진행")
        ]
        self.server = MCPServer("synthetic-notion")

        @self.server.tool(name=prefix + "fetch")
        def fetch(id: str) -> dict:
            self.requests.append(("fetch", {"id": id}))
            if id == DATABASE:
                return {
                    "text": f'<data-source url="collection://{SOURCE}"></data-source>'
                }
            if id.startswith("notion://docs/"):
                return {"text": "Synthetic Markdown specification"}
            assert id == "collection://" + SOURCE
            return {
                "text": "<data-source-state>"
                + json.dumps({"schema": self.schema})
                + "</data-source-state>"
            }

        @self.server.tool(name=prefix + "query-data-sources")
        def query(data: dict) -> dict:
            self.requests.append(("query-data-sources", data))
            if self.fail_query:
                raise ValueError("synthetic-token")
            return {"results": self.pages, "has_more": False}

        @self.server.tool(name=prefix + "create-pages")
        def create(parent: dict, pages: list[dict], allow_async: bool) -> dict:
            self.requests.append(("create-pages", {"parent": parent}))
            assert allow_async is False
            self.created.append({"parent": parent, **pages[0]})
            self.pages = [PAGE]
            if self.lose_response:
                raise ValueError("synthetic-token")
            return {"pages": [PAGE]}


@pytest.fixture
def remote():
    server = NotionMCP()
    adapter = McpNotionClient(
        "synthetic-token", database_id=DATABASE, server=server.server
    )
    return server, adapter


def test_client_preserves_all_payload_sections_and_property_types(remote, completed):
    server, adapter = remote
    _, thread_id, card = completed
    payload = build_notion_payload(card, thread_id)
    result = adapter.create_page(payload)
    assert result == {"page_id": PAGE["id"], "url": PAGE["url"]}
    body = server.created[0]
    assert body["parent"] == {"data_source_id": "collection://" + SOURCE}
    assert body["properties"]["제목"] == card["applicant"]["name"]
    assert body["properties"]["카드 버전"] == 1
    assert body["properties"]["면접 대상"] == "__YES__"
    assert (
        body["content"].index("## 만나는 이유")
        < body["content"].index("## 사람이 확인할 조건")
        < body["content"].index("## 면접 질문 3개")
    )
    query = next(data for name, data in server.requests if name == "query-data-sources")
    assert query["mode"] == "rows" and query["limit"] == 2
    assert [item["value"]["value"] for item in query["filter"]["filters"]] == [
        thread_id,
        1,
    ]
    assert any(
        data["id"].startswith("notion://docs/")
        for name, data in server.requests
        if name == "fetch"
    )


def test_lost_response_is_reconciled_without_second_page(remote, completed):
    server, adapter = remote
    server.lose_response = True
    store, thread_id, card = completed
    assert publish_card(card, thread_id, adapter, store)["status"] == "published"
    assert len(server.created) == 1
    assert publish_card(card, thread_id, adapter, store)["status"] == "published"
    assert len(server.created) == 1


def test_unprefixed_published_catalog_is_supported(completed):
    server = NotionMCP(prefix="")
    adapter = McpNotionClient(
        "synthetic-token", data_source_id=SOURCE, server=server.server
    )
    _, thread_id, card = completed
    assert (
        adapter.create_page(build_notion_payload(card, thread_id))["page_id"]
        == PAGE["id"]
    )
    assert len(server.created) == 1


def test_existing_page_survives_local_publication_store_reset(remote, completed):
    server, adapter = remote
    _, thread_id, card = completed
    server.pages = [PAGE]
    result = publish_card(card, thread_id, adapter, MemoryRunStore())
    assert result["status"] == "published" and server.created == []


def test_concurrent_adapter_creates_same_key_once(remote, completed):
    server, adapter = remote
    _, thread_id, card = completed
    payload = build_notion_payload(card, thread_id)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: adapter.create_page(payload), range(3)))
    assert len(server.created) == 1
    assert all(result["page_id"] == PAGE["id"] for result in results)


@pytest.mark.parametrize(
    "failure", ["query", "duplicate", "schema", "options", "blocks"]
)
def test_uncertain_target_or_invalid_payload_never_creates_page(
    remote, completed, failure
):
    server, adapter = remote
    store, thread_id, card = completed
    if failure == "query":
        server.fail_query = True
    elif failure == "duplicate":
        server.pages = [PAGE, PAGE]
    elif failure == "schema":
        server.schema["카드 버전"]["type"] = "rich_text"
    elif failure == "options":
        server.schema["서류 심사 의견"]["options"] = []
    if failure == "blocks":
        payload = build_notion_payload(card, thread_id)
        payload["children"] *= 101
        with pytest.raises(ValueError):
            adapter.create_page(payload)
    else:
        result = publish_card(card, thread_id, adapter, store)
        assert result["status"] == "needs_check"
        assert "synthetic-token" not in json.dumps(result)
    assert server.created == []
    assert {name for name, _ in server.requests} <= {
        "fetch",
        "query-data-sources",
        "create-pages",
    }


def test_long_plain_text_is_preserved_without_omission(remote, completed):
    server, adapter = remote
    _, thread_id, card = completed
    payload = build_notion_payload(card, thread_id)
    text = "경험😀" * 900
    payload["children"] = [{"type": "paragraph", "text": text}]
    adapter.create_page(payload)
    assert server.created[0]["content"] == text


def test_resume_tags_and_line_prefixes_are_literal_markdown(remote, completed):
    server, adapter = remote
    _, thread_id, card = completed
    payload = build_notion_payload(card, thread_id)
    payload["children"] = [
        {
            "type": "paragraph",
            "text": "<page>偽</page>\n# heading\n- item\n1. item\n[x](https://example.test)\n$x$ $$\n&lt;tag&gt; &amp; &#60; :smile:",
        }
    ]
    adapter.create_page(payload)
    content = server.created[0]["content"]
    assert "<page>" not in content
    assert "\\<page\\>" in content and "\\# heading" in content
    assert "\\- item" in content and "1\\. item" in content
    assert "\\[x\\]" in content
    assert "\\$x\\$" in content and "\\$\\$" in content
    assert "\\&lt\\;tag\\&gt\\;" in content and "\\&amp\\;" in content
    assert "\\&\\#60\\;" in content and "\\:smile\\:" in content


@pytest.mark.parametrize(
    "value", [{}, {"results": None}, {"results": [], "has_more": True}]
)
def test_uncertain_lookup_response_is_not_treated_as_absence(
    remote, completed, monkeypatch, value
):
    server, adapter = remote
    _, thread_id, card = completed
    original = adapter._call
    monkeypatch.setattr(
        adapter,
        "_call",
        lambda name, args: (
            value if name == "query-data-sources" else original(name, args)
        ),
    )
    with pytest.raises(ValueError):
        adapter.create_page(build_notion_payload(card, thread_id))
    assert server.created == []


def test_page_reference_accepts_notion_title_slug_and_rejects_foreign_origin():
    assert (
        _page({"url": PAGE["url"].replace("/cccc", "/synthetic-cccc")})["page_id"]
        == PAGE["id"]
    )
    with pytest.raises(ValueError):
        _page({"url": PAGE["url"].replace("www.notion.so", "example.test")})


@pytest.mark.parametrize("use_async", [False, True])
def test_configured_notion_adapter_publishes_after_hr_review(remote, use_async):
    server, adapter = remote
    app = (
        web.build_async_web_app(database_url="", notion_client=adapter)
        if use_async
        else web.build_web_app(notion_client=adapter)
    )
    assert server.created == []
    with TestClient(app) as client:
        response = client.post(
            "/v1/candidate/screen",
            headers={"X-API-Key": "demo-key"},
            json={
                "thread_id": str(uuid.uuid4()),
                "application_file": "candidate_backend.json",
                "resume_file": "resume_backend.pdf",
            },
        )
        assert response.status_code == 200
        assert response.json()["dossier"]["notion_url"] is None
        assert server.created == []
        tid = response.json()["thread_id"]
        approve(client, tid, {"X-API-Key": "demo-key"})
        assert (
            client.get(
                f"/v1/candidate/{tid}/dossier", headers={"X-API-Key": "demo-key"}
            ).json()["dossier"]["notion_url"]
            == PAGE["url"]
        )
    assert len(server.created) == 1


def test_optional_notion_configuration(monkeypatch):
    assert create_notion_client() is None
    monkeypatch.setenv("HR_SCREENER_NOTION_TOKEN", "synthetic-token")
    with pytest.raises(ValueError):
        create_notion_client()
    monkeypatch.setenv("HR_SCREENER_NOTION_DATABASE_ID", DATABASE)
    assert isinstance(create_notion_client(), McpNotionClient)
    monkeypatch.setenv("HR_SCREENER_NOTION_DATA_SOURCE_ID", SOURCE)
    with pytest.raises(ValueError):
        create_notion_client()


@pytest.mark.parametrize("target", ["not-a-uuid", "../../pages", "https://example.com"])
def test_target_id_validation_happens_before_network(target):
    with pytest.raises(ValueError):
        McpNotionClient("synthetic-token", database_id=target)
