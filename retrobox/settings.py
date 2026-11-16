"""cubegm/setting.xml: configuracoes do frontend icube.

O arquivo nao tem elemento raiz (varios elementos soltos no topo), entao nao e
reescrito por uma biblioteca de XML: so os valores alterados sao trocados no texto,
e o resto fica byte a byte igual. Antes de gravar, o resultado e validado
(envolvido num elemento raiz) para garantir que continua legivel.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from .card import Card, Change, Plan

REL = "cubegm/setting.xml"

HOTKEYS = {
    "gamemenuhotkey": "Abrir o menu do jogo",
    "quicksavehotkey": "Salvar estado rápido",
    "quickloadhotkey": "Carregar estado rápido",
    "quicksnaphotkey": "Tirar foto da tela",
    "savestatehotkey": "Menu de save states",
}
# Valores vistos no cartao (funcionam) e combinacoes plausiveis ainda nao testadas.
HOTKEY_CONFIRMED = ["SELECT+START", "FN+A", "FN+B", "FN+START", "DISABLE"]
HOTKEY_UNTESTED = ["FN+X", "FN+Y", "FN+SELECT", "FN+L1", "FN+R1", "SELECT+L1", "SELECT+R1"]
AUTORESTORE = {"00": "Desligado", "01": "Ligado (não testado)"}

LANG_PT = {
    "English": "Inglês", "简体中文": "Chinês simplificado", "繁體中文": "Chinês tradicional", "日本語": "Japonês",
    "한국의": "Coreano", "Русский": "Russo", "Deutsch": "Alemão", "Italiano": "Italiano", "Español": "Espanhol",
    "Protuguês": "Português", "Português": "Português", "Nederlands": "Holandês", "Svenska": "Sueco",
    "Dansk": "Dinamarquês", "Norsk bokmal": "Norueguês", "Polski": "Polonês", "ελληνικά": "Grego",
    "Français": "Francês", "Suomi": "Finlandês", "tiếng việt": "Vietnamita", "Indonesia": "Indonésio",
    "סיברית": "Hebraico", "Türkçe": "Turco", "český": "Tcheco", "Монгол": "Mongol", "اللغة العربية": "Árabe",
}


@dataclass
class Settings:
    language: int
    languages: list[tuple[int, str, str]]  # (indice, nome no arquivo, nome em portugues)
    volume: int
    light: int
    screen: str
    autorestore: str
    hotkeys: dict[str, str] = field(default_factory=dict)

    @property
    def language_name(self) -> str:
        return next((pt for i, _, pt in self.languages if i == self.language), str(self.language))


_CONFIG = re.compile(r"<config\b[^>]*>", re.S)


def _attr(tag: str, name: str) -> str | None:
    m = re.search(rf'\b{name}="([^"]*)"', tag)
    return m.group(1) if m else None


def _elem(text: str, name: str) -> str | None:
    m = re.search(rf"<{name}>(.*?)</{name}>", text, re.S)
    return m.group(1).strip() if m else None


def load(card: Card) -> tuple[Settings | None, str | None]:
    p = card.root / REL
    if not p.is_file():
        return None, "Arquivo cubegm/setting.xml não encontrado."
    text = p.read_bytes().decode("utf-8", errors="surrogateescape")
    cfg = _CONFIG.search(text)
    if not cfg:
        return None, "setting.xml sem a tag <config>; não sei editar este arquivo."
    uis = re.findall(r'<ui\s+name="([^"]*)"', text)
    s = Settings(
        language=int(_attr(cfg.group(0), "language") or 0),
        languages=[(i, n, LANG_PT.get(n, n)) for i, n in enumerate(uis)],
        volume=int(_attr(cfg.group(0), "volume") or 0),
        light=int(_attr(cfg.group(0), "light") or 0),
        screen=_attr(cfg.group(0), "screen") or "0",
        autorestore=_elem(text, "autorestore") or "00",
        hotkeys={k: _elem(text, k) or "DISABLE" for k in HOTKEYS},
    )
    return s, None


def validate_text(text: str) -> str | None:
    body = re.sub(r"^\s*<\?xml[^>]*\?>", "", text)
    try:
        ET.fromstring(f"<root>{body}</root>")
    except ET.ParseError as e:
        return f"o XML ficaria inválido ({e})"
    return None


def plan_save(card: Card, language: int, volume: int, light: int, autorestore: str,
              hotkeys: dict[str, str]) -> Plan:
    plan = Plan()
    cur, err = load(card)
    if err:
        plan.errors.append(err)
        return plan
    text = (card.root / REL).read_bytes().decode("utf-8", errors="surrogateescape")
    notes: list[str] = []

    if not any(i == language for i, _, _ in cur.languages):
        plan.errors.append("Idioma inválido.")
    if not 0 <= volume <= 100 or not 0 <= light <= 100:
        plan.errors.append("Volume e brilho vão de 0 a 100.")
    if light < 10:
        plan.errors.append("Brilho abaixo de 10 deixa a tela quase apagada; use pelo menos 10.")
    if autorestore not in AUTORESTORE and autorestore != cur.autorestore:
        plan.errors.append("Valor inválido para retomar o último jogo.")
    allowed = set(HOTKEY_CONFIRMED + HOTKEY_UNTESTED)
    used: dict[str, str] = {}
    for key, value in hotkeys.items():
        if key not in HOTKEYS:
            continue
        if value not in allowed and value != cur.hotkeys.get(key):
            plan.errors.append(f"Atalho inválido: {value}")
        if value != "DISABLE":
            if value in used:
                plan.errors.append(f"{HOTKEYS[key]} e {HOTKEYS[used[value]]} usam o mesmo atalho ({value}).")
            used[value] = key
        if value in HOTKEY_UNTESTED and value != cur.hotkeys.get(key):
            plan.warnings.append(f"{value} ainda não foi testado neste aparelho; confira se o atalho funciona.")
    if plan.errors:
        return plan

    def set_attr(t: str, name: str, value: int, old: int, label: str) -> str:
        if value == old:
            return t
        notes.append(f"{label}: {old} → {value}")
        return _CONFIG.sub(lambda m: re.sub(rf'(\b{name}=")[^"]*(")', rf"\g<1>{value}\g<2>", m.group(0), count=1),
                           t, count=1)

    if language != cur.language:
        new_name = next(pt for i, _, pt in cur.languages if i == language)
        notes.append(f"idioma: {cur.language_name} → {new_name}")
        text = _CONFIG.sub(lambda m: re.sub(r'(\blanguage=")[^"]*(")', rf"\g<1>{language}\g<2>", m.group(0), count=1),
                           text, count=1)
    text = set_attr(text, "volume", volume, cur.volume, "volume")
    text = set_attr(text, "light", light, cur.light, "brilho")

    def set_elem(t: str, name: str, value: str, old: str, label: str) -> str:
        if value == old:
            return t
        notes.append(f"{label}: {old} → {value}")
        return re.sub(rf"(<{name}>).*?(</{name}>)", lambda m: m.group(1) + value + m.group(2), t, count=1, flags=re.S)

    text = set_elem(text, "autorestore", autorestore, cur.autorestore, "retomar último jogo")
    for key, label in HOTKEYS.items():
        if key in hotkeys and f"<{key}>" in text:
            text = set_elem(text, key, hotkeys[key], cur.hotkeys[key], label.lower())

    if not notes:
        plan.errors.append("Nada mudou.")
        return plan
    problem = validate_text(text)
    if problem:
        plan.errors.append(problem)
        return plan
    plan.changes.append(Change(REL, "editar", "; ".join(notes), content=text.encode("utf-8", errors="surrogateescape")))
    plan.warnings.append("O aparelho também grava volume e brilho quando você muda por lá; o valor salvo por último vale.")
    return plan
