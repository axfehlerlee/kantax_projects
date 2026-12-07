import logging

from shared.core.config import settings


LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s (%(filename)s:%(lineno)d) - %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

logging.basicConfig(
    level=logging.DEBUG if settings.LOGGING_MODE.lower() == "debug" else logging.INFO,
    format=LOG_FORMAT,
    datefmt=DATE_FORMAT,
)


# 요청 URL과 세션 식별자가 포함된 전송 로그 제한
for transport_logger in ("httpx", "httpx2", "httpcore", "httpcore2", "mcp.client.sse"):
    logging.getLogger(transport_logger).setLevel(logging.WARNING)


def get_logger(name: str | None = None) -> logging.Logger:
    return logging.getLogger(name or settings.LOGGER_NAME)


logger = get_logger()
