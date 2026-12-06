"""메일·일정·음성 외부 작업의 오류 계약."""

from http import HTTPStatus

MAIL_MESSAGES = {
    "invalid": "실제 수신자 주소와 메일 제목·본문을 확인해 주세요.",
    "reconnect": "Gmail 계정을 다시 연결해 주세요.",
    "permission": "Gmail API 사용 설정과 메일 전송 권한을 확인해 주세요.",
    "rejected": "Gmail에서 발송 요청을 거절했어요. 발송 계정과 요청 내용을 확인해 주세요.",
    "uncertain": "Gmail 발송 결과를 확인할 수 없어요. 보낸편지함에서 확인해 주세요.",
}


class MailError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(MAIL_MESSAGES[code])



CALENDAR_MESSAGES = {
    "setup_pending": "전용 캘린더 생성 결과 확인이 필요해요. 중복으로 만들지 않고 멈췄어요.",
    "invalid_meeting": "수신자와 일정 정보를 다시 확인해 주세요.",
    "reconnect": "Google 계정을 다시 연결해 주세요.",
    "permission": "Google Calendar 사용 설정과 일정 작성 권한을 확인해 주세요.",
    "rate_limited": "Google Calendar 사용량 제한으로 요청이 거절됐어요. 잠시 후 다시 시도해 주세요.",
    "unavailable": "일정 등록 결과를 확인할 수 없어요. 잠시 후 같은 일정으로 다시 시도해 주세요.",
    "conflict": "같은 번호의 일정이 확인한 내용과 달라요. Google Calendar에서 확인해 주세요.",
    "rejected": "Google Calendar에서 요청을 처리하지 못했어요. 일정 정보를 확인해 주세요.",
}


class CalendarError(Exception):
    def __init__(self, code: str):
        self.code = code
        self.retryable = code in {"unavailable", "rate_limited"}
        super().__init__(CALENDAR_MESSAGES[code])



class VoiceError(Exception):
    def __init__(self, status: HTTPStatus, message: str):
        super().__init__(message)
        self.status = status
