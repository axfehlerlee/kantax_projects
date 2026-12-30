from typing import Protocol, runtime_checkable

@runtime_checkable
class NotificationDomainService(Protocol):
    """외부 알림(Slack 등) 발송 도메인 프로토콜"""
    async def send_approval_request(
        self,
        thread_id: str,
        city: str,
        max_budget: float,
        plan_summary: str,
        approval_id: str,
    ) -> bool: ...