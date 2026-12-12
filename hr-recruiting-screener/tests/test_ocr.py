import os
import uuid
from io import BytesIO
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application.ingestion import ingest_candidate
from hr_screener.application.screening import run_screening
from hr_screener.domain.briefing import meeting_reasons, unconfirmed_facts
from hr_screener.domain.evidence import attach_evidence, document_status
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.files import ocr as ocr_module
from hr_screener.infrastructure.files.local_source import LocalDocumentSource
from hr_screener.infrastructure.files.ocr import (
    OCR_ENV,
    OcrError,
    create_pdf_extractor,
    with_ocr,
)
from hr_screener.infrastructure.files.pdf_reader import extract_pages
from hr_screener.infrastructure.graph.workflow import build_graph

FIXTURES = Path(__file__).parent.parent / "fixtures"
QUOTE = "좌석 예약 API를 구현"


def _pages(*specs):
    return [
        {"page": n, "text": text, "status": status}
        for n, (text, status) in enumerate(specs, start=1)
    ]


def _extractor(pages, ocr_text="", fail=False, **kwargs):
    calls = []

    def fake_render(content, index):
        calls.append(index)
        return b"png"

    def fake_ocr(image):
        if fail:
            raise OcrError("boom")
        return ocr_text

    base = lambda content: [dict(p) for p in pages]  # noqa: E731
    return with_ocr(base, fake_ocr, render=fake_render, **kwargs), calls


# ---------- OCR 보강 추출 ----------
def test_only_empty_pages_are_read_with_ocr():
    extract, calls = _extractor(
        _pages(("본문", "ok"), ("", "empty")), ocr_text="  읽은 글자  "
    )
    pages = extract(b"pdf")
    assert calls == [1]
    assert pages[0] == {"page": 1, "text": "본문", "status": "ok"}
    assert pages[1] == {"page": 2, "text": "읽은 글자", "status": "ocr"}


@pytest.mark.parametrize("kwargs", [{"fail": True}, {"ocr_text": "   "}])
def test_failed_or_blank_ocr_keeps_page_unreadable(kwargs):
    extract, _ = _extractor(_pages(("", "empty")), **kwargs)
    pages = extract(b"pdf")
    assert pages[0]["status"] == "empty"
    assert document_status(pages) == "needs_ocr"


def test_ocr_page_limit():
    extract, calls = _extractor(_pages(*[("", "empty")] * 5), ocr_text="x", max_pages=2)
    pages = extract(b"pdf")
    assert calls == [0, 1]
    assert [p["status"] for p in pages] == ["ocr", "ocr", "empty", "empty", "empty"]


def test_document_status_distinguishes_ocr():
    assert document_status(_pages(("a", "ok"), ("b", "ocr"))) == "ocr"
    assert document_status(_pages(("b", "ocr"), ("", "empty"))) == "partial"
    assert document_status(_pages(("a", "ok"))) == "ok"


# ---------- OCR 결과는 근거로 인정하지 않음 ----------
def test_quote_found_only_in_ocr_text_stays_unverified_with_page_hint():
    pages = _pages(("표지", "ok"), ("좌석  예약 A P I 를 구현 했다", "ocr"))
    [fact] = attach_evidence(
        [{"statement": "예약 API", "quote": QUOTE}], pages, "doc.pdf", "h"
    )
    assert fact["verified"] is False
    assert fact["evidence"] == []
    assert fact["ocr_hint"] == {"document_id": "doc.pdf", "page": 2}


def test_text_layer_match_wins_over_ocr_and_has_no_hint():
    pages = _pages((QUOTE, "ocr"), (QUOTE, "ok"))
    [fact] = attach_evidence(
        [{"statement": "s", "quote": QUOTE, "ocr_hint": {"page": 9}}],
        pages,
        "d",
        "h",
    )
    assert fact["verified"] is True
    assert fact["evidence"][0]["page"] == 2
    assert "ocr_hint" not in fact


def test_unmatched_quote_gets_no_hint():
    [fact] = attach_evidence(
        [{"statement": "s", "quote": "없는 문장"}], _pages(("다른 글", "ocr")), "d", "h"
    )
    assert fact["verified"] is False
    assert "ocr_hint" not in fact


def test_card_tells_interviewer_to_check_original(tmp_path):
    application = load_json(FIXTURES / "candidate_backend.json")
    quote = application["resume_facts"][0]["quote"]
    (tmp_path / "scan.pdf").write_bytes(b"%PDF-synthetic")
    extract, _ = _extractor(_pages(("", "empty")), ocr_text=quote)
    candidate = ingest_candidate(
        application, LocalDocumentSource(tmp_path), "scan.pdf", extract
    )
    store, tid = MemoryRunStore(), str(uuid.uuid4())
    graph = build_graph(
        candidate,
        load_json(FIXTURES / "salary_bands.json"),
        checkpointer=InMemorySaver(),
    )
    card = run_screening(graph, candidate, tid, store, owner="kant-hr")

    assert meeting_reasons(card) == []
    assert "OCR로 1쪽에서 찾음" in unconfirmed_facts(card)[0]
    assert any(n["title"] == "OCR로 읽은 문서" for n in card["special_notes"])


