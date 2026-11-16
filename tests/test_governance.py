"""Governanca (DESIGN.md, secao 8): versao, registro de mudancas e descontinuacao."""

import re
from pathlib import Path

import pytest

from retrobox.design import catalog, governance as gov

STATIC = Path(gov.HERE.parent) / "static"
CSS = "\n".join(p.read_text("utf-8") for p in STATIC.glob("*.css"))


def test_version_matches_changelog():
    versions = gov.changelog_versions()
    assert versions, "CHANGELOG.md sem versoes"
    assert versions[0] == catalog.VERSION, \
        f"VERSION ({catalog.VERSION}) diferente da versao mais recente do CHANGELOG ({versions[0]}): registre a mudanca"


def test_changelog_is_newest_first_and_unique():
    parsed = [gov.parse_version(v) for v in gov.changelog_versions()]
    assert parsed == sorted(parsed, reverse=True) and len(set(parsed)) == len(parsed)


def test_changelog_entries_use_the_categories():
    text = gov.CHANGELOG.read_text("utf-8")
    items = re.findall(r"^- (\w+):", text, flags=re.M)
    assert items and set(items) <= {"Adicionado", "Mudado", "Descontinuado", "Removido", "Corrigido"}


def test_version_format():
    with pytest.raises(ValueError):
        gov.parse_version("1.0")
    assert gov.parse_version("2.10.3") == (2, 10, 3)


def test_deprecated_classes_still_exist_and_have_replacement():
    for cls, instead in catalog.DEPRECATED.items():
        assert re.search(rf"\.{re.escape(cls)}\b", CSS), f"{cls} descontinuada mas ja saiu do CSS: remova de DEPRECATED"
        assert instead.strip(), f"{cls} sem indicacao do que usar no lugar"


def test_no_screen_uses_deprecated_classes():
    uses = gov.deprecated_uses(catalog.DEPRECATED)
    assert not uses, f"telas usando classes descontinuadas (migre): {uses} — substitutos: {catalog.DEPRECATED}"


def test_deprecation_check_finds_uses():
    # o mecanismo funciona mesmo com DEPRECATED vazio hoje
    fake = {"a.html": '<div class="rb-card rb-velho">', "b.html": '<p class="rb-text-muted">'}
    assert gov.deprecated_uses({"rb-velho": "use rb-novo"}, fake) == {"a.html": ["rb-velho"]}
