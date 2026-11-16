"""Backup do que nao da para baixar de novo: saves, states, listas e configuracao.

Restaurar so grava caminhos dessa mesma lista (nunca ROMs ou binarios do sistema).
"""

from __future__ import annotations

import json
import re
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from .card import CORES_XML, LIST_FILES, Card, Change, Plan
from .systems import SYSTEMS

MANIFEST = "retrobox-backup.json"
SETTINGS = "cubegm/setting.xml"
_CSV = re.compile(r"(" + "|".join(SYSTEMS) + r")/filelist\.csv")


def included(rel: str) -> bool:
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or not rel:
        return False
    return (rel.startswith("cubegm/saves/") or rel.startswith("cubegm/states/")
            or rel in LIST_FILES or rel in (CORES_XML, SETTINGS) or bool(_CSV.fullmatch(rel)))


def backup_files(card: Card) -> list[Path]:
    out: list[Path] = []
    for base in ("cubegm/saves", "cubegm/states"):
        d = card.root / base
        if d.is_dir():
            out += [p for p in d.rglob("*") if p.is_file()]
    for rel in (*LIST_FILES, CORES_XML, SETTINGS, *(f"{s}/filelist.csv" for s in SYSTEMS)):
        if (card.root / rel).is_file():
            out.append(card.root / rel)
    return sorted(out)


def make_backup(card: Card, out: Path) -> dict:
    files = backup_files(card)
    out.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in files:
            rel = p.relative_to(card.root).as_posix()
            z.write(p, rel)
            total += p.stat().st_size
        meta = {"app": "retrobox", "date": datetime.now().isoformat(timespec="seconds"),
                "files": len(files), "bytes": total}
        z.writestr(MANIFEST, json.dumps(meta, ensure_ascii=False, indent=1))
    return meta


def plan_restore_backup(card: Card, zip_path: Path) -> tuple[Plan, dict]:
    plan = Plan()
    try:
        z = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile:
        plan.errors.append("O arquivo não é um zip válido.")
        return plan, {}
    with z:
        try:
            meta = json.loads(z.read(MANIFEST))
        except (KeyError, ValueError):
            plan.errors.append("Este zip não foi gerado pelo RetroBox (falta retrobox-backup.json).")
            return plan, {}
        same = skipped = 0
        for info in z.infolist():
            rel = info.filename
            if info.is_dir() or rel == MANIFEST:
                continue
            if not included(rel):
                skipped += 1
                continue
            data = z.read(info)
            cur = card.root / rel
            if cur.is_file() and cur.read_bytes() == data:
                same += 1
                continue
            plan.changes.append(Change(rel, "substituir" if cur.exists() else "criar", "do backup", content=data))
        if skipped:
            plan.warnings.append(f"{skipped} arquivo(s) fora de saves/states/listas foram ignorados.")
        if same:
            plan.warnings.append(f"{same} arquivo(s) já estão iguais no cartão.")
        plan.warnings.append("Arquivos do cartão que não estão no backup não são apagados.")
    if not plan.changes and not plan.errors:
        plan.errors.append("Nada a restaurar: o cartão já está igual ao backup.")
    return plan, meta
