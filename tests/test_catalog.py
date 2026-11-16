"""Cobertura da documentacao viva: tudo o que existe no CSS e nas macros esta documentado,
e tudo o que a documentacao mostra existe de verdade."""

import re
from pathlib import Path

import pytest

from retrobox import web
from retrobox.design import catalog

ROOT = Path(web.__file__).parent
CSS = "\n".join((ROOT / "static" / f).read_text("utf-8") for f in ("components.css", "patterns.css", "layout.css"))
CSS = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
DEFINED = set(re.findall(r"\.(rb-[a-z0-9_-]+)", CSS))
BLOCKS = {c for c in DEFINED if "__" not in c and "--" not in c}
MODIFIERS = {c for c in DEFINED if "--" in c}
RENDERED = web.render_catalog()
ALL_HTML = "\n".join(str(ex["html"]) for group in ("components", "patterns") for item in RENDERED[group] for ex in item["examples"])
USED = set(re.findall(r"\b(rb-[a-z0-9_-]+)", " ".join(re.findall(r'class="([^"]*)"', ALL_HTML))))
# classes de apoio que so aparecem dentro de outro componente (nao sao blocos com pagina propria)
HELPERS = {"rb-num", "rb-nowrap", "rb-actions",
           "rb-topbar", "rb-brand", "rb-main"}  # casca do app: aparece em todas as paginas


def test_every_block_has_an_entry():
    documented = {c for e in catalog.ENTRIES for c in e.classes}
    missing = BLOCKS - documented - HELPERS - {"rb-table-wrap", "rb-game-grid"}
    assert not missing, f"componente sem documentacao no catalogo: {sorted(missing)}"


def test_every_class_and_variant_is_shown():
    missing = (BLOCKS | MODIFIERS) - USED - {"rb-topbar", "rb-brand", "rb-main"}
    assert not missing, f"classe/variante que nenhum exemplo mostra: {sorted(missing)}"


def test_examples_only_use_real_classes():
    unknown = USED - DEFINED
    assert not unknown, f"exemplo usa classe que nao existe no CSS (erro de digitacao?): {sorted(unknown)}"


def test_every_macro_is_documented():
    source = (ROOT / "templates" / "_patterns.html").read_text("utf-8")
    macros = set(re.findall(r"{%-?\s*macro\s+(\w+)", source))
    shown = " ".join(ex.source for e in catalog.ENTRIES for ex in e.examples)
    missing = {m for m in macros if f"p.{m}(" not in shown}
    assert not missing, f"macro sem exemplo: {sorted(missing)}"


def test_entries_are_complete_and_unique():
    ids = [e.id for e in catalog.ENTRIES]
    assert len(ids) == len(set(ids))
    for e in catalog.ENTRIES:
        assert e.use and e.avoid and e.examples and e.summary, e.id
        assert re.fullmatch(r"[a-z0-9-]+", e.id), e.id


def test_principles_match_design_md():
    md = (ROOT.parent / "DESIGN.md").read_text("utf-8")
    for title, _ in catalog.PRINCIPLES:
        assert f"**{title}**" in md, f"principio diferente do DESIGN.md: {title}"


@pytest.mark.parametrize("entry", catalog.ENTRIES, ids=lambda e: e.id)
def test_design_page_has_entry(entry, tmp_path, monkeypatch, card):
    from test_web import _client
    client, _ = _client(tmp_path, monkeypatch, card)
    html = client.get("/design").text
    assert f'id="{entry.id}"' in html and f'href="#{entry.id}"' in html
