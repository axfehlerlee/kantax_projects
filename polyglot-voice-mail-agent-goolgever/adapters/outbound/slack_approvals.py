import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from http.client import HTTPException, HTTPSConnection
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

from jinja2 import Environment, FileSystemLoader, select_autoescape


APPROVAL_PATH = "/v1/voice-mail/approvals/"
APPROVAL_RESPONSE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "X-Robots-Tag": "noindex, nofollow, noarchive",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
        "form-action 'self'; frame-ancestors 'none'"
    ),
}
_TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parents[2] / "templates"),
    autoescape=select_autoescape(),
)


class ApprovalConfigurationError(ValueError):
    pass


class ApprovalDeliveryError(RuntimeError):
    pass


class InvalidApprovalToken(ValueError):
    pass


class ExpiredApprovalToken(InvalidApprovalToken):
    pass


def _https_url(value: str, setting: str) -> SplitResult:
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError:
        raise ApprovalConfigurationError(f"Invalid {setting}") from None
    if (
        not value.isascii()
        or any(ord(char) <= 32 or ord(char) == 127 for char in value)
        or any(char in value for char in "\\?#")
        or url.scheme != "https"
        or not url.hostname
        or url.username is not None
        or url.password is not None
        or port == 0
    ):
        raise ApprovalConfigurationError(f"Invalid {setting}")
    host = f"[{url.hostname}]" if ":" in url.hostname else url.hostname
    authority = host if port is None else f"{host}:{port}"
    if authority != url.netloc.lower():
        raise ApprovalConfigurationError(f"Invalid {setting}")
    return url


def _public_host(host: str) -> bool:
    try:
        address = ip_address(host)
    except ValueError:
        labels = host.split(".")
        return (
            len(host) <= 253
            and len(labels) >= 2
            and labels[-1] not in {"local", "localhost", "internal", "lan"}
            and re.fullmatch(r"[a-z][a-z0-9-]*", labels[-1]) is not None
            and all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in labels
            )
        )
    return address.is_global and not address.is_multicast and "%" not in host


@dataclass(frozen=True)
class ApprovalLinkSettings:
    webhook_url: str = field(repr=False)
    base_url: str
    signing_secret: str = field(repr=False)
    ttl_seconds: int = 900

    def __post_init__(self) -> None:
        webhook = _https_url(self.webhook_url, "SLACK_APPROVAL_WEBHOOK_URL")
        if (
            webhook.hostname != "hooks.slack.com"
            or webhook.port not in (None, 443)
            or not re.fullmatch(r"/services/(?:[A-Za-z0-9_-]+/){2}[A-Za-z0-9_-]+", webhook.path)
        ):
            raise ApprovalConfigurationError("Invalid SLACK_APPROVAL_WEBHOOK_URL")
        base = _https_url(self.base_url, "APPROVAL_BASE_URL")
        if base.path not in ("", "/") or not _public_host(base.hostname):
            raise ApprovalConfigurationError("Invalid APPROVAL_BASE_URL")
        if len(self.signing_secret.strip().encode()) < 32:
            raise ApprovalConfigurationError("APPROVAL_SIGNING_SECRET requires at least 32 bytes")
        if type(self.ttl_seconds) is not int or not 1 <= self.ttl_seconds <= 86400:
            raise ApprovalConfigurationError("APPROVAL_LINK_TTL_SECONDS must be 1 to 86400")

    @classmethod
    def from_env(cls) -> "ApprovalLinkSettings":
        try:
            ttl = int(os.environ.get("APPROVAL_LINK_TTL_SECONDS", "900"))
        except ValueError:
            raise ApprovalConfigurationError("Invalid APPROVAL_LINK_TTL_SECONDS") from None
        return cls(
            webhook_url=os.environ.get("SLACK_APPROVAL_WEBHOOK_URL", ""),
            base_url=os.environ.get("APPROVAL_BASE_URL", ""),
            signing_secret=os.environ.get("APPROVAL_SIGNING_SECRET", ""),
            ttl_seconds=ttl,
        )


@dataclass(frozen=True)
class ApprovalClaims:
    thread_id: str
    checkpoint_id: str
    expires_at: int


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _signature(payload: str, signing_secret: str) -> str:
    message = b"voice-mail-approval-v1\x00" + payload.encode("ascii")
    return _b64(hmac.digest(signing_secret.encode(), message, hashlib.sha256))


