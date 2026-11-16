"""Saves e save states do cartao.

Layout encontrado no cartao:
- cubegm/saves/<stem>.<ext>            (pasta unica para todos os sistemas: .sav, .flash, .nv ...)
- cubegm/saves/<SIS>/<stem>.<ext>      (ex.: saves/MD, saves/MAME)
- cubegm/saves/cfg/<romset>.cfg        (arcade)
- cubegm/saves/mame2000/<tipo>/...     (arcade: hi, cfg, nvram, memcard, snap)
- cubegm/states/<SIS>/<stem>.svN | .psN
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .card import Card, Change, Game, Plan, sanitize_stem
from .systems import SYSTEMS

SAVES = "cubegm/saves"
STATES = "cubegm/states"


@dataclass
class SaveFile:
    rel: str
    kind: str             # "save" | "state"
    system: str | None    # sistema deduzido pela pasta (None = pasta unica)
    size: int
    mtime: float
    game: Game | None

    @property
    def name(self) -> str:
        return Path(self.rel).name

    @property
    def date(self) -> str:
        return datetime.fromtimestamp(self.mtime).strftime("%d/%m/%Y %H:%M")


def _candidates(name: str) -> list[str]:
    """'X.1.sav' -> ['X.1', 'X']: nomes de ROM possiveis (o stem pode ter pontos)."""
    out = []
    stem = name
    while "." in stem:
        stem = stem.rsplit(".", 1)[0]
        out.append(stem)
    return out


def _folder_system(parts: tuple[str, ...]) -> str | None:
    """Sistema a partir do caminho dentro de saves/ ou states/."""
    if not parts:
        return None
    if parts[0] in SYSTEMS:
        return parts[0]
    if parts[0] in ("cfg", "mame2000"):
        return "MAME"
    return None


def list_saves(card: Card) -> list[SaveFile]:
    index: dict[str, dict[str, Game]] = {s: {g.stem: g for g in card.library(s)} for s in SYSTEMS}
    out: list[SaveFile] = []
    for base, kind in ((SAVES, "save"), (STATES, "state")):
        root = card.root / base
        if not root.is_dir():
            continue
        for p in root.rglob("*"):
            if not p.is_file() or p.name.startswith("."):
                continue
            parts = p.relative_to(root).parts[:-1]
            system = _folder_system(parts)
            game = None
            for stem in _candidates(p.name):
                if system:
                    game = index.get(system, {}).get(stem)
                else:
                    game = next((index[s][stem] for s in SYSTEMS if stem in index[s]), None)
                if game:
                    break
            st = p.stat()
            out.append(SaveFile(str(p.relative_to(card.root)), kind, system, st.st_size, st.st_mtime, game))
    out.sort(key=lambda s: (s.game is None, (s.game.display.lower() if s.game else s.name.lower()), s.rel))
    return out


def is_save_path(rel: str) -> bool:
    return (rel.startswith(SAVES + "/") or rel.startswith(STATES + "/")) and ".." not in Path(rel).parts


def plan_delete_saves(card: Card, rels: list[str]) -> Plan:
    plan = Plan()
    for rel in rels:
        if not is_save_path(rel) or not (card.root / rel).is_file():
            plan.errors.append(f"Arquivo inválido: {rel}")
            continue
        plan.changes.append(Change(rel, "excluir", "para a lixeira", trash=True))
    label = Path(rels[0]).name if len(rels) == 1 else f"{len(rels)} saves/states"
    plan.trash_meta = {"kind": "save", "label": label, "system": ""}
    if not plan.changes and not plan.errors:
        plan.errors.append("Nenhum arquivo selecionado.")
    return plan


STATE_EXT = (".sv", ".ps")


def plan_upload_save(card: Card, game: Game, upload_name: str, data: bytes, slot: str = "") -> Plan:
    """Coloca um save/state enviado no lugar certo, com o nome da ROM.

    - .svN/.psN       -> states/<SIS>/<stem>.svN
    - .srm (RetroArch) -> saves/<stem>.sav  (mesmo conteudo de SRAM)
    - outros (.sav, .flash, .eep, .nv...) -> saves/<stem>.<ext>
    """
    plan = Plan()
    ext = Path(upload_name).suffix.lower()
    if not ext or len(ext) > 8 or sanitize_stem(ext) != ext:
        plan.errors.append("Extensão do arquivo inválida.")
        return plan
    if not data:
        plan.errors.append("Arquivo vazio.")
        return plan
    if ext.startswith(STATE_EXT) and ext[3:].isdigit():
        rel = f"{STATES}/{game.system}/{game.stem}{ext}"
        desc = f"save state (slot {ext[3:]})"
        plan.warnings.append("States só funcionam se vierem do mesmo emulador e versão do aparelho.")
    else:
        if ext == ".srm":
            ext = ".sav"
            plan.warnings.append("Arquivo .srm (RetroArch) salvo como .sav; costuma ser compatível, mas teste no aparelho.")
        folder = f"{SAVES}/{game.system}" if (card.root / SAVES / game.system).is_dir() and game.system in ("MD", "MAME") else SAVES
        rel = f"{folder}/{game.stem}{ext}"
        desc = "save"
        others = card.stem_elsewhere(game.system, game.stem)
        if folder == SAVES and others:
            plan.warnings.append(f"{', '.join(others)} tem jogo com o mesmo nome e vai usar o mesmo save.")
    exists = (card.root / rel).exists()
    plan.changes.append(Change(rel, "substituir" if exists else "criar", desc, content=data))
    if exists:
        plan.warnings.append("O arquivo atual será substituido (uma cópia vai para o backup).")
    return plan
