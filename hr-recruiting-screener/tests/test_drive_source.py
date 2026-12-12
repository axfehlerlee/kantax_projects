import json
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fpdf import FPDF

from hr_screener.application.ingestion import ingest_candidate
from hr_screener.domain.errors import DocumentFetchError
from hr_screener.infrastructure.files.drive_source import (
    DriveDocumentSource,
    FETCH_FAILED_MESSAGE,
)
from hr_screener.infrastructure.files.local_source import LocalDocumentSource
from hr_screener.infrastructure.files.pdf_reader import extract_pages
from hr_screener.infrastructure.files.source_factory import (
    DOCUMENT_SOURCE_ENV,
    DRIVE_CREDENTIALS_FILE_ENV,
    DRIVE_FOLDER_ID_ENV,
    create_document_source,
)

FOLDER_ID = "folderAAAAAAAAAA1"
FILE_ID = "fileBBBBBBBBBBBB2"
EMAIL = "screener@synthetic-project.iam.gserviceaccount.com"
SECRET_MARKER = "TOPSECRET-BODY-TEXT"


# 합성 서비스 계정 정보: 테스트마다 새로 만든 가짜 RSA 키 (실제 키 아님)
@pytest.fixture(scope="module")
def keypair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public_pem = (
        key.public_key()
        .public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    return {"client_email": EMAIL, "private_key": private_pem}, public_pem


# 합성 PDF: 영문 한 줄이 들어 있는 한 쪽짜리 문서
def make_pdf(text: str = "Built a seat reservation API") -> bytes:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, text)
    return bytes(pdf.output())


# 가짜 Drive: 토큰·메타데이터·내용 요청에 응답하고 호출 기록을 남기는 전송 계층
class FakeDrive:
    def __init__(self, meta=None, content=None, token_status=200, file_status=200):
        self.meta = {
            "id": FILE_ID,
            "name": "synthetic_resume.pdf",
            "mimeType": "application/pdf",
            "modifiedTime": "2026-01-02T03:04:05.000Z",
            "size": "1000",
            "parents": [FOLDER_ID],
            "trashed": False,
        }
        if meta:
            self.meta.update(meta)
        self.content = content if content is not None else b"%PDF-fake"
        self.token_status = token_status
        self.file_status = file_status
        self.calls: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if request.url.host == "oauth2.googleapis.com":
            if self.token_status != 200:
                return httpx.Response(self.token_status, text=SECRET_MARKER)
            return httpx.Response(
                200, json={"access_token": "tok-1", "expires_in": 3600}
            )
        if self.file_status != 200:
            return httpx.Response(self.file_status, text=SECRET_MARKER)
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=self.content)
        return httpx.Response(200, json=self.meta)

    def source(self, credentials, **kwargs) -> DriveDocumentSource:
        client = httpx.Client(transport=httpx.MockTransport(self.handler))
        return DriveDocumentSource(FOLDER_ID, credentials, client=client, **kwargs)

    @property
    def token_calls(self):
        return [c for c in self.calls if c.url.host == "oauth2.googleapis.com"]

    @property
    def file_calls(self):
        return [c for c in self.calls if c.url.host == "www.googleapis.com"]


# ---------- 정상 수집 ----------
def test_fetch_returns_document_in_port_shape(keypair):
    creds, _ = keypair
    fake = FakeDrive(content=b"%PDF-body")
    doc = fake.source(creds).fetch(FILE_ID)
    assert doc == {
        "file_id": FILE_ID,
        "name": "synthetic_resume.pdf",
        "modified": "2026-01-02T03:04:05.000Z",
        "content": b"%PDF-body",
    }


