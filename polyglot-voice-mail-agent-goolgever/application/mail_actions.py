"""메일·일정 상태 전이와 외부 포트 실행 유스케이스."""

from dataclasses import dataclass
from application.ports import MailSender, CalendarWriter
from application.shipping_mail import ShippingMail
from application.activity_journal import ActivityJournal
from domain.activity import Activity
from domain.duplicates import content_fingerprint, require_duplicate_confirmation, DuplicateFound
from domain.errors import MailError, CalendarError
from domain.mail_flow import MailFlow, _schedule, _store_text
from domain.shipping import purpose_labels


@dataclass
class MailActions:
    shipping: ShippingMail
    send_mail: MailSender
    create_event: CalendarWriter
    journal: ActivityJournal | None = None
    calendar_duplicates: object = None

    def activity(self, flow, account, kind):
        fingerprint = (content_fingerprint(flow.contact.email.casefold(), flow.subject, flow.body) if kind == "mail" else "")
        return Activity(account, kind, flow.event_id, flow.subject, flow.contact.email,
                        flow.contact.name, flow.date, flow.time, flow.zone, flow.duration, fingerprint,
                        flow.calendar_id, recipient_key=flow.contact.key)

    def change_recipient(self, flow: MailFlow, *, demo: bool):
        flow.candidates = self.shipping.dashboard_contacts()
        flow.contact = None
        flow.purpose = flow.subject = flow.body = ""
        flow.demo = demo
        flow.advance("recipient")

    def select_recipient(self, flow: MailFlow, key):
        chosen = next((c for c in flow.candidates if c.key == key), None)
        if chosen is None:
            raise ValueError("표시된 주소록에서 수신자를 선택해 주세요.")
        flow.demo = flow.demo or bool(chosen.sample_nationality and not chosen.test_delivery)
        flow.contact = chosen
        flow.advance("purpose")

    def draft(self, flow: MailFlow, fields):
        purpose = fields.get("purpose", "")
        if purpose not in purpose_labels:
            raise ValueError("메일에 사용할 용건을 선택해 주세요.")
        day, clock, zone, duration = _schedule(fields, flow)
        cargo = fields.get("cargo", "").strip()
        if len(cargo) > 300 or any(ord(ch) < 32 for ch in cargo):
            raise ValueError("선적 물품을 한 줄로 300자 안에 입력해 주세요.")
        subject, body = self.shipping.make_draft(flow.contact, purpose, date=day, time=clock,
                                                zone=zone, duration=duration, cargo=cargo)
        flow.date, flow.time, flow.zone, flow.duration = day, clock, zone, duration
        flow.purpose, flow.cargo, flow.subject, flow.body = purpose, cargo, subject, body
        flow.advance("draft")

    def update(self, flow: MailFlow, fields):
        _store_text(flow, fields)
        flow.advance("draft")

    def send(self, flow: MailFlow, *, token, sender_id, sender_email, approved=""):
        if not flow.demo:
            entry = self.activity(flow, sender_email, "mail")
            if self.journal:
                count = self.journal.repository.duplicates(entry)
                if not count:
                    legacy_count = self.journal.repository.legacy_duplicates(entry)
                    if legacy_count and approved != entry.fingerprint:
                        warning = DuplicateFound("mail", entry.fingerprint, legacy_count)
                        warning.details["legacy"] = True
                        raise warning
                require_duplicate_confirmation("mail", entry.fingerprint, count, approved)
            def deliver():
                flow.advance("uncertain")
                return self.send_mail(token, recipient=flow.contact.email, sender=sender_email,
                                      subject=flow.subject, body=flow.body)
            try:
                if self.journal:
                    result = self.journal.perform(self.activity(flow, sender_email, "mail"), deliver)
                    if result.history_pending:
                        flow.history_notice = "메일은 발송됐지만 이력 저장 확인이 필요해요. 다시 보내지 마세요."
                else:
                    deliver()
            except MailError as error:
                if error.code != "uncertain":
                    flow.advance("draft")
                raise
        flow.sent = True
        flow.sender = sender_id
        flow.sender_email = sender_email
        flow.advance("sent")

    def validate_save(self, flow: MailFlow, *, sender_id):
        booking = (sender_id, flow.date, flow.time, flow.zone, flow.duration)
        if flow.calendar_attempt and flow.calendar_attempt != booking:
            raise ValueError("직전 요청과 같은 시각과 계정으로 일정 저장 결과를 확인해 주세요.")
        if not flow.demo and sender_id != flow.sender:
            raise ValueError("메일을 발송한 Google 계정으로 일정을 추가해 주세요.")
        return booking

    def save(self, flow: MailFlow, *, token, sender_id, approved="", calendar_id=""):
        booking = self.validate_save(flow, sender_id=sender_id)
        if not flow.demo:
            if not calendar_id or calendar_id == "primary":
                raise CalendarError("invalid_meeting")
            flow.calendar_id = calendar_id
            if self.calendar_duplicates:
                fingerprint = content_fingerprint(flow.subject, flow.date, flow.time, flow.zone, flow.duration, False)
                count = self.calendar_duplicates(token, intent_id=flow.event_id, topic=flow.subject, zone=flow.zone,
                                                 date=flow.date, time=flow.time, duration=flow.duration, recipient_email=flow.contact.email, invite=False, calendar_id=calendar_id)
                require_duplicate_confirmation("calendar", fingerprint, count, approved)
            try:
                def create():
                    return self.create_event(token, intent_id=flow.event_id, topic=flow.subject, zone=flow.zone,
                                             date=flow.date, time=flow.time, duration=flow.duration,
                                             recipient_email=flow.contact.email, invite=False, calendar_id=calendar_id)
                if self.journal:
                    result = self.journal.perform(self.activity(flow, flow.sender_email, "calendar"),
                                                  lambda: create().event_id, retry_safe=True)
                    if result.history_pending:
                        flow.history_notice = "일정은 저장됐지만 이력 저장 확인이 필요해요."
                else:
                    create()
            except CalendarError as error:
                if error.code in {"unavailable", "conflict"}:
                    flow.calendar_attempt = booking
                raise
        flow.saved = True
        flow.advance("done")
