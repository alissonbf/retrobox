import io
import struct
import zipfile
from pathlib import Path

import pytest

BOM = "﻿"

CONFIG_XML = """<?xml version="1.0" encoding="utf-8" ?>

<core>
<emucore name="libemu_fba" file="libemu_fba.so" />
<supported_extensions>ZIP</supported_extensions>
</core>

<core>
<emucore name="Snes9x" file="libemu_snes9x.so" />
<supported_extensions>SMC</supported_extensions>
<supported_extensions>SFC</supported_extensions>
</core>

<core>
<emucore name="Snes9x 2010" file="libemu_snes9x2010.so" />
<supported_extensions>SMC</supported_extensions>
<supported_extensions>SFC</supported_extensions>
</core>

<core>
<emucore name="FCEUmm" file="libemu_nes.so" />
<supported_extensions>NES</supported_extensions>
</core>
"""


@pytest.fixture
def card(tmp_path: Path) -> Path:
    """Cartao falso no mesmo formato do real (BOM, CRLF, LF no .lst)."""
    root = tmp_path / "card"
    (root / "cubegm" / "cores").mkdir(parents=True)
    (root / "cubegm" / "cores" / "config.xml").write_text(CONFIG_XML, "utf-8")
    (root / "cubegm" / "cores" / "filelist.xml").write_text(
        '<?xml version="1.0" encoding="utf-8" ?>\n<file name="SFC/Old.zip" core="libemu_snes9x.so" />\n', "utf-8")
    (root / "cubegm" / "allfiles.lst").write_bytes(
        "SFC/Old.zip|Old|OLD|旧|J\n".encode())
    for f in ("SFC", "FC", "MAME", "PS", "GBA", "GB", "GBC"):
        (root / f / "images").mkdir(parents=True)
    (root / "SFC" / "filelist.csv").write_bytes(
        (BOM + "Old.zip,Old,旧\r\n\"Batman, The.zip\",\"Batman, The\",蝙蝠侠\r\n").encode())
    (root / "SFC" / "Old.zip").write_bytes(b"x")
    (root / "MAME" / "filelist.csv").write_bytes((BOM + "kof98.zip,KOF 98,拳皇98\r\n").encode())
    return root


def filler(n: int, seed: int = 1) -> bytearray:
    """Conteudo pseudoaleatorio fixo, no lugar de zeros: ROM de verdade tem codigo variado,
    e o analisador recusa arquivo "praticamente vazio"."""
    import random
    return bytearray(random.Random(seed).randbytes(n))


def snes_rom(title=b"SUPER TEST GAME      ", hirom=False, copier=False, chip=0x00) -> bytes:
    data = filler(0x20000)
    base = 0xFFC0 if hirom else 0x7FC0
    data[base:base + 21] = title[:21].ljust(21)
    data[base + 0x16] = chip
    struct.pack_into("<HH", data, base + 0x1C, 0x1234 ^ 0xFFFF, 0x1234)
    return (b"\x00" * 512 if copier else b"") + bytes(data)


def gba_rom(title=b"TESTGAME") -> bytes:
    data = filler(0x200)
    data[0:4] = b"\x2E\x00\x00\xEA"  # b inicio
    data[0xA0:0xAC] = title.ljust(12, b"\x00")
    data[0xAC:0xB0] = b"ATST"
    data[0xB2] = 0x96
    data[0xBD] = (-(sum(data[0xA0:0xBD]) + 0x19)) & 0xFF
    return bytes(data)


def gb_rom(cgb=0x00) -> bytes:
    data = filler(0x8000)
    data[0x104:0x108] = b"\xCE\xED\x66\x66"
    data[0x134:0x13C] = b"TESTGB\x00\x00"
    data[0x143] = cgb
    x = 0
    for b in data[0x134:0x14D]:
        x = (x - b - 1) & 0xFF
    data[0x14D] = x
    return bytes(data)


def nes_rom() -> bytes:
    return b"NES\x1a\x02\x01\x10\x00" + b"\x00" * 8 + bytes(filler(32768 + 8192))


def ps_raw_image() -> bytes:
    sector = 2352
    data = bytearray(sector * 20)
    data[0:12] = b"\x00" + b"\xff" * 10 + b"\x00"
    pvd = 16 * sector + 24
    data[pvd:pvd + 6] = b"\x01CD001"
    data[pvd + 8:pvd + 19] = b"PLAYSTATION"
    return bytes(data)


def zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return buf.getvalue()


def png_bytes(size=(640, 480), mode="RGBA") -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new(mode, size, (200, 30, 30, 128) if mode == "RGBA" else (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()
