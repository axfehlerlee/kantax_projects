"""주소록 조회와 언어별 초안 작성 유스케이스."""

import re
from dataclasses import dataclass
from application.ports import ContactRepository, MailTemplateRenderer
from domain.shipping import MailContact, _clean_field, _schedule, interpret_mail_request, purpose_labels


@dataclass
class ShippingMail:
    contacts: ContactRepository
    templates: MailTemplateRenderer

    def dashboard_contacts(self):
        return self.contacts(include_samples=True)

    def meeting_contacts(self, *, demo=False):
        """미팅 편집기의 실제 주소록과 명시적 연습 연락처 조회."""
        return [entry for entry in self.contacts(include_samples=demo) if demo or not entry.sample_nationality or entry.test_delivery]

    def dashboard_example(self):
        try:
            book = self.contacts()
        except ValueError:
            book = []
        if not book:
            return "주소록에 있는 이름과 선적 미팅 용건을 말해 주세요"
        entry = book[0]
        name = next((a for a in (entry.name, *entry.aliases) if re.search(r"[가-힣]", a)), entry.name)
        return f"{name}에게 메일"

    def interpret_mail_request(self, command, *, include_samples=True):
        return interpret_mail_request(command, self.contacts(include_samples=include_samples))

    def contact_candidates(self, command):
        _, matches, explicit = self.interpret_mail_request(command, include_samples=False)
        if not explicit:
            raise ValueError("어떤 메일을 작성할지 확인해 주세요.")
        return matches

    def make_draft(self, contact: MailContact, purpose, *, date="", time="",
                   zone="Asia/Tokyo", duration="30", cargo=""):
        if purpose not in purpose_labels:
            raise ValueError("메일에 넣을 용건을 선택해 주세요.")
        try:
            cargo = _clean_field(cargo, required=False, limit=400)
        except ValueError:
            raise ValueError("추가 선적 물품은 한 줄로 400자 이내로 입력해 주세요.") from None
        slot = _schedule(date, time, zone, duration, contact.country == "JP")
        language = {"KR":"ko", "JP":"ja", "US":"en", "DE":"de", "FR":"fr", "ES":"es"}.get(contact.country, "en")
        return self.templates(contact, purpose, language=language, cargo=cargo, slot=slot)
