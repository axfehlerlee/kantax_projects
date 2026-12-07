from enum import StrEnum

class WeatherCondition(StrEnum):
    CLEAR = "CLEAR"
    RAIN = "RAIN"

class PlanStatus(StrEnum):
    DRAFT = "DRAFT"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"
    ROLLED_BACK = "ROLLED_BACK"

class ApprovalAction(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    MODIFY = "MODIFY"
