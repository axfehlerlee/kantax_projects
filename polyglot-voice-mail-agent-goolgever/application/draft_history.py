"""초안 체크포인트의 저장·선택·복원 유스케이스."""

from dataclasses import dataclass
from secrets import token_urlsafe
from application.ports import DraftCheckpoints
from domain.draft_history import CheckpointConflict, restore_command
from domain.mail_flow import MailFlow, _schedule


@dataclass
class DraftHistory:
    store: DraftCheckpoints

    def record(self, owner, flow):
        if not flow.contact or flow.sent:
            return
        mode_changed = flow.checkpoint_demo is not None and flow.checkpoint_demo != flow.demo
        if flow.checkpoint_owner != owner or mode_changed:
            if mode_changed:
                flow.event_id = token_urlsafe(24)
            flow.checkpoint_thread = flow.checkpoint_head = ""
            flow.checkpoint_owner = owner
            flow.checkpoint_demo = flow.demo
        payload = {"subject": flow.subject, "body": flow.body,
                   "recipient_key": flow.contact.key, "recipient_name": flow.contact.name,
                   "task_id": flow.event_id, "purpose": flow.purpose, "date": flow.date,
                   "time": flow.time, "zone": flow.zone, "duration": flow.duration, "cargo": flow.cargo, "demo": flow.demo}
        flow.checkpoint_thread, flow.checkpoint_head = self.store.record(
            owner, flow.event_id, payload, flow.checkpoint_head, demo=flow.demo)

    def history(self, owner, flow=None, thread="", *, demo=False):
        return self.store.history(owner, thread or (flow.checkpoint_thread if flow else ""), demo=demo or bool(flow and flow.demo))

    def restore(self, owner, flow, checkpoint, expected_head, changes=None):
        if not flow or flow.stage != "draft" or flow.sent or flow.duplicate:
            raise CheckpointConflict("발송 전 초안에서만 복원할 수 있어요. 보낸 메일과 일정은 유지돼요.")
        payload, head = self.store.restore(owner, flow.checkpoint_thread, checkpoint, expected_head,
                                          flow.contact.key, changes or {}, demo=flow.demo)
        flow.subject, flow.body = payload["subject"], payload["body"]
        flow.date, flow.time, flow.zone, flow.duration = _schedule(payload, flow)
        flow.purpose, flow.cargo = payload.get("purpose", flow.purpose), payload.get("cargo", flow.cargo)
        flow.checkpoint_head = head
        flow.advance("draft")
        flow.history_notice = "이전 초안을 복원했어요. 내용을 다시 확인하고 보내기를 승인해 주세요."

    def command(self, owner, flow, text, expected_head):
        command = restore_command(text)
        view = self.history(owner, flow)
        rows = [row for row in view["history"] if row["next"] == [command["node"]]
                and row["state"].get("recipient_key") == flow.contact.key]
        if command["revision"] is not None:
            rows = [row for row in rows if row["state"].get("revision") == command["revision"]]
        elif command["previous"]:
            current = view["latest"]["state"].get("revision", 0)
            rows = [row for row in rows if row["state"].get("revision", 0) < current]
        if not rows:
            raise ValueError("해당 저장 지점이 없어요. 초안 변경 이력에서 복원할 지점을 선택해 주세요.")
        self.restore(owner, flow, rows[0]["checkpoint_id"], expected_head, command["changes"])

    def approve(self, owner, flow):
        self.record(owner, flow)
        flow.checkpoint_head = self.store.approve(owner, flow.checkpoint_thread, flow.checkpoint_head, demo=flow.demo)

    def close(self, owner, flow):
        self.store.close(owner, flow.checkpoint_thread, demo=flow.demo)

    def reopen(self, owner, thread, expected_head, book, *, demo):
        values = self.store.reopen(owner, thread, expected_head, demo=demo)
        contact = next((entry for entry in book if entry.key == values.get("recipient_key")), None)
        if not contact:
            raise CheckpointConflict("원래 수신자를 현재 주소록에서 확인할 수 없어요. 새 메일에서 수신자를 다시 선택해 주세요.")
        flow = MailFlow(candidates=book, demo=demo or bool(values.get("demo")), contact=contact,
                        stage="draft", event_id=values["task_id"], subject=values["subject"], body=values["body"],
                        purpose=values.get("purpose", "time"), cargo=values.get("cargo", ""),
                        checkpoint_thread=thread, checkpoint_head=expected_head, checkpoint_owner=owner,
                        checkpoint_demo=demo or bool(values.get("demo")))
        flow.date, flow.time, flow.zone, flow.duration = _schedule(values, flow)
        flow.history_notice = "저장된 초안을 다시 열었어요. 수신자와 내용을 확인하고 보내기를 승인해 주세요."
        return flow
