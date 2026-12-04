"""확인한 초안 한 건의 Gmail 전송.

https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send
"""

from base64 import urlsafe_b64encode
from email import policy
from email.message import EmailMessage
from email.utils import formatdate
from http.client import HTTPException, HTTPSConnection
import json

from contacts import _is_single_mailbox


_MESSAGES = {
    "invalid": "실제 수신자 주소와 메일 제목·본문을 확인해 주세요.",
    "reconnect": "Gmail 계정을 다시 연결해 주세요.",
    "permission": "Gmail API 사용 설정과 메일 전송 권한을 확인해 주세요.",
    "rejected": "Gmail에서 발송 요청을 거절했어요. 발송 계정과 요청 내용을 확인해 주세요.",
    "uncertain": "Gmail 발송 결과를 확인할 수 없어요. 보낸편지함에서 확인해 주세요.",
}


class MailError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(_MESSAGES[code])


def deliverable_mailbox(address: str) -> bool:
    """실제 전송용 단일 메일 주소와 예약 도메인 검사."""
    if not isinstance(address, str) or not _is_single_mailbox(address):
        return False
    domain = address.rsplit("@", 1)[1].casefold().rstrip(".")
    reserved = {"example", "invalid", "localhost", "test", "example.com", "example.net", "example.org"}
    return "." in domain and not any(domain == d or domain.endswith("." + d) for d in reserved)


def send_google_mail(token: str, *, recipient: str, subject: str, body: str, sender: str = "") -> str:
    """Gmail 승인 응답의 메시지 ID 반환."""
    if (not isinstance(token, str) or not token or not token.isascii()
            or not token.isprintable() or " " in token):
        raise MailError("reconnect")
    if (not deliverable_mailbox(recipient) or (sender and not _is_single_mailbox(sender))
            or not isinstance(subject, str) or not subject.strip()
            or any(ord(c) < 32 or ord(c) == 127 or c in "\u0085\u2028\u2029" for c in subject)
            or not isinstance(body, str) or not body.strip() or "\x00" in body):
        raise MailError("invalid")

    message = EmailMessage(policy=policy.SMTPUTF8)
    if sender:
        message["From"] = sender
    message["Date"] = formatdate(localtime=False, usegmt=True)
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    raw = urlsafe_b64encode(message.as_bytes()).decode("ascii")
    payload = json.dumps({"raw": raw}).encode("ascii")
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}

    connection = HTTPSConnection("gmail.googleapis.com", timeout=10)
    try:
        connection.request("POST", "/gmail/v1/users/me/messages/send?fields=id", payload, headers)
        response = connection.getresponse()
        status = response.status
        if status == 401:
            raise MailError("reconnect")
        if status == 403:
            raise MailError("permission")
        if status == 408 or status >= 500:
            raise MailError("uncertain")
        if not 200 <= status < 300:
            raise MailError("rejected")
        resource = json.loads(response.read(65536))
    except (OSError, HTTPException, ValueError, RecursionError):
        raise MailError("uncertain") from None
    finally:
        connection.close()

    message_id = resource.get("id") if isinstance(resource, dict) else None
    if not isinstance(message_id, str) or not message_id.strip():
        raise MailError("uncertain")
    return message_id
