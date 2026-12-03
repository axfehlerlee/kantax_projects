import unittest
from html.parser import HTMLParser
from io import BytesIO
from urllib.parse import urlencode

from web_preview import app


class HiddenFields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        field = dict(attrs)
        if tag == "input" and field.get("type") == "hidden":
            self.values[field["name"]] = field["value"]


def post(path, **values):
    data = urlencode(values).encode()
    statuses = []
    environ = {
        "REQUEST_METHOD": "POST", "PATH_INFO": path,
        "CONTENT_LENGTH": str(len(data)), "wsgi.input": BytesIO(data),
    }
    html = b"".join(app(environ, lambda status, headers: statuses.append(status))).decode()
    if statuses != ["200 OK"]:
        raise AssertionError(statuses)
    return html


def hidden_fields(html):
    parser = HiddenFields()
    parser.feed(html)
    return parser.values


def popup(html):
    if "<dialog" not in html:
        raise AssertionError("확인 팝업 누락")
    return html.split("<dialog", 1)[1].split("</dialog>", 1)[0]


class MeetingFlowTest(unittest.TestCase):
    def test_manual_korean_topic_produces_english_email(self):
        fields = dict(recipient="2", date="2026-12-10", time="15:00", duration="30",
                      zone="Asia/Tokyo", topic="선적미팅")
        review = popup(post("/review", **fields))
        result = post("/preview", **hidden_fields(review), confirm_review="1")
        calendar, mail = result.split('<pre class="group draft">')[1:]
        self.assertIn("<strong>선적미팅</strong>", calendar)
        self.assertIn("<strong>Shipping meeting</strong>", mail)
        self.assertIn("to discuss the shipment?", mail)
        self.assertNotIn("선적", mail.split("</pre>", 1)[0])

    def test_unknown_topic_requires_english_bound_to_reviewed_source(self):
        values = dict(recipient="2", date="2026-12-10", time="15:00", duration="30",
                      zone="Asia/Tokyo", topic="신규 부품 검사")
        question = popup(post("/review", **values))
        self.assertIn("어떤 영문 제목", question)
        fields = dict(hidden_fields(question), email_topic_en="선적 미팅")
        self.assertIn("어떤 영문 제목", popup(post("/review", **fields)))
        fields["email_topic_en"] = "QA for AX-42"
        reviewed = hidden_fields(popup(post("/review", **fields)))
        result = post("/preview", **reviewed, confirm_review="1")
        self.assertIn("to discuss QA for AX-42?", result)
        corrected = dict(reviewed, email_topic_en="Final QA for AX-42")
        self.assertIn("이 내용으로", popup(post("/preview", **corrected, confirm_review="1")))
        corrected["topic"] = "정산 방법"
        question = popup(post("/review", **corrected))
        self.assertIn("어떤 영문 제목", question)
        self.assertNotIn("AX-42", question)

    def test_time_revision_preserves_recipient_and_updates_both_drafts_after_review(self):
        original = {
            "recipient": "2", "date": "2026-12-10", "time": "15:00",
            "duration": "30", "topic": "Shipping schedule", "zone": "Asia/Tokyo",
        }
        initial = post("/review", **original)
        preview = post("/preview", **hidden_fields(popup(initial)), confirm_review="1")
        self.assertIn("To: sato@hoshi.example", preview)
        self.assertIn("15:00 JST", preview)

        state = hidden_fields(preview)
        editor = post("/edit", **state)
        self.assertIn('name="time" type="time" value="15:00"', editor)
        state["time"] = "16:00"
        confirm = popup(post("/review", **state))
        self.assertIn("16:00 KST", confirm)
        self.assertIn("16:30 JST", confirm)
        self.assertNotIn("To: sato@hoshi.example", confirm)

        result = post("/preview", **hidden_fields(confirm), confirm_review="1")
        self.assertIn("To: sato@hoshi.example", result)
        self.assertEqual(result.count("2026-12-10 16:00 JST"), 3)
        self.assertNotIn("15:00 JST", result)

    def test_incomplete_form_prompts_for_contact_zone_then_date(self):
        choose_contact = popup(post("/review", time="16:00", topic="Shipping schedule"))
        self.assertIn("어느 회사", choose_contact)
        self.assertIn("yuki@aoba.example", choose_contact)
        self.assertIn("sato@hoshi.example", choose_contact)
        choose_zone = popup(post("/review", **hidden_fields(choose_contact), recipient="2"))
        self.assertIn("어느 지역", choose_zone)
        choose_date = popup(post("/review", **hidden_fields(choose_zone), zone="Asia/Tokyo"))
        self.assertIn("날짜를 확인", choose_date)
        self.assertNotIn("To: ", choose_date)
        confirm = popup(post("/review", **hidden_fields(choose_date), date="2026-12-10"))
        final = post("/preview", **hidden_fields(confirm), confirm_review="1")
        self.assertIn("To: sato@hoshi.example", final)
        self.assertIn("16:00 JST", final)

    def test_unreviewed_manual_change_returns_updated_confirmation(self):
        values = {
            "recipient": "1", "zone": "Asia/Seoul", "date": "2026-12-31",
            "time": "23:45", "duration": "15", "topic": "Contract review",
        }
        confirmed = post("/preview", **values)
        values.update(hidden_fields(popup(confirmed)))
        values["duration"] = "45"
        reconfirm = post("/preview", **values, confirm_review="1")
        self.assertIn("2027-01-01 00:30 JST", reconfirm)
        self.assertNotIn("To: yuki@aoba.example", reconfirm)
