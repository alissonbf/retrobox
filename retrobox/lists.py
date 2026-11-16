"""Edicao das listas de texto do cartao preservando o formato byte a byte.

- filelist.csv : UTF-8 com BOM, CRLF, CSV padrao (aspas quando ha virgula)
- *.lst        : UTF-8 sem BOM, LF, campos separados por "|"
- filelist.xml : uma tag <file .../> por linha, LF
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Callable

BOM = "﻿"


def csv_line(fields: list[str]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL).writerow(fields)
    return buf.getvalue()


def csv_fields(line: str) -> list[str]:
    try:
        row = next(csv.reader([line.lstrip(BOM).rstrip("\r\n")]))
    except (csv.Error, StopIteration):
        return []
    return row


def lst_line(rel: str, display: str, cn: str | None = None, initials: str | None = None) -> str:
    cn = cn or display
    return f"{rel}|{display}|{display.upper()}|{cn}|{initials or cn.upper()}\n"


def lst_fields(line: str) -> list[str]:
    return line.rstrip("\r\n").split("|")


class TextFile:
    """Arquivo de texto carregado em linhas (com terminadores) para edicao."""

    def __init__(self, path: Path, rel: str, newline: str, bom: bool):
        self.path, self.rel, self.newline, self.bom = path, rel, newline, bom
        self.exists = path.is_file()
        self.lines: list[str] = []
        self.notes: list[str] = []
        self.changed = False
        if self.exists:
            text = path.read_bytes().decode("utf-8", errors="surrogateescape")
            if text.startswith(BOM):
                text = text[1:]
            self.lines = text.splitlines(keepends=True)

    def _ensure_eol(self) -> None:
        if self.lines and not self.lines[-1].endswith(("\n", "\r")):
            self.lines[-1] += self.newline

    def append(self, line: str, note: str = "+1 linha") -> None:
        self._ensure_eol()
        self.lines.append(line)
        self.changed = True
        self.notes.append(note)

    def remove(self, pred: Callable[[str], bool], note: str = "linha removida") -> list[str]:
        kept, removed = [], []
        for ln in self.lines:
            (removed if pred(ln) else kept).append(ln)
        if removed:
            self.lines = kept
            self.changed = True
            self.notes.append(f"{note} ({len(removed)})" if len(removed) > 1 else note)
        return removed

    def replace(self, pred: Callable[[str], bool], fn: Callable[[str], str], note: str = "linha alterada") -> int:
        n = 0
        for i, ln in enumerate(self.lines):
            if pred(ln):
                new = fn(ln)
                if new != ln:
                    self.lines[i] = new
                    n += 1
        if n:
            self.changed = True
            self.notes.append(note)
        return n

    def move(self, pred: Callable[[str], bool], where: str, note: str = "ordem alterada") -> bool:
        """Move a primeira linha que casa com `pred`: "up", "down", "top" ou "bottom"."""
        i = next((n for n, ln in enumerate(self.lines) if pred(ln)), None)
        if i is None:
            return False
        last = len(self.lines) - 1
        j = {"up": max(i - 1, 0), "down": min(i + 1, last), "top": 0, "bottom": last}.get(where, i)
        if j == i:
            return False
        self._ensure_eol()  # a ultima linha pode nao ter quebra; movida para o meio, grudaria na seguinte
        self.lines.insert(j, self.lines.pop(i))
        self.changed = True
        self.notes.append(note)
        return True

    def render(self) -> bytes:
        text = "".join(self.lines)
        if self.bom:
            text = BOM + text
        return text.encode("utf-8", errors="surrogateescape")


def open_csv(root: Path, rel: str) -> TextFile:
    return TextFile(root / rel, rel, "\r\n", bom=True)


def open_lst(root: Path, rel: str) -> TextFile:
    return TextFile(root / rel, rel, "\n", bom=False)


def lst_startswith(rel_rom: str) -> Callable[[str], bool]:
    prefix = rel_rom + "|"
    return lambda ln: ln.startswith(prefix)


def csv_is(filename: str) -> Callable[[str], bool]:
    return lambda ln: (csv_fields(ln) or [""])[0] == filename


def xml_is(rel_rom: str) -> Callable[[str], bool]:
    needle = f'name="{rel_rom}"'
    return lambda ln: needle in ln
