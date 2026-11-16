"""Etapa 6: as telas usam so o design system. Falha se aparecer estilo solto ou classe sem CSS."""

import re
from pathlib import Path

from retrobox import web

ROOT = Path(web.__file__).parent
TEMPLATES = sorted((ROOT / "templates").glob("*.html"))
CSS = "\n".join(p.read_text("utf-8") for p in (ROOT / "static").glob("*.css"))
DEFINED = set(re.findall(r"\.([a-zA-Z][\w-]*)", re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)))
DOC_ONLY = {"design.html"}  # a pagina de documentacao tem estilos proprios (ds-) e amostras de cor


def _classes(text: str) -> set[str]:
    out = set()
    for attr in re.findall(r'class="([^"]*)"', text):
        attr = re.sub(r"{%.*?%}|{{.*?}}", " ", attr)  # partes montadas pelo Jinja
        out |= {c for c in attr.split() if c and not c.endswith(("-", "_"))}
    return out


def test_no_inline_styles_in_screens():
    bad = [p.name for p in TEMPLATES if p.name not in DOC_ONLY and re.search(r"\sstyle=", p.read_text("utf-8"))]
    assert not bad, f"style= solto nas telas (use um componente ou utilitario de layout): {bad}"


def test_no_style_blocks_in_screens():
    bad = [p.name for p in TEMPLATES if p.name not in DOC_ONLY and "<style" in p.read_text("utf-8")]
    assert not bad, f"<style> nas telas: {bad}"


def test_every_class_in_screens_exists():
    missing = {}
    for p in TEMPLATES:
        if p.name in DOC_ONLY:
            continue
        unknown = _classes(p.read_text("utf-8")) - DEFINED
        if unknown:
            missing[p.name] = sorted(unknown)
    assert not missing, f"classe sem CSS (resto do style.css antigo ou erro de digitacao): {missing}"


def test_screens_only_use_design_system_classes():
    bad = {p.name: sorted(c for c in _classes(p.read_text("utf-8")) if not c.startswith("rb-") and c not in {"is-on"})
           for p in TEMPLATES if p.name not in DOC_ONLY}
    bad = {k: v for k, v in bad.items() if v}
    assert not bad, f"classe fora do design system: {bad}"


def test_old_stylesheet_is_gone():
    assert not (ROOT / "static" / "style.css").exists()
    assert "style.css" not in (ROOT / "templates" / "base.html").read_text("utf-8")
