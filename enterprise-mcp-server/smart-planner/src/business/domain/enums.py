from enum import StrEnum


class DivisionRole(StrEnum):
    FNB_PRODUCT_TEAM = "fnb_product_team"
    FINISH = "FINISH"


class ProjectStatus(StrEnum):
    PLANNING = "PLANNING"
    LAUNCH_READY = "LAUNCH_READY"
