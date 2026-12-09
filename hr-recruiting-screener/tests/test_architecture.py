import ast
import sys
from pathlib import Path

import pytest

from hr_screener.adapters.memory.prompt_store import MemoryPromptStore
from hr_screener.application.prompts import TextPrompt
from hr_screener.infrastructure.clients.langfuse_prompt_store import LangfusePromptStore

SRC_ROOT = Path(__file__).parent.parent / "src" / "hr_screener"
LAYERS = ("domain", "application", "adapters", "infrastructure")
ALLOWED_INTERNAL = {
    "domain": {"domain"},
    "application": {"domain", "application"},
    "adapters": {"domain", "application", "adapters"},
    "infrastructure": {"domain", "application", "adapters", "infrastructure"},
}
STDLIB = set(sys.stdlib_module_names)


def _imported_modules(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
    return found


def test_only_four_clean_architecture_layers_exist_at_package_root():
    entries = {
        p.name
        for p in SRC_ROOT.iterdir()
        if p.name not in ("__init__.py", "__pycache__")
    }
    assert entries == set(LAYERS)


def test_dependency_direction_strictly_points_inward():
    violations = []
    for layer in LAYERS:
        for path in sorted((SRC_ROOT / layer).rglob("*.py")):
            for mod in _imported_modules(path):
                parts = mod.split(".")
                if parts[0] == "hr_screener":
                    target_layer = parts[1] if len(parts) > 1 else ""
                    if target_layer not in ALLOWED_INTERNAL[layer]:
                        violations.append(f"{path.relative_to(SRC_ROOT)} -> {mod}")
                elif layer in ("domain", "application") and parts[0] not in STDLIB:
                    violations.append(
                        f"{path.relative_to(SRC_ROOT)} -> external({mod})"
                    )
    assert violations == []


def test_memory_prompt_store_versions_labels_and_compile():
    store = MemoryPromptStore()
    v1 = store.upsert("hr-screener/backend/tech-opinion", 'v1 {{role}} {"ok": true}')
    v2 = store.upsert(
        "hr-screener/backend/tech-opinion", 'v2 {{role}} {"ok": true}', ("staging",)
    )
    assert (v1.version, v2.version) == (1, 2)
    assert store.get("hr-screener/backend/tech-opinion", label="production") == v1
    assert store.get("hr-screener/backend/tech-opinion", label="staging") == v2
    assert store.get("hr-screener/backend/tech-opinion", version=1) == v1
    assert v1.compile(role="실무") == 'v1 실무 {"ok": true}'

    with pytest.raises(KeyError):
        v1.compile()
    with pytest.raises(KeyError):
        store.get("hr-screener/backend/missing")


def test_langfuse_prompt_store_delegates_to_client():
    calls = []

    class FakeLangfuse:
        def get_prompt(self, name, **kwargs):
            calls.append(("get", name, kwargs))
            return TextPrompt(
                name=name, version=kwargs.get("version") or 3, template="hi {{x}}"
            )

        def create_prompt(self, **kwargs):
            calls.append(("create", kwargs))
            return TextPrompt(name=kwargs["name"], version=4, template=kwargs["prompt"])

    store = LangfusePromptStore(FakeLangfuse())
    p1 = store.get("p", label="production")
    p2 = store.get("p", version=2)
    p3 = store.upsert("p", "body {{x}}", ("production",))

    assert p1.compile(x="A") == "hi A"
    assert p2.version == 2
    assert p3.version == 4
    assert calls[0] == ("get", "p", {"label": "production"})
    assert calls[1] == ("get", "p", {"version": 2})
    assert calls[2][0] == "create"
