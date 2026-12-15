"""Same-origin bridge. Never forward browser headers or arbitrary paths."""
import json
import os
import re
import http.client
from http.server import BaseHTTPRequestHandler


MAX_BODY = 8192
PRIVATE = re.compile(
    r"@|https?://|www\.|(?:\d[ .()+-]*){9}|주민등록|생년월일|연락처|전화번호|"
    r"이메일|자택|거주지|상세주소|성명|이름\s*[:：]|[\x00-\x1f\x7f]"
    r"|[\ud800-\udfff\u200b-\u200f\u202a-\u202e\u2066-\u2069]", re.I
)


def valid_excerpts(rows):
    if type(rows) != list or not 1 <= len(rows) <= 3:
        return False
    seen = set()
    for row in rows:
        if type(row) != dict or set(row) != {"page", "text"}:
            return False
        page, text = row["page"], row["text"]
        if type(page) != int or not 1 <= page <= 20 or type(text) != str:
            return False
        if not 8 <= len(text) <= 180 or text != text.strip() or PRIVATE.search(text):
            return False
        if text in seen:
            return False
        seen.add(text)
    return True


def valid(data):
    if type(data) != dict:
        return False
    if set(data) == {"sample"}:
        return type(data["sample"]) == int and 0 <= data["sample"] < 7
    if set(data) == {"role", "skills", "excerpts", "consent"}:
        if data["consent"] is not True or not valid_excerpts(data["excerpts"]):
            return False
    elif set(data) != {"role", "skills"}:
        return False
    s = data["skills"]
    return (type(data["role"]) == int and data["role"] in range(3)
            and type(s) == list and (1 if "excerpts" not in data else 0) <= len(s) <= 3
            and all(type(i) == int and i in range(3) for i in s)
            and len(set(s)) == len(s))


def token_ok(value):
    return isinstance(value, str) and bool(re.fullmatch("[a-f0-9]{64}", value))


def forward(data, ticket, ip, *, probe=False):
    import hashlib
    import hmac
    import ipaddress
    key = os.environ.get("SHOWCASE_BRIDGE_KEY", "")
    host = os.environ.get("SHOWCASE_WORKER_HOST", "")
    if (os.getenv("SHOWCASE_ENABLED") != "1" or not token_ok(key)
            or not re.fullmatch(r"[a-zA-Z0-9.-]+", host)):
        raise RuntimeError
    address = ipaddress.ip_address(ip)
    network = ipaddress.ip_network((address, 64 if address.version == 6 else 32), strict=False)
    client = hmac.new(key.encode(), str(network).encode(), hashlib.sha256).hexdigest()
    conn = http.client.HTTPSConnection(host, timeout=6)
    try:
        payload = {"probe": 1} if probe else ({"ticket": ticket} if ticket else data)
        conn.request("POST", "/public/status" if ticket or probe else "/public/jobs",
                     json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                     {"Content-Type": "application/json", "Authorization": "Bearer " + key,
                      "X-Client": client})
        res = conn.getresponse()
        if res.status in (404, 429):
            return res.status, {"error": "expired" if res.status == 404 else "limit"}
        if res.status not in (200, 202):
            raise RuntimeError
        return res.status, json.loads(res.read(32768))
    finally:
        conn.close()


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        # An authenticated round trip to the worker without starting a job.
        try:
            code, result = forward({}, None, self.headers.get("x-vercel-forwarded-for", ""), probe=True)
            ready = code == 200 and result == {"ready": True, "roles": 6, "profile": "dual-v1"}
        except Exception:
            ready = False
        self.respond(200 if ready else 503, {"ready": ready})

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY or self.headers.get_content_type() != "application/json":
                raise ValueError
            data = json.loads(self.rfile.read(size))
            ticket = data.get("ticket") if type(data) == dict else None
            if not valid(data) and not (token_ok(ticket) and set(data) == {"ticket"}):
                raise ValueError
        except (ValueError, RecursionError):
            code, result = 400, {"error": "invalid_input"}
        else:
            try:
                code, result = forward(data, ticket, self.headers.get("x-vercel-forwarded-for", ""))
            except Exception:
                code, result = 503, {"error": "unavailable"}
        self.respond(code, result)

    def respond(self, code, result):
        body = json.dumps(result, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
