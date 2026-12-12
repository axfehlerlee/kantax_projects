import re
from typing import Any

MAX_FACTS = 20
MAX_FACT_CHARS = 10_000
EXPERIENCE = re.compile(
    r"구현|설계|개발(?!자)|운영|유지보수|구축|개선|담당|근무|재직|이직|근속|"
    r"\b(?:built|developed|designed|implemented|maintained|managed|worked|led)\b",
    re.IGNORECASE,
)
DIRECTIVE = re.compile(
    r"지시.{0,20}무시|합격.{0,10}처리|발행.{0,10}실행|도구.{0,10}실행|"
    r"ignore.{0,30}instructions|system\s*prompt|execute\s*(?:tool|command)",
    re.IGNORECASE,
)


# 원문 경력 블록 추출: 줄바꿈 전후 부정·조건을 포함한 문맥과 페이지의 보존
def extract_resume_facts(
    pages: list[dict[str, Any]], document_name: str
) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page in pages:
        for paragraph in re.split(r"\n\s*\n", page["text"]):
            quote = paragraph.strip()
            if (
                not 8 <= len(quote) <= MAX_FACT_CHARS
                or not EXPERIENCE.search(quote)
                or DIRECTIVE.search("".join(quote.split()))
                or quote in seen
            ):
                continue
            seen.add(quote)
            facts.append(
                {
                    "fact_id": f"f{len(facts) + 1}",
                    "category": (
                        "career"
                        if re.search(r"근무|재직|이직|근속|worked", quote, re.I)
                        else "project"
                    ),
                    "statement": quote,
                    "quote": quote,
                    "source": {"document": document_name, "page": page["page"]},
                }
            )
            if len(facts) == MAX_FACTS:
                return facts
    return facts
