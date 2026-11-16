"""Sistemas que o frontend icube do R36S (clone HiChip) reconhece.

O frontend decide o emulador pela pasta (mapeamento fixo no binario `rkgame`)
e usa `cubegm/cores/config.xml` / `cores/filelist.xml` para alternativas.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class System:
    folder: str          # pasta na raiz do cartao
    name: str            # nome amigavel
    exts: tuple[str, ...]  # extensoes da ROM (minusculas, com ponto)
    container: str       # "zip" = guardar zipado (padrao do cartao), "raw" = arquivo solto, "asis" = como veio


SYSTEMS: dict[str, System] = {
    s.folder: s
    for s in [
        System("FC", "Nintendo NES / Famicom", (".nes", ".fds", ".unf", ".unif"), "zip"),
        System("SFC", "Super Nintendo", (".sfc", ".smc", ".swc", ".fig"), "zip"),
        System("GB", "Game Boy", (".gb",), "zip"),
        System("GBC", "Game Boy Color", (".gbc",), "zip"),
        System("GBA", "Game Boy Advance", (".gba",), "zip"),
        System("MD", "Mega Drive / Genesis", (".md", ".gen", ".smd", ".bin"), "zip"),
        System("GG", "Game Gear", (".gg",), "zip"),
        System("PCE", "PC Engine / TurboGrafx-16", (".pce",), "zip"),
        System("NGPC", "Neo Geo Pocket (Color)", (".ngp", ".ngc"), "zip"),
        System("ATARI", "Atari 2600", (".a26",), "raw"),
        System("PS", "PlayStation", (".img", ".iso", ".bin"), "raw"),
        System("MAME", "Arcade (FBA / MAME 2000)", (".zip",), "asis"),
    ]
}

# Extensao -> sistema, para arquivos soltos ou o arquivo dentro de um .zip.
# ".bin" e ambiguo (MD ou PS) e ".gb" pode ser GBC: resolvidos pelo cabecalho.
EXT_TO_SYSTEM: dict[str, str] = {}
for _s in SYSTEMS.values():
    for _e in _s.exts:
        if _e not in (".zip",):
            EXT_TO_SYSTEM.setdefault(_e, _s.folder)
EXT_TO_SYSTEM[".sgb"] = "GB"
