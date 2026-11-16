"""Leitura e escrita no cartao SD do R36S, sempre com backup.

Formatos (conferidos na copia do cartao):
- <SISTEMA>/filelist.csv : UTF-8 com BOM, CRLF, sem cabecalho, aspas so quando ha virgula.
                           `arquivo,nome,nome chines`
- <SISTEMA>/images/<arquivo sem extensao>.png : capa 320x240
- cubegm/allfiles.lst    : UTF-8 sem BOM, LF. `SIS/arquivo|nome|NOME|nome chines|INICIAIS`
                           (o aparelho parece gerar sozinho; o app so acrescenta a linha)
- cubegm/cores/filelist.xml : `<file name="SIS/arquivo" core="libemu_x.so" />` por linha
"""

from __future__ import annotations

import csv
import io
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .analyze import Analysis
from .systems import SYSTEMS

BOM = "﻿"
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_stem(stem: str) -> str:
    """Nome de arquivo seguro para FAT32 e para as listas do frontend."""
    s = _BAD_CHARS.sub(" ", stem)
    s = re.sub(r"\s+", " ", s).strip().rstrip(".")
    return s


def sanitize_display(name: str) -> str:
    s = re.sub(r"[|\r\n\t]", " ", name)
    return re.sub(r"\s+", " ", s).strip()


def csv_line(fields: list[str]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL).writerow(fields)
    return buf.getvalue()


def _first_field(line: str) -> str:
    try:
        row = next(csv.reader([line]))
    except (csv.Error, StopIteration):
        return ""
    return row[0].lstrip(BOM) if row else ""


@dataclass
class Change:
    rel: str            # caminho relativo a raiz do cartao
    action: str         # "criar" | "substituir" | "editar"
    desc: str
    content: bytes | None = None   # conteudo final (textos e capa)
    src: Path | None = None        # origem da ROM
    repack_inner: str | None = None  # se definido, zipar `src` com este nome interno


@dataclass
class Plan:
    changes: list[Change] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


