"""다국어 이메일 양식 렌더링 어댑터."""

from pathlib import Path
from jinja2 import Environment, FileSystemLoader, StrictUndefined


def render_mail(contact, purpose, *, language, cargo, slot):
    env = Environment(loader=FileSystemLoader(Path(__file__).resolve().parents[2] / "templates" / "email"),
                      undefined=StrictUndefined, autoescape=False)
    context = dict(contact=contact, purpose=purpose, cargo=cargo, slot=slot)
    english = env.get_template("en.j2").make_module(context)
    subject, body = english.subject, english.body().strip()
    if language != "en":
        local = env.get_template(language + ".j2").make_module(context)
        subject += " / " + local.subject
        body += "\n\n" + local.body().strip()
    return subject, body
