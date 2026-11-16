import io
import zipfile

from PIL import Image

from retrobox.analyze import analyze
from retrobox.card import Card, sanitize_stem
from retrobox.cover import make_cover

from conftest import png_bytes, snes_rom, zip_bytes


def test_cover_format():
    for mode in ("crop", "fit"):
        out = make_cover(png_bytes((1000, 300)), mode)
        im = Image.open(io.BytesIO(out))
        assert im.format == "PNG" and im.size == (320, 240) and im.mode == "RGB"


def test_sanitize():
    assert sanitize_stem('Zelda: A Link / Past?') == "Zelda A Link Past"
    assert sanitize_stem("Batman, The ") == "Batman, The"


def _prep(tmp_path, card, data, name):
    rom = tmp_path / "rom.bin"
    rom.write_bytes(data)
    c = Card(card)
    return c, rom, analyze(rom, name, c.known_arcade())


def test_full_apply(tmp_path, card):
    c, rom, a = _prep(tmp_path, card, zip_bytes({"g.sfc": snes_rom()}), "Novo, Jogo.zip")
    plan = c.plan(a, rom, make_cover(png_bytes()), "Novo, Jogo", "Novo, Jogo", core="libemu_snes9x2010.so")
    assert plan.ok, plan.errors
    backup = c.apply(plan, tmp_path / "bk")

    assert (card / "SFC" / "Novo, Jogo.zip").read_bytes() == rom.read_bytes()
    assert Image.open(card / "SFC" / "images" / "Novo, Jogo.png").size == (320, 240)

    csv_bytes = (card / "SFC" / "filelist.csv").read_bytes()
    assert csv_bytes.startswith("﻿".encode())
    assert csv_bytes.count(b"\xef\xbb\xbf") == 1
    assert csv_bytes.endswith('"Novo, Jogo.zip","Novo, Jogo","Novo, Jogo"\r\n'.encode())
    assert b"\r\n" in csv_bytes and b"\n\n" not in csv_bytes

    lst = (card / "cubegm" / "allfiles.lst").read_text("utf-8")
    assert lst.endswith("SFC/Novo, Jogo.zip|Novo, Jogo|NOVO, JOGO|Novo, Jogo|NOVO, JOGO\n")
    assert lst.startswith("SFC/Old.zip|")

    xml = (card / "cubegm" / "cores" / "filelist.xml").read_text("utf-8")
    assert '<file name="SFC/Novo, Jogo.zip" core="libemu_snes9x2010.so" />' in xml

    # backup contem as versoes antigas das listas
    assert (backup / "SFC" / "filelist.csv").read_bytes().count(b"\r\n") == 2
    assert not list(card.rglob(".retrobox-*"))


def test_existing_needs_overwrite(tmp_path, card):
    c, rom, a = _prep(tmp_path, card, zip_bytes({"g.sfc": snes_rom()}), "Old.zip")
    assert not c.plan(a, rom, None, "Old", "Old").ok
    plan = c.plan(a, rom, None, "Old", "Old Novo", overwrite=True)
    assert plan.ok
    c.apply(plan, tmp_path / "bk")
    text = (card / "SFC" / "filelist.csv").read_text("utf-8-sig")
    assert text.count("Old.zip") == 1 and "Old Novo" in text
    assert (card / "SFC" / "filelist.csv").read_bytes().startswith(b"\xef\xbb\xbf")
    assert (card / "cubegm" / "allfiles.lst").read_text().count("SFC/Old.zip|") == 1


def test_raw_rom_is_zipped(tmp_path, card):
    c, rom, a = _prep(tmp_path, card, snes_rom(), "Solto.sfc")
    plan = c.plan(a, rom, None, "Solto", "Solto", update_allfiles=False)
    c.apply(plan, tmp_path / "bk")
    with zipfile.ZipFile(card / "SFC" / "Solto.zip") as z:
        assert z.namelist() == ["Solto.sfc"]
        assert z.read("Solto.sfc") == rom.read_bytes()
    assert "Solto" not in (card / "cubegm" / "allfiles.lst").read_text()


def test_invalid_core_rejected(tmp_path, card):
    c, rom, a = _prep(tmp_path, card, snes_rom(), "x.sfc")
    assert not c.plan(a, rom, None, "x", "x", core="libemu_nes.so").ok
    assert [n for n, _ in c.cores_for(".sfc")] == ["Snes9x", "Snes9x 2010"]


def test_written_files_keep_permissions(tmp_path, card):
    import os
    os.chmod(card / "SFC" / "filelist.csv", 0o755)
    c, rom, a = _prep(tmp_path, card, snes_rom(), "Perm.sfc")
    c.apply(c.plan(a, rom, make_cover(png_bytes()), "Perm", "Perm"), tmp_path / "bk")
    assert (card / "SFC" / "filelist.csv").stat().st_mode & 0o777 == 0o755
    assert (card / "SFC" / "Perm.zip").stat().st_mode & 0o777 == 0o644