def _valid_id(value: str) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value.encode()) <= 512


def issue_approval_token(
    thread_id: str, checkpoint_id: str, settings: ApprovalLinkSettings, *, now: int | None = None
) -> str:
    if not _valid_id(thread_id) or not _valid_id(checkpoint_id):
        raise ValueError("Invalid approval identifiers")
    issued_at = int(time.time()) if now is None else now
    claims = [thread_id, checkpoint_id, issued_at + settings.ttl_seconds]
    payload = _b64(json.dumps(claims, ensure_ascii=False, separators=(",", ":")).encode())
    return f"{payload}.{_signature(payload, settings.signing_secret)}"


def verify_approval_token(
    token: str, settings: ApprovalLinkSettings | None = None, *, now: int | None = None
) -> ApprovalClaims:
    secret = settings.signing_secret if settings else os.environ.get("APPROVAL_SIGNING_SECRET", "")
    if len(secret.strip().encode()) < 32:
        raise ApprovalConfigurationError("APPROVAL_SIGNING_SECRET requires at least 32 bytes")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,8500}\.[A-Za-z0-9_-]{43}", token):
        raise InvalidApprovalToken("Invalid approval link")
    payload, signature = token.split(".")
    if not hmac.compare_digest(_signature(payload, secret), signature):
        raise InvalidApprovalToken("Invalid approval link")
    try:
        decoded = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        thread_id, checkpoint_id, expires_at = decoded
        if not isinstance(decoded, list) or not _valid_id(thread_id) or not _valid_id(checkpoint_id):
            raise ValueError
        if type(expires_at) is not int:
            raise ValueError
    except (ValueError, TypeError):
        raise InvalidApprovalToken("Invalid approval link") from None
    current = int(time.time()) if now is None else now
    if current >= expires_at:
        raise ExpiredApprovalToken("Expired approval link")
    return ApprovalClaims(thread_id, checkpoint_id, expires_at)


def build_approval_url(token: str, settings: ApprovalLinkSettings) -> str:
    return settings.base_url.rstrip("/") + APPROVAL_PATH + token


def _post_to_slack(settings: ApprovalLinkSettings, approval_url: str) -> None:
    body = json.dumps({
        "text": f"메일 초안 승인이 필요합니다. <{approval_url}|초안 확인하기>",
        "unfurl_links": False,
        "unfurl_media": False,
    }).encode()
    connection = HTTPSConnection("hooks.slack.com", timeout=8)
    connection.set_debuglevel(0)
    try:
        connection.request(
            "POST", urlsplit(settings.webhook_url).path, body,
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        response = connection.getresponse()
        if response.status == 200 and response.read(32).strip() == b"ok":
            return
    except (OSError, HTTPException):
        pass
    finally:
        connection.close()
    raise ApprovalDeliveryError("Slack approval notification could not be confirmed")


async def send_slack_approval_link(
    thread_id: str, checkpoint_id: str, settings: ApprovalLinkSettings
) -> None:
    token = issue_approval_token(thread_id, checkpoint_id, settings)
    await asyncio.to_thread(_post_to_slack, settings, build_approval_url(token, settings))


def render_approval_page(token: str, draft: str, *, subject: str = "", recipient: str = "") -> str:
    return _TEMPLATES.get_template("approval_link.html").render(
        action=APPROVAL_PATH + token, subject=subject, body=draft, recipient=recipient
    )


class _ApprovalAccessLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if not isinstance(args, tuple):
            return True
        if len(args) == 3 and isinstance(args[2], dict):
            path = args[2].get("path", "")
            return APPROVAL_PATH not in path and not path.startswith("/auth/google/")
        if len(args) == 5 and isinstance(args[2], str):
            path = args[2]
            if path.startswith("/auth/google/"):
                record.args = (*args[:2], path.partition("?")[0], *args[3:])
            elif APPROVAL_PATH in path:
                target = path.split(APPROVAL_PATH, 1)[0] + APPROVAL_PATH + "[redacted]"
                record.args = (*args[:2], target, *args[3:])
        return True


_ACCESS_LOG_FILTER = _ApprovalAccessLogFilter()


def install_approval_log_redaction() -> None:
    logging.getLogger("uvicorn.access").addFilter(_ACCESS_LOG_FILTER)
    logging.getLogger("uvicorn.asgi").addFilter(_ACCESS_LOG_FILTER)
