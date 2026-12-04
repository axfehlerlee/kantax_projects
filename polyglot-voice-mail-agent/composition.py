from application.mail_flow import MailFlow
from adapters.outbound.process_audio import process_audio
from adapters.outbound.critique_draft import critique_draft
from adapters.outbound.refine_draft import refine_draft
from adapters.outbound.send_email import send_email
from adapters.workflow import workflow


def build_mail_graph(checkpointer):
    flow = MailFlow(process_audio, critique_draft, refine_draft, send_email)
    return workflow.build_mail_graph(flow, checkpointer)
