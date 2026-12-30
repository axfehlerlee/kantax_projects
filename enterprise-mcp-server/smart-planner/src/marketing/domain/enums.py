from enum import StrEnum

class MarketingRole(StrEnum):
    TREND_RESEARCHER = "trend_researcher"
    COPYWRITER = "copywriter"
    FINISH = "FINISH"

class CampaignStatus(StrEnum):
    PLANNING = "PLANNING"
    COMPLETED = "COMPLETED"
