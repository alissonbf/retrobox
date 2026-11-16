"""Verificacao do cartão: encontra inconsistencias e monta planos de correção."""

from __future__ import annotations

import io
import re
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from .card import CORES_XML, LIST_FILES, Card, Change, Plan, _Texts
from .cover import make_cover
from .lists import csv_fields, csv_line, lst_fields
from .systems import SYSTEMS

MAX_ITEMS = 200  # itens listados por problema na tela


@dataclass
class Issue:
    id: str
    title: str
    desc: str
    level: str                      # error | warn | info
    items: list[str] = field(default_factory=list)
    fix_label: str | None = None    # None = so informativo
    link: str | None = None         # pagina relacionada

    @property
    def count(self) -> int:
        return len(self.items)


# --------------------------------------------------------------------------- leitura

def _csv_rows(card: Card, system: str) -> list[tuple[str, str]]:
    """(primeiro campo, linha crua) de cada linha do filelist.csv."""
    p = card.root / system / "filelist.csv"
    if not p.is_file():
        return []
    out = []
    for ln in p.read_text("utf-8-sig", errors="replace").splitlines():
        f = csv_fields(ln)
        if f and f[0]:
            out.append((f[0], ln))
    return out


def _existing_rels(card: Card) -> set[str]:
    return {g.rel for s in SYSTEMS for g in card.library(s)}


def _lst_rows(card: Card, rel: str) -> list[str]:
    p = card.root / rel
    return p.read_text("utf-8", errors="replace").splitlines() if p.is_file() else []


def _png_info(p: Path) -> tuple[int, int, int] | None:
    """(largura, altura, color type) lendo só o cabeçalho do PNG."""
    try:
        with open(p, "rb") as f:
            h = f.read(26)
    except OSError:
        return None
    if h[:8] != b"\x89PNG\r\n\x1a\n" or len(h) < 26:
        return None
    w, hh = struct.unpack(">II", h[16:24])
    return w, hh, h[25]


def _zip_ok(p: Path, size: int) -> bool:
    """Confere o fim do zip (End Of Central Directory). So abre o zip se houver comentario."""
    try:
        with open(p, "rb") as f:
            f.seek(max(0, size - 22))
            if f.read(4) == b"PK\x05\x06":
                return True
        with zipfile.ZipFile(p):
            return True
    except (zipfile.BadZipFile, OSError):
        return False


def _printable(s: str) -> str:
    return s if s.isprintable() else "(linha corrompida: " + repr(s[:30]) + ")"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _cover_owner(stem: str) -> str:
    m = re.fullmatch(r"(.*)\(\d+\)", stem)
    return m.group(1) if m else stem


# --------------------------------------------------------------------------- verificacoes

