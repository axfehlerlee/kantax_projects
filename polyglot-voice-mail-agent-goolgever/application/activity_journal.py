"""외부 작업 전 이력 확보와 확인된 성공의 기록."""

from dataclasses import dataclass
from application.ports import ActivityRepository
from domain.activity import Activity, ActivityUnavailable, OperationResult
from domain.errors import MailError, CalendarError


@dataclass
class ActivityJournal:
    repository: ActivityRepository

    def perform(self, entry: Activity, operation, *, retry_safe=False):
        previous = self.repository.reserve(entry)
        if previous.status == "succeeded":
            return OperationResult(previous.provider_id)
        if not previous.claimed and not retry_safe:
            raise MailError("uncertain")
        try:
            provider_id = operation()
        except (MailError, CalendarError) as error:
            uncertain = error.code in {"uncertain", "unavailable", "conflict"}
            try:
                self.repository.finish(entry, "uncertain" if uncertain else "failed")
            except ActivityUnavailable:
                pass
            raise
        if not isinstance(provider_id, str) or not provider_id:
            # 성공 ID가 없는 외부 응답의 완료 이력 생성 방지
            raise ActivityUnavailable("외부 처리 결과를 확인할 수 없어요. 이력과 Google 화면을 확인해 주세요.")
        try:
            self.repository.finish(entry, "succeeded", provider_id)
        except ActivityUnavailable:
            # 외부 성공 후 저장 장애 시 재발송 방지와 미확정 이력 유지
            return OperationResult(provider_id, history_pending=True)
        return OperationResult(provider_id)
