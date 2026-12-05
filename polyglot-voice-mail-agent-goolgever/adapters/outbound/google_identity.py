"""Google 로그인과 Gmail·Calendar 권한별 단일 프로세스 WSGI 세션."""

from base64 import urlsafe_b64encode
from collections import OrderedDict
from dataclasses import dataclass, field
from hashlib import sha256
from http.cookies import CookieError, SimpleCookie
import os
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit
from wsgiref.simple_server import WSGIRequestHandler

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2.id_token import verify_oauth2_token
import requests


AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
MAIL_SCOPE = "https://www.googleapis.com/auth/gmail.send"
SERVICE_NAMES = {CALENDAR_SCOPE: "Google Calendar", MAIL_SCOPE: "Gmail"}
CALLBACK = "/auth/google/callback"
AUTH_ROUTES = {
    "/auth/google/login": "POST",
    "/auth/google/calendar": "POST",
    "/auth/google/mail": "POST",
    "/auth/google/logout": "POST",
    CALLBACK: "GET",
}
SESSION_TTL = 2 * 60 * 60
FLOW_TTL = 10 * 60
MAX_SESSIONS = 512
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class PrivateRequestHandler(WSGIRequestHandler):
    def log_message(self, format, *args):
        """콜백 코드·요청 URL·헤더의 접근 로그 기록 방지."""


class IdentityError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True, repr=False)
class SessionView:
    owner: str
    csrf: str
    email: str
    calendar_connected: bool
    subject: str
    mail_connected: bool = False

    @property
    def authenticated(self):
        return bool(self.email)


@dataclass(repr=False)
class _Flow:
    scope: str
    return_to: str
    expires: float
    state: str = field(default_factory=token_urlsafe)
    nonce: str = field(default_factory=token_urlsafe)
    verifier: str = field(default_factory=lambda: token_urlsafe(64))
    consumed: bool = False


@dataclass(repr=False)
class _Session:
    expires: float
    owner: str = field(default_factory=token_urlsafe)
    csrf: str = field(default_factory=token_urlsafe)
    subject: str = ""
    email: str = ""
    grants: dict[str, tuple[str, float]] = field(default_factory=dict)
    pending: _Flow | None = None


def owner_email():
    return os.environ.get("VOICE_MAIL_OWNER_EMAIL", "").strip().casefold()


def is_owner(account):
    owner = owner_email()
    return bool(owner and account.authenticated and account.email.casefold() == owner)


def _valid_origin(uri):
    try:
        url = urlsplit(uri)
        if url.port is not None and not 1 <= url.port <= 65535:
            return ""
        if not url.hostname or url.username is not None or url.password is not None:
            return ""
        if url.scheme != "https" and not (url.scheme == "http" and url.hostname in LOOPBACK):
            return ""
        if (url.path != CALLBACK or url.query or url.fragment or
                any(c.isspace() or ord(c) < 32 or c == "\\" for c in uri)):
            return ""
        return f"{url.scheme}://{url.netloc.lower()}"
    except ValueError:
        return ""


def _request_origin(env):
    return f"{env.get('wsgi.url_scheme', 'http')}://{env.get('HTTP_HOST', '').lower()}"


def _matches(value, expected):
    return isinstance(value, str) and value.isascii() and compare_digest(value, expected)


def _fetch_identity(code, flow, client_id, secret, redirect_uri):
    try:
        with requests.Session() as http:
            response = http.post(
                TOKEN_ENDPOINT,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "code_verifier": flow.verifier,
                    "client_id": client_id,
                    "client_secret": secret,
                    "redirect_uri": redirect_uri,
                },
                timeout=10,
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise ValueError
            tokens = response.json()
            if not isinstance(tokens, dict) or not isinstance(tokens.get("id_token"), str):
                raise ValueError
            transport = Request(session=http)

            def fetch_certs(url, method="GET"):
                return transport(url, method=method, timeout=10, allow_redirects=False)

            claims = verify_oauth2_token(tokens["id_token"], fetch_certs, audience=client_id)
    except (requests.RequestException, GoogleAuthError, ValueError, KeyError, TypeError):
        raise IdentityError("400 Bad Request", "Google 인증을 확인할 수 없어요. 다시 연결해 주세요.") from None
    return tokens, claims


