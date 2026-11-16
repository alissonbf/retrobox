"""Regras do design system conferidas no CSS dos componentes e padroes (static/components.css, patterns.css)."""

import re
from pathlib import Path

from retrobox import designtokens as dt

STATIC = Path(dt.__file__).parent / "static"
CSS = "\n".join((STATIC / f).read_text("utf-8") for f in ("components.css", "patterns.css", "layout.css"))
# Unicos seletores de elemento permitidos (base do layout.css): so cor e fonte, nunca layout.
BASE_ELEMENTS = {"html", "body", "a", "a:hover", "a:focus-visible", "code", "img"}
BODY = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)  # sem comentarios
DECLS = re.findall(r"([a-z-]+)\s*:\s*([^;{}]+);", BODY)
PALETTES = set(dt.load()["primitive"]["color"])


def test_no_literal_colors():
    bad = [f"{p}: {v}" for p, v in DECLS if re.search(r"#[0-9a-fA-F]{3,8}\b|\b(rgb|rgba|hsl|hsla)\(", v)]
    assert not bad, f"cor solta no lugar de token semantico: {bad}"


def test_no_primitive_colors():
    pat = re.compile(r"--color-(" + "|".join(map(re.escape, PALETTES)) + r")\b")
    bad = [f"{p}: {v}" for p, v in DECLS if pat.search(v)]
    assert not bad, f"componente usando cor primitiva (use um semantico): {bad}"


def test_spacing_uses_the_scale():
    # ate 3px e tolerado (ajuste fino de borda/selo); acima disso, use --space-*
    bad = []
    for prop, value in DECLS:
        if re.fullmatch(r"(margin|padding|gap)(-[a-z-]+)?", prop):
            for n in re.findall(r"(?<![\w-])(\d+(?:\.\d+)?)px", value):
                if float(n) > 3:
                    bad.append(f"{prop}: {value}")
    assert not bad, f"espaco fora da escala: {bad}"


def test_font_sizes_use_the_scale():
    bad = [f"{p}: {v}" for p, v in DECLS if p == "font-size" and "var(--font-size-" not in v]
    bad += [f"{p}: {v}" for p, v in DECLS if p == "font" and re.search(r"\d+px", v)]
    assert not bad, f"tamanho de fonte fora da escala: {bad}"


def test_only_prefixed_class_selectors():
    selectors = re.findall(r"([^{}]+)\{", re.sub(r"@(media|keyframes)[^{]*\{", "", BODY))
    bad = []
    for group in selectors:
        for sel in group.split(","):
            sel = sel.strip()
            if not sel or re.fullmatch(r"\d+%|from|to", sel) or sel in BASE_ELEMENTS:
                continue
            first = re.split(r"[\s>+~]", sel)[0]
            if not re.match(r"([a-z]+)?\.rb-", first):
                bad.append(sel)
    assert not bad, f"seletor sem classe rb- (estilo vazaria para o resto da pagina): {bad}"


def test_semantic_tokens_used_exist():
    t = dt.load()
    known = {f"--{k}" for th in ("shared", "light") for k in t["semantic"][th]}
    known |= {dt.var_name(p) for p, _ in dt.flatten(t["primitive"]) if p[0] != "color"}
    local = set(re.findall(r"(--[a-z-]+)\s*:", BODY))  # variaveis locais do componente (--btn-bg...)
    used = set(re.findall(r"var\((--[a-z0-9-]+)", BODY))
    missing = used - known - local
    assert not missing, f"token inexistente: {sorted(missing)}"


def test_every_interactive_component_has_focus_style():
    for cls in ("rb-btn", "rb-input", "rb-tag", "rb-tabs__item", "rb-pagination__item", "rb-game", "rb-page-header__back"):
        assert re.search(rf"\.{cls}[^{{]*:focus-visible", BODY), f"{cls} sem estilo de foco"


def test_design_page_shows_components(tmp_path, monkeypatch, card):
    from test_web import _client
    client, _ = _client(tmp_path, monkeypatch, card)
    r = client.get("/design")
    assert r.status_code == 200
    for cls in ("rb-btn--danger", "rb-field__error", "rb-badge--warning", "rb-tag", "rb-alert", "rb-table", "rb-pagination"):
        assert cls in r.text
    assert "/static/components.css" in r.text


def test_base_elements_only_set_color_and_type():
    layout = re.sub(r"/\*.*?\*/", "", (STATIC / "layout.css").read_text("utf-8"), flags=re.S)
    allowed = {"margin", "font", "font-family", "font-size", "color", "background", "text-decoration-color",
               "text-decoration-thickness", "text-underline-offset", "outline", "outline-offset", "overflow-wrap",
               "max-width", "-webkit-text-size-adjust"}
    for sel, body in [(m.group(1).strip(), m.group(2)) for m in re.finditer(r"([^{}]+)\{([^}]*)\}", layout)]:
        if sel in BASE_ELEMENTS:
            props = set(re.findall(r"([a-z-]+)\s*:", body))
            assert props <= allowed, f"{sel} define layout/estilo demais: {props - allowed}"
