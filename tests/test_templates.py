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


def test_works_offline():
    """Nenhuma tela nem CSS carrega recurso de fora (fontes, scripts, estilos): o app funciona sem internet."""
    sources = {p.name: p.read_text("utf-8") for p in TEMPLATES}
    sources |= {p.name: p.read_text("utf-8") for p in (ROOT / "static").glob("*.css")}
    bad = {name: sorted(set(re.findall(r"""(?:href|src)=["'](https?://[^"']+)|url\(["']?(https?://[^)"']+)""", text)))
           for name, text in sources.items()}
    bad = {k: v for k, v in bad.items() if v}
    assert not bad, f"recurso externo (o app precisa funcionar offline): {bad}"


def test_font_files_are_served_with_license(tmp_path, monkeypatch, card):
    from test_web import _client
    client, _ = _client(tmp_path, monkeypatch, card)
    css = client.get("/static/fonts.css").text
    files = re.findall(r'url\("(fonts/[^"]+)"\)', css)
    assert len(files) == 4
    for f in files:
        r = client.get(f"/static/{f}")
        assert r.status_code == 200 and r.content[:4] == b"wOF2", f
    for lic in ("OFL-PressStart2P.txt", "OFL-Silkscreen.txt"):
        assert "SIL OPEN FONT LICENSE" in client.get(f"/static/fonts/{lic}").text


# ---------------------------------------------------------------- navegacao fluida (htmx)
# O htmx (hx-boost) busca a pagina nova e troca so o <body>. Daí tres regras:

def test_htmx_is_local_and_boost_is_on():
    base = (ROOT / "templates" / "base.html").read_text("utf-8")
    assert 'hx-boost="true"' in base and "/static/vendor/htmx-" in base
    vendor = next((ROOT / "static" / "vendor").glob("htmx-*.min.js"))
    assert vendor.read_text("utf-8").startswith("var htmx=")
    assert (ROOT / "static" / "vendor" / "LICENSE-htmx.txt").is_file()


def test_page_styles_live_in_the_body():
    """1. O <head> nao e trocado: estilo ou script de uma pagina no {% block head %} sumiria ao navegar."""
    bad = [p.name for p in TEMPLATES if p.name != "base.html" and "{% block head %}" in p.read_text("utf-8")]
    assert not bad, f"block head numa pagina (nao chega com o htmx): {bad}"


def test_downloads_and_new_tabs_are_not_boosted():
    """2. Download, nova aba e javascript: precisam do navegador, nao do htmx (senao o zip vira o <body>)."""
    special = re.compile(r'\sdownload[\s>]|target="_blank"|javascript:|/backup/download|/saves/file|/media/file')
    bad = []
    for p in TEMPLATES:
        if p.name == "design.html":
            continue
        for tag in re.findall(r"<a\s[^>]*>", p.read_text("utf-8")):
            if special.search(tag) and 'hx-boost="false"' not in tag:
                bad.append(f"{p.name}: {tag[:80]}")
    assert not bad, f"link que precisa de hx-boost=\"false\": {bad}"


def test_page_scripts_can_run_twice():
    """3. Script de pagina roda de novo a cada visita: precisa estar numa IIFE (const repetido quebraria)."""
    bad = []
    for p in TEMPLATES:
        for body in re.findall(r"<script>(.*?)</script>", p.read_text("utf-8"), flags=re.S):
            code = re.sub(r"//[^\n]*", "", body).strip()
            if p.name != "base.html" and not code.startswith("(() =>"):
                bad.append(p.name)
    assert not bad, f"script de pagina fora de IIFE: {bad}"


def test_post_screens_stay_out_of_history(tmp_path, monkeypatch, card):
    """Previa vinda de um POST nao entra no historico (F5/Voltar nela dariam erro 405)."""
    from test_web import _client
    client, _ = _client(tmp_path, monkeypatch, card)
    hx = {"HX-Request": "true", "HX-Boosted": "true"}
    r = client.post("/game/SFC/Old.zip/edit", data={"display": "Outro nome", "stem": "Old"}, headers=hx)
    assert r.status_code == 200 and r.headers.get("HX-Push-Url") == "false"
    assert "HX-Push-Url" not in client.get("/games", headers=hx).headers
    assert "HX-Push-Url" not in client.post("/game/SFC/Old.zip/edit", data={"display": "x", "stem": "Old"}).headers
