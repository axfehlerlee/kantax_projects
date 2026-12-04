"""유스케이스의 포트와 운영 어댑터 연결."""

from application.mail_actions import MailActions
from application.shipping_mail import ShippingMail
from application.transcription import Transcription
from adapters.outbound.file_contacts import _address_book
from adapters.outbound.jinja_mail_templates import render_mail
from adapters.outbound.google_mail import send_google_mail
from adapters.outbound.google_events import create_calendar_event
from adapters.outbound.openai_transcription import transcribe_audio

shipping = ShippingMail(contacts=_address_book, templates=render_mail)
mail_actions = MailActions(shipping=shipping, send_mail=send_google_mail, create_event=create_calendar_event)
transcription = Transcription(transcriber=transcribe_audio)
