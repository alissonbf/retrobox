"""Tokens do design system: leitura do tokens.json, geracao do CSS e checagem de contraste.

Fluxo: retrobox/design/tokens.json  --(scripts/build_tokens.py)-->  retrobox/static/tokens.css

- Primitivos viram variaveis com o caminho no nome: color.night.50 -> --color-night-50,
  space.4 -> --space-4, font.size.md -> --font-size-md.
- Semanticos apontam para primitivos com "{caminho}" e viram var(--...):
  "color-action": "{color.magenta.500}" -> --color-action: var(--color-magenta-500).
- O tema claro e o padrao; o escuro vale pelo sistema (prefers-color-scheme) ou por
  data-theme="dark" (no <html> ou em qualquer elemento). data-theme="light" forca o claro.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

SOURCE = Path(__file__).parent / "design" / "tokens.json"
OUTPUT = Path(__file__).parent / "static" / "tokens.css"
_REF = re.compile(r"\{([a-z0-9.-]+)\}")


def load(path: Path = SOURCE) -> dict:
    return json.loads(path.read_text("utf-8"))


def flatten(tree: dict, prefix: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], str]]:
    """{'color': {'night': {'50': '#..'}}} -> [(('color','night','50'), '#..')]"""
    out = []
    for key, value in tree.items():
        if key.startswith("$"):
            continue
        path = prefix + (key,)
        if isinstance(value, dict):
            out += flatten(value, path)
        else:
            out.append((path, value))
    return out


def var_name(path: tuple[str, ...]) -> str:
    return "--" + "-".join(path)


def primitives(tokens: dict) -> dict[str, str]:
    """caminho com pontos -> valor bruto."""
    return {".".join(p): v for p, v in flatten(tokens["primitive"])}


def to_css_value(value: str) -> str:
    return _REF.sub(lambda m: f"var({var_name(tuple(m.group(1).split('.')))})", value)


def resolve(value: str, prims: dict[str, str]) -> str:
    """Valor final (ex.: hex) de um token semantico, seguindo as referencias."""
    def sub(m):
        key = m.group(1)
        if key not in prims:
            raise KeyError(f"token primitivo inexistente: {key}")
        return prims[key]
    return _REF.sub(sub, value)


def build_css(tokens: dict | None = None) -> str:
    t = tokens or load()
    prims = primitives(t)
    for theme in ("light", "dark"):
        for name, value in t["semantic"][theme].items():
            resolve(value, prims)  # falha cedo se uma referencia nao existir
    lines = ["/* GERADO por scripts/build_tokens.py a partir de retrobox/design/tokens.json. Nao edite a mao. */", ""]

    lines.append("/* ---------- primitivos: o que existe ---------- */")
    lines.append(":root {")
    for path, value in flatten(t["primitive"]):
        lines.append(f"  {var_name(path)}: {value};")
    lines.append("}")
    lines.append("")

    def block(selector: str, items: dict[str, str], indent: str = "") -> None:
        lines.append(f"{indent}{selector} {{")
        for name, value in items.items():
            lines.append(f"{indent}  --{name}: {to_css_value(value)};")
        lines.append(f"{indent}}}")

    # Os semanticos "shared" (frame, focus-ring...) usam cores do tema, entao sao repetidos em
    # cada bloco de tema: uma variavel com var() e resolvida no elemento onde e declarada.
    shared = t["semantic"]["shared"]
    lines.append("/* ---------- semanticos: para que serve ---------- */")
    lines.append("/* tema claro (padrao); [data-theme] vale em qualquer elemento, nao so no <html> */")
    block(':root, [data-theme="light"]', {**shared, **t["semantic"]["light"], "color-scheme": "light"})
    lines.append("")
    lines.append("/* tema escuro: pelo sistema, a menos que o usuario force o claro */")
    lines.append("@media (prefers-color-scheme: dark) {")
    block(':root:not([data-theme="light"])', {**shared, **t["semantic"]["dark"], "color-scheme": "dark"}, "  ")
    lines.append("}")
    lines.append("/* tema escuro forcado (na pagina toda ou num trecho) */")
    block('[data-theme="dark"]', {**shared, **t["semantic"]["dark"], "color-scheme": "dark"})
    lines.append("")
    css = "\n".join(lines) + "\n"
    # color-scheme nao e variavel: corrige a linha gerada
    return css.replace("--color-scheme:", "color-scheme:")


# --------------------------------------------------------------------------- contraste (WCAG 2.x)

def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def ch(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_ratio(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def theme_colors(tokens: dict, theme: str) -> dict[str, str]:
    prims = primitives(tokens)
    return {k: resolve(v, prims) for k, v in tokens["semantic"][theme].items() if k.startswith("color-")}


def contrast_report(tokens: dict | None = None) -> list[dict]:
    t = tokens or load()
    out = []
    for theme in ("light", "dark"):
        colors = theme_colors(t, theme)
        for fg, bg, minimum in t["contrast"]["pairs"]:
            ratio = contrast_ratio(colors[fg], colors[bg])
            out.append({"theme": theme, "fg": fg, "bg": bg, "fg_hex": colors[fg], "bg_hex": colors[bg],
                        "ratio": round(ratio, 2), "min": minimum, "ok": ratio >= minimum})
    return out