@pytest.mark.parametrize(
    "ocr_text",
    ["좌석 예약 API 구현했다", "좌석 예약 APIS 구현했다"],
    ids=["dropped-particle", "misread-letter"],
)
def test_small_ocr_typos_still_point_to_the_page(ocr_text):
    [fact] = attach_evidence(
        [{"statement": "s", "quote": "좌석 예약 API를 구현했다"}],
        _pages((ocr_text, "ocr")),
        "d",
        "h",
    )
    assert fact["ocr_hint"]["page"] == 1
    assert fact["verified"] is False and fact["evidence"] == []


@pytest.mark.parametrize(
    "quote, text",
    [
        ("좌석 예약 API를 구현했다", "물류 배차 서비스를 안정적으로 운영했다"),
        ("API 구현", "APl 구혐"),
    ],
    ids=["different-sentence", "short-quote-needs-exact"],
)
def test_unrelated_or_short_quotes_get_no_fuzzy_hint(quote, text):
    [fact] = attach_evidence(
        [{"statement": "s", "quote": quote}], _pages((text, "ocr")), "d", "h"
    )
    assert "ocr_hint" not in fact


def test_fuzzy_matching_never_applies_to_text_layer():
    [fact] = attach_evidence(
        [{"statement": "s", "quote": "좌석 예약 API를 구현했다"}],
        _pages(("좌석 예약 API 구현했다", "ok")),
        "d",
        "h",
    )
    assert fact["verified"] is False and "ocr_hint" not in fact


@pytest.mark.parametrize(
    "quote, ocr_text",
    [
        ("Kubernetes 운영 경험 있음", "Kubernetes 운영 경험 없음"),
        ("희망 연봉은 6,000만 원입니다", "희망 연봉은 8,000만 원입니다"),
        ("백엔드 서비스를 3년간 운영했다", "백엔드 서비스를 5년간 운영했다"),
        ("대규모 서비스를 직접 운영했다", "대규모 서비스를 직접 운영하지 않았다"),
    ],
    ids=["negation", "salary", "years", "trailing-negation"],
)
def test_similar_text_with_different_meaning_gets_no_hint(quote, ocr_text):
    [fact] = attach_evidence(
        [{"statement": "s", "quote": quote}], _pages((ocr_text, "ocr")), "d", "h"
    )
    assert "ocr_hint" not in fact


def test_exact_ocr_page_wins_over_earlier_similar_page():
    pages = _pages(
        ("좌석 예약 API 구현했다", "ocr"), ("좌석 예약 API를 구현했다", "ocr")
    )
    [fact] = attach_evidence(
        [{"statement": "s", "quote": "좌석 예약 API를 구현했다"}], pages, "d", "h"
    )
    assert fact["ocr_hint"]["page"] == 2


# ---------- 선택과 설치 점검 ----------
def test_ocr_is_off_by_default(monkeypatch):
    monkeypatch.delenv(OCR_ENV, raising=False)
    assert create_pdf_extractor() is extract_pages


def test_unknown_ocr_engine_is_rejected(monkeypatch):
    monkeypatch.setenv(OCR_ENV, "cloud")
    with pytest.raises(ValueError):
        create_pdf_extractor()


def test_missing_tesseract_stops_at_startup(monkeypatch):
    pytest.importorskip("pypdfium2")
    monkeypatch.setenv(OCR_ENV, "tesseract")
    monkeypatch.setattr(ocr_module.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="tesseract"):
        create_pdf_extractor()


# ---------- 실제 렌더링과 인식 (합성 이미지 PDF) ----------
def _image_only_pdf(text: str) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1240, 400), "white")
    ImageDraw.Draw(image).text(
        (60, 150), text, fill="black", font=ImageFont.load_default(size=64)
    )
    buffer = BytesIO()
    image.save(buffer, format="PDF", resolution=150)
    return buffer.getvalue()


def test_image_only_pdf_page_renders_to_png():
    pytest.importorskip("pypdfium2")
    content = _image_only_pdf("Seat reservation")
    assert extract_pages(content)[0]["status"] == "empty"
    assert ocr_module.render_page(content, 0).startswith(b"\x89PNG")


def test_real_tesseract_reads_image_only_pdf(monkeypatch):
    monkeypatch.setenv(OCR_ENV, "tesseract")
    try:
        extract = create_pdf_extractor()
    except ValueError:
        if os.environ.get("HR_SCREENER_REQUIRE_OCR_TEST"):
            raise
        pytest.skip("tesseract 또는 OCR 의존성이 설치되어 있지 않음")
    [page] = extract(_image_only_pdf("Seat reservation system"))
    assert page["status"] == "ocr"
    assert "reservation" in page["text"].lower()