class Card:
    def __init__(self, root: Path | str):
        self.root = Path(root).expanduser()

    # ------------------------------------------------------------------ leitura
    @property
    def cubegm(self) -> Path:
        return self.root / "cubegm"

    def problems(self) -> list[str]:
        if not self.root.is_dir():
            return [f"Pasta nao encontrada: {self.root}"]
        out = []
        if not (self.cubegm / "cores" / "config.xml").is_file():
            out.append("Nao parece o cartao do R36S: falta cubegm/cores/config.xml.")
        if not os.access(self.root, os.W_OK):
            out.append("Sem permissao de escrita no cartao.")
        return out

    def summary(self) -> dict[str, int]:
        """Quantidade de jogos por pasta de sistema."""
        out = {}
        for folder, s in SYSTEMS.items():
            d = self.root / folder
            if d.is_dir():
                exts = {e.lower() for e in s.exts} | {".zip", ".fba"}
                out[folder] = sum(1 for p in d.iterdir() if p.is_file() and p.suffix.lower() in exts)
        return out

    def known_arcade(self) -> set[str]:
        names: set[str] = set()
        d = self.root / "MAME"
        if d.is_dir():
            names |= {p.stem.lower() for p in d.iterdir() if p.suffix.lower() in (".zip", ".fba")}
            csvp = d / "filelist.csv"
            if csvp.is_file():
                for line in csvp.read_text("utf-8-sig", errors="replace").splitlines():
                    f = _first_field(line)
                    if f:
                        names.add(Path(f).stem.lower())
        return names

    def cores_for(self, rom_ext: str | None) -> list[tuple[str, str]]:
        """(nome, arquivo .so) dos nucleos do config.xml que aceitam a extensao."""
        cfg = self.cubegm / "cores" / "config.xml"
        if not rom_ext or not cfg.is_file():
            return []
        text = cfg.read_text("utf-8", errors="replace")
        want = rom_ext.lstrip(".").upper()
        out = []
        for block in re.findall(r"<core>(.*?)</core>", text, re.S):
            m = re.search(r'emucore\s+name="([^"]*)"\s+file="([^"]+)"', block)
            exts = re.findall(r"<supported_extensions>\s*(\w+)\s*</supported_extensions>", block)
            if m and want in (e.upper() for e in exts):
                out.append((m.group(1), m.group(2)))
        return out

    def existing_core(self, rel_rom: str) -> str | None:
        p = self.cubegm / "cores" / "filelist.xml"
        if not p.is_file():
            return None
        m = re.search(r'<file name="' + re.escape(rel_rom) + r'" core="([^"]+)"', p.read_text("utf-8", errors="replace"))
        return m.group(1) if m else None

    # ------------------------------------------------------------------ plano
    def plan(
        self,
        analysis: Analysis,
        rom_path: Path,
        cover_png: bytes | None,
        stem: str,
        display: str,
        core: str = "",
        update_allfiles: bool = True,
        overwrite: bool = False,
    ) -> Plan:
        plan = Plan()
        if analysis.status == "error" or not analysis.system:
            plan.errors.append("A ROM nao passou na analise.")
            return plan
        stem = sanitize_stem(stem)
        display = sanitize_display(display) or stem
        if not stem:
            plan.errors.append("Nome de arquivo vazio.")
            return plan
        folder = analysis.system
        filename = stem + (analysis.target_ext or "")
        rel_rom = f"{folder}/{filename}"
        rom_dst = self.root / folder / filename

        exists = rom_dst.exists()
        if exists and not overwrite:
            plan.errors.append(f"Ja existe {rel_rom} no cartao. Marque 'substituir' ou mude o nome.")
            return plan
        plan.changes.append(Change(
            rel=rel_rom,
            action="substituir" if exists else "criar",
            desc="ROM" + (" (compactada em .zip)" if analysis.repack == "zip" else ""),
            src=rom_path,
            repack_inner=(analysis.inner_name if analysis.repack == "zip" else None),
        ))

        if cover_png:
            rel_img = f"{folder}/images/{stem}.png"
            plan.changes.append(Change(
                rel=rel_img,
                action="substituir" if (self.root / rel_img).exists() else "criar",
                desc="Capa 320x240",
                content=cover_png,
            ))

        plan.changes.append(self._plan_filelist(folder, filename, display))
        if update_allfiles:
            plan.changes.append(self._plan_allfiles(rel_rom, display))
        if core:
            valid = {f for _, f in self.cores_for(analysis.rom_ext)}
            if core not in valid:
                plan.errors.append(f"Nucleo {core} nao aceita {analysis.rom_ext}.")
            else:
                plan.changes.append(self._plan_core(rel_rom, core))
        return plan

    def _plan_filelist(self, folder: str, filename: str, display: str) -> Change:
        p = self.root / folder / "filelist.csv"
        rel = f"{folder}/filelist.csv"
        new_line = csv_line([filename, display, display])
        if not p.is_file():
            return Change(rel, "criar", "Lista de jogos do sistema", (BOM + new_line).encode("utf-8"))
        text = p.read_bytes().decode("utf-8", errors="surrogateescape")
        lines = text.splitlines(keepends=True)
        kept = [ln for ln in lines if _first_field(ln) != filename]
        replaced = len(kept) != len(lines)
        if kept and not kept[-1].endswith(("\n", "\r")):
            kept[-1] += "\r\n"
        out = "".join(kept) + new_line
        if not out.startswith(BOM):
            out = BOM + out
        return Change(rel, "editar", "Lista de jogos do sistema" + (" (linha substituida)" if replaced else " (+1 linha)"),
                      out.encode("utf-8", errors="surrogateescape"))

    def _plan_allfiles(self, rel_rom: str, display: str) -> Change:
        p = self.cubegm / "allfiles.lst"
        rel = "cubegm/allfiles.lst"
        up = display.upper()
        new_line = f"{rel_rom}|{display}|{up}|{display}|{up}\n"
        if not p.is_file():
            return Change(rel, "criar", "Indice geral do menu", new_line.encode("utf-8"))
        text = p.read_bytes().decode("utf-8", errors="surrogateescape")
        lines = text.splitlines(keepends=True)
        kept = [ln for ln in lines if not ln.startswith(rel_rom + "|")]
        if kept and not kept[-1].endswith("\n"):
            kept[-1] += "\n"
        out = "".join(kept) + new_line
        return Change(rel, "editar", "Indice geral do menu (+1 linha)", out.encode("utf-8", errors="surrogateescape"))

    def _plan_core(self, rel_rom: str, core: str) -> Change:
        p = self.cubegm / "cores" / "filelist.xml"
        rel = "cubegm/cores/filelist.xml"
        new_line = f'<file name="{rel_rom}" core="{core}" />\n'
        if not p.is_file():
            content = '<?xml version="1.0" encoding="utf-8" ?>\n' + new_line
            return Change(rel, "criar", f"Forcar nucleo {core}", content.encode("utf-8"))
        text = p.read_text("utf-8", errors="surrogateescape")
        lines = text.splitlines(keepends=True)
        kept = [ln for ln in lines if f'name="{rel_rom}"' not in ln]
        if kept and not kept[-1].endswith("\n"):
            kept[-1] += "\n"
        out = "".join(kept) + new_line
        return Change(rel, "editar", f"Forcar nucleo {core}", out.encode("utf-8", errors="surrogateescape"))

    # ------------------------------------------------------------------ escrita
    def apply(self, plan: Plan, backup_root: Path) -> Path:
        """Executa o plano. Antes, copia para `backup_root/<data>/` tudo que sera alterado."""
        if not plan.ok:
            raise ValueError("; ".join(plan.errors))
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = backup_root / stamp
        for ch in plan.changes:
            cur = self.root / ch.rel
            if cur.exists():
                dst = backup / ch.rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cur, dst)
        for ch in plan.changes:
            dst = self.root / ch.rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if ch.content is not None:
                _atomic_write(dst, lambda f, c=ch.content: f.write(c))
            elif ch.repack_inner:
                _atomic_zip(dst, ch.src, ch.repack_inner)
            elif ch.src is not None:
                _atomic_write(dst, lambda f, s=ch.src: _copy_into(s, f))
        return backup


def _copy_into(src: Path, f) -> None:
    with open(src, "rb") as r:
        shutil.copyfileobj(r, f, 1024 * 1024)


def _atomic_write(dst: Path, writer) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".retrobox-", dir=dst.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            writer(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dst)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _atomic_zip(dst: Path, src: Path, inner: str) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".retrobox-", dir=dst.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            z.write(src, arcname=inner)
        os.replace(tmp, dst)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