def test_token_request_is_signed_read_only_service_account_jwt(keypair):
    creds, public_pem = keypair
    fake = FakeDrive()
    fake.source(creds).fetch(FILE_ID)
    form = parse_qs(fake.token_calls[0].content.decode())
    assert form["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
    claims = jwt.decode(
        form["assertion"][0],
        public_pem,
        algorithms=["RS256"],
        audience="https://oauth2.googleapis.com/token",
        options={"verify_exp": False, "verify_iat": False},
    )
    assert claims["iss"] == EMAIL
    assert claims["scope"] == "https://www.googleapis.com/auth/drive.readonly"


def test_bearer_token_is_sent_and_reused_until_expiry(keypair):
    creds, _ = keypair
    fake = FakeDrive()
    source = fake.source(creds)
    source.fetch(FILE_ID)
    source.fetch(FILE_ID)
    assert len(fake.token_calls) == 1
    assert all(c.headers["Authorization"] == "Bearer tok-1" for c in fake.file_calls)


def test_expired_token_is_refreshed(keypair):
    creds, _ = keypair
    fake = FakeDrive()
    now = [1_000_000.0]
    source = fake.source(creds, clock=lambda: now[0])
    source.fetch(FILE_ID)
    now[0] += 4000
    source.fetch(FILE_ID)
    assert len(fake.token_calls) == 2


# ---------- 허용 범위 ----------
@pytest.mark.parametrize(
    "bad_ref",
    ["../etc/passwd", "https://drive.google.com/file/d/abc/view", "a b c", "", "short"],
)
def test_non_id_references_never_reach_drive(keypair, bad_ref):
    creds, _ = keypair
    fake = FakeDrive()
    with pytest.raises(DocumentFetchError):
        fake.source(creds).fetch(bad_ref)
    assert fake.calls == []


@pytest.mark.parametrize(
    "meta",
    [
        {"parents": ["otherFolderXXXXXX9"]},
        {"parents": []},
        {"trashed": True},
        {"mimeType": "application/vnd.google-apps.document"},
        {"size": str(50 * 1024 * 1024)},
    ],
    ids=["other-folder", "no-parent", "trashed", "not-pdf", "too-large-meta"],
)
def test_disallowed_files_are_rejected_without_downloading(keypair, meta):
    creds, _ = keypair
    fake = FakeDrive(meta=meta)
    with pytest.raises(DocumentFetchError):
        fake.source(creds).fetch(FILE_ID)
    assert not any(c.url.params.get("alt") == "media" for c in fake.file_calls)


def test_body_larger_than_limit_is_rejected_even_if_metadata_is_small(keypair):
    creds, _ = keypair
    fake = FakeDrive(content=b"x" * 2048)
    with pytest.raises(DocumentFetchError):
        fake.source(creds, max_bytes=1024).fetch(FILE_ID)


# ---------- 실패 처리 ----------
@pytest.mark.parametrize("status", [403, 404, 500])
def test_drive_errors_become_generic_fetch_error_without_leaking_body(keypair, status):
    creds, _ = keypair
    fake = FakeDrive(file_status=status)
    with pytest.raises(DocumentFetchError) as info:
        fake.source(creds).fetch(FILE_ID)
    assert str(info.value) == FETCH_FAILED_MESSAGE
    assert SECRET_MARKER not in repr(info.value)


def test_token_failure_becomes_generic_fetch_error(keypair):
    creds, _ = keypair
    fake = FakeDrive(token_status=401)
    with pytest.raises(DocumentFetchError) as info:
        fake.source(creds).fetch(FILE_ID)
    assert str(info.value) == FETCH_FAILED_MESSAGE
    assert SECRET_MARKER not in repr(info.value)


def test_network_error_becomes_fetch_error(keypair):
    creds, _ = keypair

    def boom(request):
        raise httpx.ConnectError("down")

    client = httpx.Client(transport=httpx.MockTransport(boom))
    source = DriveDocumentSource(FOLDER_ID, creds, client=client)
    with pytest.raises(DocumentFetchError):
        source.fetch(FILE_ID)


def test_private_key_never_appears_in_errors(keypair):
    creds, _ = keypair
    fake = FakeDrive(file_status=403)
    with pytest.raises(DocumentFetchError) as info:
        fake.source(creds).fetch(FILE_ID)
    assert "PRIVATE KEY" not in str(info.value)
    assert creds["private_key"] not in repr(info.value)


@pytest.mark.parametrize(
    "folder, creds_patch",
    [
        ("bad folder", {}),
        (FOLDER_ID, {"client_email": ""}),
        (FOLDER_ID, {"private_key": ""}),
    ],
)
def test_invalid_configuration_is_rejected_at_construction(
    keypair, folder, creds_patch
):
    creds, _ = keypair
    with pytest.raises(ValueError):
        DriveDocumentSource(folder, {**creds, **creds_patch})


# ---------- 기존 수집 흐름과 연결 ----------
def test_drive_document_flows_through_ingestion_with_evidence(keypair):
    creds, _ = keypair
    fake = FakeDrive(content=make_pdf("Built a seat reservation API"))
    application = {
        "target_role": "backend",
        "resume_facts": [
            {
                "fact_id": "f1",
                "statement": "좌석 예약 API 구현",
                "quote": "Built a seat reservation API",
                "source": {"page": 1},
            },
            {
                "fact_id": "f2",
                "statement": "문서에 없는 주장",
                "quote": "Led a team of 50",
            },
        ],
    }
    candidate = ingest_candidate(
        application, fake.source(creds), FILE_ID, extract_pages
    )
    verified, unverified = candidate["resume_facts"]
    assert verified["verified"] is True
    assert verified["evidence"][0]["document_id"] == FILE_ID
    assert verified["evidence"][0]["page"] == 1
    assert unverified["verified"] is False
    assert candidate["document"]["file_id"] == FILE_ID
    assert candidate["document"]["name"] == "synthetic_resume.pdf"
    assert candidate["document"]["status"] == "ok"


# ---------- 수집기 선택 ----------
def test_default_source_is_local(tmp_path, monkeypatch):
    monkeypatch.delenv(DOCUMENT_SOURCE_ENV, raising=False)
    assert isinstance(create_document_source(tmp_path), LocalDocumentSource)


def test_unknown_source_name_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv(DOCUMENT_SOURCE_ENV, "s3")
    with pytest.raises(ValueError):
        create_document_source(tmp_path)


def test_drive_source_requires_both_settings_and_names_only_variables(
    tmp_path, monkeypatch
):
    monkeypatch.setenv(DOCUMENT_SOURCE_ENV, "drive")
    monkeypatch.delenv(DRIVE_FOLDER_ID_ENV, raising=False)
    monkeypatch.delenv(DRIVE_CREDENTIALS_FILE_ENV, raising=False)
    with pytest.raises(ValueError) as info:
        create_document_source(tmp_path)
    assert DRIVE_FOLDER_ID_ENV in str(info.value)
    assert DRIVE_CREDENTIALS_FILE_ENV in str(info.value)


def test_drive_source_is_built_from_key_file(tmp_path, monkeypatch, keypair):
    creds, _ = keypair
    key_file = tmp_path / "key.json"
    key_file.write_text(json.dumps(creds), encoding="utf-8")
    monkeypatch.setenv(DOCUMENT_SOURCE_ENV, "drive")
    monkeypatch.setenv(DRIVE_FOLDER_ID_ENV, FOLDER_ID)
    monkeypatch.setenv(DRIVE_CREDENTIALS_FILE_ENV, str(key_file))
    source = create_document_source(tmp_path)
    assert isinstance(source, DriveDocumentSource)
    assert source.folder_id == FOLDER_ID


def test_unreadable_key_file_error_does_not_echo_path_contents(tmp_path, monkeypatch):
    bad = tmp_path / "key.json"
    bad.write_text("not json " + SECRET_MARKER, encoding="utf-8")
    monkeypatch.setenv(DOCUMENT_SOURCE_ENV, "drive")
    monkeypatch.setenv(DRIVE_FOLDER_ID_ENV, FOLDER_ID)
    monkeypatch.setenv(DRIVE_CREDENTIALS_FILE_ENV, str(bad))
    with pytest.raises(ValueError) as info:
        create_document_source(tmp_path)
    assert SECRET_MARKER not in str(info.value)
