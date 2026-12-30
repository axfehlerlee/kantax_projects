from dataclasses import dataclass, field
from datetime import datetime, timezone
from planner.domain.enums import ApprovalAction, PlanStatus, WeatherCondition

@dataclass(frozen=True)
class ApprovalDecision:
    """인간 심사관의 승인/반려 결정 값 객체"""
    action: ApprovalAction
    comment: str | None = None
    override_budget: float | None = None
    approval_id: str | None = None

@dataclass
class Itinerary:
    """여행 일정 도메인 엔티티"""
    thread_id: str
    city: str
    max_budget: float
    weather: WeatherCondition = WeatherCondition.CLEAR
    status: PlanStatus = PlanStatus.DRAFT
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))