class GoogleIdentity:
    def __init__(self, client_id="", client_secret="", redirect_uri=""):
        self._client_id = client_id
        self._secret = client_secret
        self._redirect_uri = redirect_uri
        self.origin = _valid_origin(redirect_uri)
        self.configured = bool(self.origin and client_id and client_secret)
        self._sessions = OrderedDict()
        self._lock = Lock()

    @classmethod
    def from_env(cls):
        return cls(*(os.environ.get(key, "") for key in (
            "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI",
        )))

    def _cookie_options(self, env):
        scheme = env.get("wsgi.url_scheme", "http")
        host = env.get("HTTP_HOST") or env.get("SERVER_NAME", "")
        try:
            address = urlsplit("//" + host)
            port = address.port or (443 if scheme == "https" else 80)
            local_http = scheme == "http" and address.hostname in LOOPBACK
        except ValueError:
            port = 0
            local_http = False
        secure = self.origin.startswith("https://") or not local_http
        prefix = "__Host-" if secure else ""
        return f"{prefix}meeting_session_{port}", secure

    def _cookie_header(self, env, sid, max_age=SESSION_TTL):
        name, secure = self._cookie_options(env)
        value = f"{name}={sid}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax"
        return "Set-Cookie", value + ("; Secure" if secure else "")

    def _existing(self, env, now):
        name, _ = self._cookie_options(env)
        cookies = SimpleCookie()
        try:
            cookies.load(env.get("HTTP_COOKIE", ""))
        except CookieError:
            return "", None
        sid = cookies[name].value if name in cookies else ""
        session = self._sessions.get(sid)
        if session and session.expires <= now:
            del self._sessions[sid]
            session = None
        if session:
            for scope, (_, expires) in list(session.grants.items()):
                if expires <= now:
                    del session.grants[scope]
        return sid, session

    def session(self, env):
        with self._lock:
            now = monotonic()
            sid, session = self._existing(env, now)
            headers = []
            if session is None:
                if len(self._sessions) >= MAX_SESSIONS:
                    self._sessions.popitem(last=False)
                session = _Session(now + SESSION_TTL)
                sid = token_urlsafe(32)
                self._sessions[sid] = session
                headers.append(self._cookie_header(env, sid))
            self._sessions.move_to_end(sid)
            view = SessionView(
                owner=session.owner, csrf=session.csrf, email=session.email, subject=session.subject,
                calendar_connected=CALENDAR_SCOPE in session.grants, mail_connected=MAIL_SCOPE in session.grants,
            )
            return view, headers

    @staticmethod
    def _require_csrf(env, session, csrf):
        origin = env.get("HTTP_ORIGIN")
        if (origin is not None and origin != _request_origin(env)) or session is None or not _matches(csrf, session.csrf):
            raise IdentityError("403 Forbidden", "화면을 새로 열고 다시 시도해 주세요.")

    def _service_token(self, env, csrf, scope):
        with self._lock:
            _, session = self._existing(env, monotonic())
            self._require_csrf(env, session, csrf)
            if not session.subject or scope not in session.grants:
                raise IdentityError("403 Forbidden", f"{SERVICE_NAMES[scope]} 계정을 다시 연결해 주세요.")
            return session.grants[scope][0]

    def calendar_token(self, env, csrf):
        return self._service_token(env, csrf, CALENDAR_SCOPE)

    def mail_token(self, env, csrf):
        return self._service_token(env, csrf, MAIL_SCOPE)

    def _forget_service_token(self, env, token, scope):
        with self._lock:
            _, session = self._existing(env, monotonic())
            if session and scope in session.grants and session.grants[scope][0] == token:
                del session.grants[scope]

    def forget_calendar_token(self, env, token):
        self._forget_service_token(env, token, CALENDAR_SCOPE)

    def forget_mail_token(self, env, token):
        self._forget_service_token(env, token, MAIL_SCOPE)

    def handle(self, env, fields):
        path = env.get("PATH_INFO", "")
        method = env.get("REQUEST_METHOD", "GET")
        if path not in AUTH_ROUTES:
            return "404 Not Found", [], "페이지를 찾을 수 없어요."
        if method != AUTH_ROUTES[path]:
            return "405 Method Not Allowed", [("Allow", AUTH_ROUTES[path])], "요청 방식을 확인해 주세요."
        try:
            if path == "/auth/google/logout":
                with self._lock:
                    sid, session = self._existing(env, monotonic())
                    self._require_csrf(env, session, fields.get("csrf"))
                    del self._sessions[sid]
                return "303 See Other", [("Location", "/"), self._cookie_header(env, "", 0)], ""
            if not self.configured:
                raise IdentityError("503 Service Unavailable", "Google 로그인 설정을 확인해 주세요.")
            if _request_origin(env) != self.origin:
                raise IdentityError("400 Bad Request", "등록된 Google 리디렉션 URI와 같은 주소에서 열어 주세요.")
            if path == CALLBACK:
                return self._finish(env, fields)
            scope = {"/auth/google/calendar": CALENDAR_SCOPE, "/auth/google/mail": MAIL_SCOPE}.get(path, "")
            return self._begin(env, fields, scope)
        except IdentityError as error:
            return error.status, [], error.message

    def _begin(self, env, fields, scope):
        with self._lock:
            now = monotonic()
            _, session = self._existing(env, now)
            self._require_csrf(env, session, fields.get("csrf"))
            if scope == CALENDAR_SCOPE and not session.subject:
                raise IdentityError("403 Forbidden", "Google 계정으로 먼저 로그인해 주세요.")
            return_to = fields.get("return_to")
            if return_to not in {"/", "/mail/compose", "/meeting", "/calendar/review"}:
                return_to = "/"
            if session.subject and not scope:
                return "303 See Other", [("Location", return_to)], ""
            flow = _Flow(scope, return_to, now + FLOW_TTL)
            session.pending = flow
            params = {
                "client_id": self._client_id, "redirect_uri": self._redirect_uri,
                "response_type": "code", "scope": "openid email", "state": flow.state,
                "nonce": flow.nonce, "code_challenge_method": "S256",
                "code_challenge": urlsafe_b64encode(sha256(flow.verifier.encode()).digest()).rstrip(b"=").decode(),
            }
            if not scope:
                params["prompt"] = "select_account"
            if scope:
                params.update({
                    "scope": "openid email " + scope, "prompt": "consent",
                })
                if session.subject:
                    params["login_hint"] = session.subject
        return "303 See Other", [("Location", AUTH_ENDPOINT + "?" + urlencode(params))], ""

    def _finish(self, env, fields):
        with self._lock:
            now = monotonic()
            sid, session = self._existing(env, now)
            flow = session.pending if session else None
            if (flow is None or flow.consumed or flow.expires <= now or
                    not _matches(fields.get("state"), flow.state)):
                raise IdentityError("400 Bad Request", "인증 요청이 만료되었어요. 다시 시작해 주세요.")
            flow.consumed = True
        if fields.get("error") or not fields.get("code"):
            raise IdentityError("400 Bad Request", "Google 연결이 완료되지 않았어요. 이전 화면에서 다시 시도해 주세요.")

        tokens, claims = _fetch_identity(fields["code"], flow, self._client_id, self._secret, self._redirect_uri)
        subject, email = claims.get("sub"), claims.get("email")
        if (not _matches(claims.get("nonce"), flow.nonce) or
                claims.get("azp", self._client_id) != self._client_id or
                not isinstance(subject, str) or not subject or len(subject) > 255 or
                claims.get("email_verified") is not True or not isinstance(email, str) or not email):
            raise IdentityError("400 Bad Request", "Google 계정 정보를 확인할 수 없어요. 다시 로그인해 주세요.")
        owner = owner_email()
        if owner and email.casefold() != owner:
            raise IdentityError("403 Forbidden", "이 대시보드에 등록된 Google 계정으로 로그인해 주세요.")

        with self._lock:
            now = monotonic()
            _, current = self._existing(env, now)
            if current is not session or session.pending is not flow or flow.expires <= now:
                raise IdentityError("400 Bad Request", "인증 요청이 만료되었어요. 다시 시작해 주세요.")
            if flow.scope:
                if session.subject and subject != session.subject:
                    raise IdentityError("403 Forbidden", f"로그인한 Google 계정으로 {SERVICE_NAMES[flow.scope]} 권한을 허용해 주세요.")
                token = tokens.get("access_token")
                scopes = tokens.get("scope")
                lifetime = tokens.get("expires_in")
                if (not isinstance(scopes, str) or flow.scope not in scopes.split() or
                        not isinstance(token, str) or not token or
                        not isinstance(tokens.get("token_type"), str) or tokens["token_type"].lower() != "bearer" or
                        type(lifetime) is not int or lifetime <= 0):
                    raise IdentityError("403 Forbidden", f"{SERVICE_NAMES[flow.scope]} 권한을 확인하고 다시 연결해 주세요.")
                session.grants[flow.scope] = (token, now + min(lifetime, SESSION_TTL))
            session.subject, session.email = subject, email
            session.pending = None
            session.csrf = token_urlsafe()
            session.expires = now + SESSION_TTL
            del self._sessions[sid]
            rotated_sid = token_urlsafe(32)
            self._sessions[rotated_sid] = session
            return "303 See Other", [
                ("Location", flow.return_to), self._cookie_header(env, rotated_sid),
            ], ""
