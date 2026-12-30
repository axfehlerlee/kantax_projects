from dataclasses import dataclass, field
from datetime import datetime, timezone
from marketing.domain.enums import CampaignStatus, MarketingRole

@dataclass(frozen=True)
class SupervisorDecision:
    """마케팅 팀장의 다음 작업자 라우팅 결정 값 객체"""
    next_worker: MarketingRole
    reasoning: str = ""

@dataclass
class MarketingCampaign:
    """성수동 팝업 캠페인 기획 엔티티"""
    thread_id: str
    concept_theme: str
    final_copy_report: str = ""
    history: list[str] = field(default_factory=list)
    status: CampaignStatus = CampaignStatus.PLANNING
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
