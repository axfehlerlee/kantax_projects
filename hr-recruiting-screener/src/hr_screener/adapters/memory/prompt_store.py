from hr_screener.application.prompts import TextPrompt


# 메모리 프롬프트 저장소: 단위 테스트·오프라인 검증용
class MemoryPromptStore:
    def __init__(self) -> None:
        self._items: dict[str, list[tuple[TextPrompt, set[str]]]] = {}

    def upsert(
        self,
        name: str,
        template: str,
        labels: tuple[str, ...] = ("production",),
    ) -> TextPrompt:
        versions = self._items.setdefault(name, [])
        prompt = TextPrompt(name=name, version=len(versions) + 1, template=template)
        versions.append((prompt, set(labels)))
        return prompt

    def get(
        self, name: str, label: str = "production", version: int | None = None
    ) -> TextPrompt:
        versions = self._items.get(name) or []
        if version is not None:
            found = next((p for p, _ in versions if p.version == version), None)
        else:
            found = next((p for p, lbls in reversed(versions) if label in lbls), None)
        if found is None:
            raise KeyError(f"프롬프트 없음: {name} (label={label}, version={version})")
        return found
