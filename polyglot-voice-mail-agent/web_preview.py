from pathlib import Path
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from jinja2 import Environment, FileSystemLoader, select_autoescape

from contacts import contacts
from drafts import build_drafts
from meeting_time import meeting_times, seoul, tokyo

templates = Environment(
    loader=FileSystemLoader(Path(__file__).with_name("templates")),
    autoescape=select_autoescape(),
)


def app(environ, start_response):
    if environ.get("PATH_INFO") == "/preview":
        fields = parse_qs(environ.get("QUERY_STRING", ""))
        recipient = fields.get("recipient", [""])[0]
        zone = fields.get("zone", [""])[0]

        by_number = {
            str(number): contact for number, contact in enumerate(contacts, start=1)
        }
        zone_labels = {"Asia/Seoul": "발신지 · 서울", "Asia/Tokyo": "수신지 · 도쿄"}
        base_zone = {seoul.key: seoul, tokyo.key: tokyo}.get(zone)
        contact = by_number.get(recipient)

        times = {}
        drafts = ()
        if contact and base_zone:
            times["발신지 · 서울"] = meeting_times(seoul, base_zone)
            times["수신지 · 도쿄"] = meeting_times(tokyo, base_zone)
            name, _, email = contact
            start, end = times["수신지 · 도쿄"]
            drafts = build_drafts(name, email, "Shipping schedule", start, end)

        page = templates.get_template("preview.html").render(
            contact=contact,
            zone_label=zone_labels.get(zone),
            times=times,
            drafts=drafts,
        )
    else:
        page = templates.get_template("meeting.html").render(contacts=contacts)
    start_response("200 OK", [("Content-Type", "text/html; charset=utf-8")])
    return [page.encode("utf-8")]


if __name__ == "__main__":
    with make_server("127.0.0.1", 8000, app) as server:
        print("브라우저에서 http://127.0.0.1:8000 을 열어주세요.")
        server.serve_forever()
