"""Regras de governanca do design system que dao para conferir por codigo (DESIGN.md, secao 8)."""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).parent
CHANGELOG = HERE / "CHANGELOG.md"
TEMPLATES = HERE.parent / "templates"
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def parse_version(v: str) -> tuple[int, int, int]:
    m = SEMVER.match(v)
    if not m:
        raise ValueError(f"versao fora do formato MAIOR.MENOR.CORRECAO: {v}")
    return tuple(int(x) for x in m.groups())  # type: ignore[return-value]


def changelog_versions(text: str | None = None) -> list[str]:
    """Versoes registradas, na ordem do arquivo (a mais recente primeiro)."""
    text = CHANGELOG.read_text("utf-8") if text is None else text
    return re.findall(r"^## (\d+\.\d+\.\d+)\b", text, flags=re.M)


def deprecated_uses(deprecated: dict[str, str], templates: dict[str, str] | None = None) -> dict[str, list[str]]:
    """{template: [classes descontinuadas usadas]}"""
    if templates is None:
        templates = {p.name: p.read_text("utf-8") for p in TEMPLATES.glob("*.html")}
    out: dict[str, list[str]] = {}
    for name, text in templates.items():
        used = set()
        for attr in re.findall(r'class="([^"]*)"', text):
            used |= set(attr.split())
        hits = sorted(used & set(deprecated))
        if hits:
            out[name] = hits
    return out
