from dataclasses import dataclass, field
from datetime import datetime, timezone
from business.domain.enums import ProjectStatus


@dataclass
class PopupBusinessProject:
    """성수 팝업 신사업 프로젝트 엔티티"""
    project_id: str
    project_vision: str
    approved_product_spec: str = ""
    status: ProjectStatus = ProjectStatus.PLANNING
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
