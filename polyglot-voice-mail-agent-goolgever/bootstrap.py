"""유스케이스의 포트와 운영 어댑터 연결."""

from application.mail_actions import MailActions
from application.shipping_mail import ShippingMail
from application.transcription import Transcription
from application.activity_journal import ActivityJournal
from application.calendar_view import CalendarView
from adapters.outbound.file_contacts import _address_book
from adapters.outbound.jinja_mail_templates import render_mail
from adapters.outbound.google_mail import send_google_mail
from adapters.outbound.google_events import create_calendar_event, list_calendar_events, count_duplicate_events
from adapters.outbound.openai_transcription import transcribe_audio
from adapters.outbound.sql_activity import SqlActivityRepository
from adapters.outbound.sql_calendars import SqlCalendarBindings
from application.voice_calendar import VoiceCalendar
from adapters.outbound.google_events import create_voice_calendar
from adapters.outbound.dashboard_checkpoints import DashboardCheckpoints
from application.draft_history import DraftHistory

shipping = ShippingMail(contacts=_address_book, templates=render_mail)
activity_repository = SqlActivityRepository()
activity_journal = ActivityJournal(activity_repository)
draft_history = DraftHistory(DashboardCheckpoints(activity_repository))
voice_calendar = VoiceCalendar(SqlCalendarBindings(activity_repository), create_voice_calendar)
mail_actions = MailActions(shipping=shipping, send_mail=send_google_mail, create_event=create_calendar_event, journal=activity_journal, calendar_duplicates=count_duplicate_events)
transcription = Transcription(transcriber=transcribe_audio)
calendar_view = CalendarView(reader=list_calendar_events)
