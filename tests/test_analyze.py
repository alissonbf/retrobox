from pathlib import Path

from retrobox.analyze import analyze

from conftest import filler, gb_rom, gba_rom, nes_rom, ps_raw_image, snes_rom, zip_bytes


def _file(tmp_path: Path, data: bytes) -> Path:
    p = tmp_path / "upload.bin"
    p.write_bytes(data)
    return p


def test_snes_zip_ok(tmp_path):
    a = analyze(_file(tmp_path, zip_bytes({"Game.sfc": snes_rom()})), "Game (USA).zip")
    assert a.system == "SFC" and a.status == "ok"
    assert a.title == "SUPER TEST GAME"
    assert a.target_ext == ".zip" and a.repack == "copy"


def test_snes_hirom_with_copier_header(tmp_path):
    a = analyze(_file(tmp_path, snes_rom(hirom=True, copier=True)), "x.smc")
    assert a.system == "SFC" and a.status == "ok"
    assert a.repack == "zip"


def test_snes_superfx_warns(tmp_path):
    a = analyze(_file(tmp_path, snes_rom(chip=0x15)), "starfox.sfc")
    assert a.status == "warn"


def test_snes_bad_header_warns(tmp_path):
    a = analyze(_file(tmp_path, bytes(filler(0x20000))), "hack.sfc")
    assert a.system == "SFC" and a.status == "warn"


def test_nes_requires_ines(tmp_path):
    assert analyze(_file(tmp_path, nes_rom()), "m.nes").status == "ok"
    assert analyze(_file(tmp_path, bytes(filler(40000))), "m.nes").status == "error"


def test_gba(tmp_path):
    a = analyze(_file(tmp_path, gba_rom()), "poke.gba")
    assert a.system == "GBA" and a.status == "ok" and a.title == "TESTGAME"


def test_gb_vs_gbc_by_header(tmp_path):
    assert analyze(_file(tmp_path, gb_rom(0x00)), "a.gb").system == "GB"
    assert analyze(_file(tmp_path, gb_rom(0xC0)), "a.gb").system == "GBC"


def test_ps_bin_becomes_img(tmp_path):
    a = analyze(_file(tmp_path, ps_raw_image()), "Crash.bin")
    assert a.system == "PS" and a.target_ext == ".img"
    assert a.status == "warn"  # aviso de faixas de audio


def test_ps_inside_zip_is_error(tmp_path):
    a = analyze(_file(tmp_path, zip_bytes({"Crash.bin": ps_raw_image()})), "Crash.zip")
    assert a.status == "error"


def test_arcade_known_and_unknown(tmp_path):
    z = zip_bytes({"242-p1.p1": b"1", "242-c1.c1": b"2"})
    assert analyze(_file(tmp_path, z), "kof98.zip", {"kof98"}).status == "ok"
    a = analyze(_file(tmp_path, z), "KOF98 Hack.zip", {"kof98"})
    assert a.system == "MAME" and a.status == "warn"


def test_empty_and_unknown(tmp_path):
    assert analyze(_file(tmp_path, b""), "x.zip").status == "error"
    assert analyze(_file(tmp_path, b"abc"), "x.exe").status == "error"
    assert analyze(_file(tmp_path, b"abc"), "x.7z").status == "error"
    assert analyze(_file(tmp_path, b"not a zip"), "x.zip").status == "error"


def test_arcade_clone_single_bin(tmp_path):
    z = zip_bytes({"5p.bin": b"\x00" * 1024})
    a = analyze(_file(tmp_path, z), "rygar2.zip", set())
    assert a.system == "MAME"


def test_md_headerless_with_human_name(tmp_path):
    z = zip_bytes({"Zombie college.bin": bytes(filler(1024))})
    a = analyze(_file(tmp_path, z), "Zombie college.zip", set())
    assert a.system == "MD" and a.status == "warn"


def test_md_with_sega_header_even_if_arcade_name(tmp_path):
    rom = filler(0x400)
    rom[0x100:0x104] = b"SEGA"
    a = analyze(_file(tmp_path, zip_bytes({"x.bin": bytes(rom)})), "assault.zip", {"assault"})
    assert a.system == "MD" and a.status == "ok"


def test_ps_translation_without_id_warns(tmp_path):
    data = bytearray(ps_raw_image())
    pvd = 16 * 2352 + 24
    data[pvd + 8:pvd + 19] = b" " * 11
    a = analyze(_file(tmp_path, bytes(data)), "Traducao.img")
    assert a.system == "PS" and a.status == "warn" and a.target_ext == ".img"



# ---------------------------------------------------------------- arquivo que nao e ROM
def test_empty_content_is_error_for_every_console(tmp_path):
    """O caso que motivou a regra: um .gba so de zeros dizia 'Provavelmente funciona'."""
    for name in ("x.gba", "x.sfc", "x.gb", "x.md", "x.pce", "x.ngp", "x.gg", "x.a26", "x.nes"):
        for byte in (b"\x00", b"\xff"):
            a = analyze(_file(tmp_path, byte * 4096), name)
            assert a.status == "error", (name, byte, [c.msg for c in a.checks])
            assert any("praticamente vazio" in c.msg for c in a.checks)
    z = zip_bytes({"jogo.gba": b"\x00" * 8192})
    assert analyze(_file(tmp_path, z), "jogo.zip").status == "error"


def test_gba_hack_with_bad_checksum_still_warns(tmp_path):
    rom = bytearray(gba_rom())
    rom[0xBD] ^= 0xFF  # checksum quebrado, mas a instrucao de inicio continua: hack/traducao
    assert analyze(_file(tmp_path, bytes(rom)), "hack.gba").status == "warn"


def test_gba_without_entry_and_header_is_error(tmp_path):
    a = analyze(_file(tmp_path, bytes(filler(0x400))), "nada.gba")
    assert a.status == "error" and any("Não parece uma ROM de GBA" in c.msg for c in a.checks)


def test_gb_hack_keeps_logo_and_warns(tmp_path):
    rom = bytearray(gb_rom())
    rom[0x14D] ^= 0xFF
    assert analyze(_file(tmp_path, bytes(rom)), "hack.gb").status == "warn"


def test_gb_without_logo_and_checksum_is_error(tmp_path):
    a = analyze(_file(tmp_path, bytes(filler(0x8000))), "nada.gb")
    assert a.status == "error" and any("Não parece uma ROM de Game Boy" in c.msg for c in a.checks)
