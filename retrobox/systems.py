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
    short: str = ""      # nome curto do console, para etiquetas e filtros (o codigo da pasta confunde)

    @property
    def label(self) -> str:
        return self.short or self.name


SYSTEMS: dict[str, System] = {
    s.folder: s
    for s in [
        System("FC", "Nintendo NES / Famicom", (".nes", ".fds", ".unf", ".unif"), "zip", "Nintendo (NES)"),
        System("SFC", "Super Nintendo", (".sfc", ".smc", ".swc", ".fig"), "zip", "Super Nintendo"),
        System("GB", "Game Boy", (".gb",), "zip", "Game Boy"),
        System("GBC", "Game Boy Color", (".gbc",), "zip", "Game Boy Color"),
        System("GBA", "Game Boy Advance", (".gba",), "zip", "Game Boy Advance"),
        System("MD", "Mega Drive / Genesis", (".md", ".gen", ".smd", ".bin"), "zip", "Mega Drive"),
        System("GG", "Game Gear", (".gg",), "zip", "Game Gear"),
        System("PCE", "PC Engine / TurboGrafx-16", (".pce",), "zip", "PC Engine"),
        System("NGPC", "Neo Geo Pocket (Color)", (".ngp", ".ngc"), "zip", "Neo Geo Pocket"),
        System("ATARI", "Atari 2600", (".a26",), "raw", "Atari 2600"),
        System("PS", "PlayStation", (".img", ".iso", ".bin"), "raw", "PlayStation"),
        System("MAME", "Arcade (FBA / MAME 2000)", (".zip",), "asis", "Arcade"),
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