def scan(card: Card) -> list[Issue]:
    systems = [s for s in SYSTEMS if (card.root / s).is_dir()]
    rels = _existing_rels(card)
    issues: list[Issue] = []

    # ROMs vazias ou zip ilegivel
    broken = []
    for s in systems:
        for g in card.library(s):
            if g.size == 0:
                broken.append(f"{g.rel} (0 bytes)")
            elif g.filename.lower().endswith(".zip") and not _zip_ok(card.root / g.rel, g.size):
                broken.append(f"{g.rel} (zip corrompido)")
    issues.append(Issue("roms_quebradas", "ROMs vazias ou corrompidas",
                        "Arquivos com 0 bytes ou zip ilegível: o jogo não abre. A correção manda a ROM e a capa para a lixeira e tira o jogo das listas.",
                        "error", broken, "Mover para a lixeira"))

    # ROMs fora do filelist.csv
    unlisted = [g.rel for s in systems for g in card.library(s) if not g.in_list]
    issues.append(Issue("fora_csv", "Jogos fora da lista do sistema",
                        "A ROM existe mas não tem linha no filelist.csv. O menu deve mostrar o nome do arquivo. "
                        "A correção cria a linha usando o nome do arquivo como nome do jogo.",
                        "info", unlisted, "Adicionar as linhas", "/games?f=unlisted"))

    # Linhas do CSV sem ROM e duplicadas
    missing, dups = [], []
    for s in systems:
        seen = set()
        names = {g.filename for g in card.library(s)}
        for first, _ in _csv_rows(card, s):
            if first in seen:
                dups.append(f"{s}/{first}")
            seen.add(first)
            if first not in names:
                missing.append(f"{s}/{first}")
    issues.append(Issue("csv_sem_rom", "Linhas do filelist.csv sem ROM",
                        "O jogo foi apagado, mas a linha continua na lista. Não atrapalha o aparelho; limpar deixa as listas menores.",
                        "info", sorted(set(missing)), "Remover as linhas"))
    issues.append(Issue("csv_duplicadas", "Linhas repetidas no filelist.csv",
                        "O mesmo arquivo aparece mais de uma vez. A correção mantém só a primeira linha.",
                        "warn", dups, "Remover repetidas"))

    # allfiles.lst / favorites / recent / filelist.xml
    for rel, label, level in (("cubegm/allfiles.lst", "Índice geral (allfiles.lst)", "info"),
                              ("cubegm/favorites.lst", "Favoritos", "warn"),
                              ("cubegm/recent.lst", "Recentes", "info")):
        bad, seen = [], set()
        for ln in _lst_rows(card, rel):
            path = lst_fields(ln)[0]
            if not path.isprintable():
                bad.append(_printable(path))
            elif path in seen:
                bad.append(f"{path} (repetida)")
            elif path not in rels:
                folder = path.split("/")[0]
                bad.append(f"{path} (sem ROM{'; pasta ' + folder + ' não existe' if not (card.root / folder).is_dir() else ''})")
            seen.add(path)
        issues.append(Issue(f"lst:{rel}", f"{label}: linhas repetidas ou de jogos inexistentes",
                            f"Linhas de {rel} que apontam para ROMs que não estão no cartão, ou repetidas. "
                            "A correção remove essas linhas (ficam guardadas na lixeira).",
                            level, bad, "Limpar a lista"))
    xml_bad = []
    for path in card._core_map():
        if path not in rels:
            xml_bad.append(path)
    issues.append(Issue("xml_orfas", "Emulador forçado para jogos inexistentes",
                        "Entradas de cores/filelist.xml de jogos que não estão no cartão.",
                        "info", xml_bad, "Remover as entradas"))

    # Capas
    orphan_covers, bad_size, near = [], [], []
    for s in systems:
        stems = {g.stem for g in card.library(s)}
        no_cover = {}
        for g in card.library(s):
            if not g.covers:
                no_cover.setdefault(_norm(g.stem), g)
        img = card.root / s / "images"
        if not img.is_dir():
            continue
        for p in img.iterdir():
            if not p.is_file() or p.suffix.lower() != ".png":
                continue
            if _cover_owner(p.stem) not in stems and p.stem not in stems:
                g = no_cover.get(_norm(p.stem))
                if g:
                    near.append(f"{s}/images/{p.name} => {g.stem}.png")
                    no_cover.pop(_norm(p.stem))
                else:
                    orphan_covers.append(f"{s}/images/{p.name}")
                continue
            info = _png_info(p)
            if info is None:
                bad_size.append(f"{s}/images/{p.name} (não é PNG válido)")
            elif info[:2] != (320, 240) or info[2] not in (2,):
                kind = {6: "com transparência", 3: "paleta", 0: "cinza"}.get(info[2], "")
                bad_size.append(f"{s}/images/{p.name} ({info[0]}x{info[1]}{', ' + kind if kind else ''})")
    issues.append(Issue("capas_nome", "Capas com nome quase igual ao do jogo",
                        "A capa existe, mas o nome difere do arquivo da ROM (pontuacao, espacos ou maiusculas), entao o menu não a encontra. "
                        "A correção renomeia a capa.",
                        "warn", near, "Renomear as capas"))
    issues.append(Issue("capas_orfas", "Capas sem jogo",
                        "Imagens em images/ sem ROM de mesmo nome. A correção manda para a lixeira.",
                        "info", orphan_covers, "Mover para a lixeira"))
    issues.append(Issue("capas_formato", "Capas fora do padrão 320x240",
                        "Capas com outro tamanho ou formato podem aparecer distorcidas. "
                        "A correção converte para PNG 320x240 sem cortar (com faixas pretas); a original vai para o backup.",
                        "info", bad_size, "Converter"))

    nocover = [g.rel for s in systems for g in card.library(s) if not g.covers]
    issues.append(Issue("sem_capa", "Jogos sem capa", "Envie uma capa pela página do jogo.",
                      "info", nocover, None, "/games?f=nocover"))

    from .savefiles import list_saves  # import tardio: savefiles usa card
    orphans = [s.rel for s in list_saves(card) if s.game is None]
    issues.append(Issue("saves_orfaos", "Saves e states sem jogo",
                        "Progresso de jogos que não estão mais no cartão (ou com outro nome). Confira antes de apagar.",
                        "info", orphans, None, "/saves?f=orphan"))

    order = {"error": 0, "warn": 1, "info": 2}
    return sorted(issues, key=lambda i: (i.count == 0, order[i.level]))


# --------------------------------------------------------------------------- correcoes

def plan_fix(card: Card, issue_id: str) -> Plan:
    issue = next((i for i in scan(card) if i.id == issue_id), None)
    plan = Plan()
    if issue is None or not issue.fix_label:
        plan.errors.append("Correção não encontrada.")
        return plan
    if not issue.items:
        plan.errors.append("Nada a corrigir.")
        return plan
    t = _Texts(card.root)
    removed: dict[str, list[str]] = {}

    def keep(rel: str, lines: list[str]) -> None:
        if lines:
            removed.setdefault(rel, []).extend(lines)

    if issue_id == "roms_quebradas":
        for item in issue.items:
            rel = item.rsplit(" (", 1)[0]
            system, filename = rel.split("/", 1)
            g = card.game(system, filename)
            plan.changes.append(Change(rel, "excluir", "ROM para a lixeira", trash=True))
            for c in (g.covers if g else []):
                plan.changes.append(Change(f"{system}/images/{c}", "excluir", "capa para a lixeira", trash=True))
            keep(f"{system}/filelist.csv", t.csv(f"{system}/filelist.csv").remove(
                lambda ln, f=filename: (csv_fields(ln) or [""])[0] == f, "linha removida"))
            for lrel in LIST_FILES:
                keep(lrel, t.lst(lrel).remove(lambda ln, r=rel: ln.startswith(r + "|"), "linha removida"))
            keep(CORES_XML, t.lst(CORES_XML).remove(lambda ln, r=rel: f'name="{r}"' in ln, "entrada removida"))

    elif issue_id == "fora_csv":
        for rel in issue.items:
            system, filename = rel.split("/", 1)
            g = card.game(system, filename)
            name = g.display if g else Path(filename).stem
            t.csv(f"{system}/filelist.csv").append(csv_line([filename, name, name]), "+1 linha")
        for tf in t.files.values():  # resume as notas "+1 linha"
            n = tf.notes.count("+1 linha")
            tf.notes = [f"+{n} linha{'s' if n > 1 else ''}"]

    elif issue_id in ("csv_sem_rom", "csv_duplicadas"):
        for s in {i.split("/", 1)[0] for i in issue.items}:
            names = {g.filename for g in card.library(s)}
            seen: set[str] = set()

            def drop(ln: str, names=names, seen=seen) -> bool:
                first = (csv_fields(ln) or [""])[0]
                if not first:
                    return False
                if issue_id == "csv_sem_rom":
                    return first not in names
                dup = first in seen
                seen.add(first)
                return dup
            keep(f"{s}/filelist.csv", t.csv(f"{s}/filelist.csv").remove(drop, "linhas removidas"))

    elif issue_id.startswith("lst:"):
        rel = issue_id[4:]
        rels = _existing_rels(card)
        seen: set[str] = set()

        def drop_lst(ln: str) -> bool:
            path = lst_fields(ln)[0]
            dup = path in seen
            seen.add(path)
            return dup or path not in rels
        keep(rel, t.lst(rel).remove(drop_lst, "linhas removidas"))

    elif issue_id == "xml_orfas":
        bad = set(issue.items)
        keep(CORES_XML, t.lst(CORES_XML).remove(
            lambda ln: (m := re.search(r'name="([^"]+)"', ln)) is not None and m.group(1) in bad, "entradas removidas"))

    elif issue_id == "capas_nome":
        for item in issue.items:
            src, new = item.split(" => ", 1)
            dst = str(Path(src).parent / new)
            if (card.root / dst).exists():
                plan.warnings.append(f"{dst} já existe; {src} mantida.")
                continue
            plan.changes.append(Change(src, "renomear", f"→ {new}", dst=dst))

    elif issue_id == "capas_orfas":
        for rel in issue.items:
            plan.changes.append(Change(rel, "excluir", "capa para a lixeira", trash=True))

    elif issue_id == "capas_formato":
        for item in issue.items:
            rel = item.rsplit(" (", 1)[0]
            try:
                png = make_cover(card.root / rel, "fit")
            except Exception as e:  # imagem ilegivel
                plan.warnings.append(f"{rel}: não consegui converter ({e})")
                continue
            plan.changes.append(Change(rel, "substituir", "convertida para 320x240", content=png))

    plan.changes += t.changes()
    if any(ch.trash for ch in plan.changes) or removed:
        plan.trash_meta = {"kind": "manutenção", "label": issue.title, "system": "", "lines": removed}
    if not plan.changes:
        plan.errors.append("Nada a corrigir.")
    return plan
