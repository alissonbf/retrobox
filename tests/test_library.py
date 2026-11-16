import json

from PIL import Image

from retrobox.card import Card, trash_entries
from retrobox.cover import make_cover

from conftest import png_bytes


def _setup(card):
    """Jogo 'Old' com capa extra, saves, state, favorito e nucleo forcado."""
    (card / "SFC" / "images" / "Old.png").write_bytes(make_cover(png_bytes()))
    (card / "SFC" / "images" / "Old(1).png").write_bytes(make_cover(png_bytes()))
    saves = card / "cubegm" / "saves"
    (saves).mkdir(parents=True)
    (saves / "Old.sav").write_bytes(b"save")
    (saves / "Old 2.sav").write_bytes(b"outro jogo")
    (card / "cubegm" / "states" / "SFC").mkdir(parents=True)
    (card / "cubegm" / "states" / "SFC" / "Old.sv0").write_bytes(b"state")
    (card / "cubegm" / "favorites.lst").write_bytes("SFC/Old.zip|Old|OLD|旧|J\n".encode())
    (card / "cubegm" / "recent.lst").write_bytes("SFC/Old.zip|Old|OLD|旧|J\nFC/x.zip|x|X|x|X\n".encode())
    return Card(card)


def test_library_reads_card(card):
    c = _setup(card)
    (card / "SFC" / "Solta.zip").write_bytes(b"z")
    games = {g.filename: g for g in c.library("SFC")}
    old = games["Old.zip"]
    assert old.display == "Old" and old.cn == "旧" and old.favorite and old.in_list
    assert old.covers == ["Old(1).png", "Old.png"]
    assert old.core == "libemu_snes9x.so"
    assert not games["Solta.zip"].in_list and games["Solta.zip"].display == "Solta"
    assert c.related_files("SFC", "Old") == ["cubegm/saves/Old.sav", "cubegm/states/SFC/Old.sv0"]
    assert c.summary()["SFC"] == 2


def test_library_cache_refreshes(card):
    c = Card(card)
    assert len(c.library("SFC")) == 1
    (card / "SFC" / "Nova.zip").write_bytes(b"z")
    assert len(c.library("SFC")) == 2


def test_rename_moves_everything(tmp_path, card):
    c = _setup(card)
    g = c.game("SFC", "Old.zip")
    plan = c.plan_edit(g, "Novo Nome", "Novo Nome", None)
    assert plan.ok, plan.errors
    c.apply(plan, tmp_path / "bk", tmp_path / "trash")

    assert not (card / "SFC" / "Old.zip").exists() and (card / "SFC" / "Novo Nome.zip").exists()
    assert (card / "SFC" / "images" / "Novo Nome.png").exists()
    assert (card / "SFC" / "images" / "Novo Nome(1).png").exists()
    assert (card / "cubegm" / "saves" / "Novo Nome.sav").read_bytes() == b"save"
    assert (card / "cubegm" / "saves" / "Old 2.sav").exists()  # outro jogo intacto
    assert (card / "cubegm" / "states" / "SFC" / "Novo Nome.sv0").exists()

    csv_text = (card / "SFC" / "filelist.csv").read_bytes().decode()
    assert csv_text.startswith("﻿Novo Nome.zip,Novo Nome,旧\r\n")
    for lst in ("allfiles.lst", "favorites.lst", "recent.lst"):
        text = (card / "cubegm" / lst).read_text()
        assert "SFC/Novo Nome.zip|Novo Nome|NOVO NOME|旧|J\n" in text and "SFC/Old.zip" not in text
    assert (card / "cubegm" / "recent.lst").read_text().endswith("FC/x.zip|x|X|x|X\n")
    xml = (card / "cubegm" / "cores" / "filelist.xml").read_text()
    assert 'name="SFC/Novo Nome.zip" core="libemu_snes9x.so"' in xml and "Old.zip" not in xml

    g2 = c.game("SFC", "Novo Nome.zip")
    assert g2 and g2.favorite and len(g2.covers) == 2


def test_rename_conflict_and_shared_save(tmp_path, card):
    c = _setup(card)
    (card / "SFC" / "Outro.zip").write_bytes(b"z")
    assert not c.plan_edit(c.game("SFC", "Old.zip"), "Outro", "x", None).ok
    (card / "FC" / "Old.zip").write_bytes(b"z")  # mesmo nome em outro sistema
    plan = c.plan_edit(c.game("SFC", "Old.zip"), "Novo", "Novo", None)
    assert plan.ok and any("FC" in w for w in plan.warnings)
    assert not any(ch.rel == "cubegm/saves/Old.sav" for ch in plan.changes)


def test_edit_display_and_core_only(tmp_path, card):
    c = _setup(card)
    g = c.game("SFC", "Old.zip")
    plan = c.plan_edit(g, "Old", "Velho", "")
    assert all(ch.dst is None for ch in plan.changes)
    c.apply(plan, tmp_path / "bk", tmp_path / "trash")
    g = c.game("SFC", "Old.zip")
    assert g.display == "Velho" and g.core is None and g.cn == "旧"
    assert not c.plan_edit(g, "Old", "Velho", "libemu_nes.so").ok


def test_favorite_toggle(tmp_path, card):
    c = Card(card)
    g = c.game("SFC", "Old.zip")
    c.apply(c.plan_favorite(g, True), tmp_path / "bk")
    assert (card / "cubegm" / "favorites.lst").read_text() == "SFC/Old.zip|Old|OLD|旧|J\n"
    assert c.game("SFC", "Old.zip").favorite
    c.apply(c.plan_favorite(c.game("SFC", "Old.zip"), False), tmp_path / "bk")
    assert not c.game("SFC", "Old.zip").favorite


def test_cover_replace_and_remove(tmp_path, card):
    c = _setup(card)
    g = c.game("SFC", "Old.zip")
    new = make_cover(png_bytes((100, 100), "RGB"), "fit")
    c.apply(c.plan_cover(g, new), tmp_path / "bk", tmp_path / "trash")
    assert (card / "SFC" / "images" / "Old.png").read_bytes() == new
    plan = c.plan_cover(c.game("SFC", "Old.zip"), None)
    c.apply(plan, tmp_path / "bk", tmp_path / "trash")
    assert not c.game("SFC", "Old.zip").covers
    assert Image.open(plan.trash_dir / "files" / "SFC" / "images" / "Old.png").size == (320, 240)


def test_delete_and_restore(tmp_path, card):
    c = _setup(card)
    before = {p: (card / p).read_bytes() for p in
              ("SFC/filelist.csv", "cubegm/allfiles.lst", "cubegm/favorites.lst", "cubegm/recent.lst")}
    plan = c.plan_delete(c.game("SFC", "Old.zip"), with_saves=True)
    c.apply(plan, tmp_path / "bk", tmp_path / "trash")
    assert c.game("SFC", "Old.zip") is None
    assert not (card / "cubegm" / "saves" / "Old.sav").exists()
    assert (card / "cubegm" / "saves" / "Old 2.sav").exists()
    assert "Old.zip" not in (card / "SFC" / "filelist.csv").read_text("utf-8-sig")
    assert "Old.zip" not in (card / "cubegm" / "cores" / "filelist.xml").read_text()

    entries = trash_entries(tmp_path / "trash")
    assert len(entries) == 1 and entries[0]["label"] == "Old" and len(entries[0]["files"]) == 5

    restore = c.plan_restore(plan.trash_dir)
    assert restore.ok
    c.apply(restore, tmp_path / "bk", tmp_path / "trash")
    g = c.game("SFC", "Old.zip")
    assert g and g.favorite and g.core == "libemu_snes9x.so" and len(g.covers) == 2
    assert (card / "cubegm" / "saves" / "Old.sav").read_bytes() == b"save"
    # listas voltam a ter as mesmas linhas (a ordem pode mudar)
    for p, data in before.items():
        now = (card / p).read_bytes()
        bom = b"\xef\xbb\xbf"
        assert now.startswith(bom) == data.startswith(bom)  # BOM so no inicio do CSV
        assert sorted(now.replace(bom, b"").splitlines()) == sorted(data.replace(bom, b"").splitlines()), p
        assert now.count(bom) == data.count(bom)


def test_delete_keeps_saves_by_default(tmp_path, card):
    c = _setup(card)
    plan = c.plan_delete(c.game("SFC", "Old.zip"))
    assert plan.warnings
    c.apply(plan, tmp_path / "bk", tmp_path / "trash")
    assert (card / "cubegm" / "saves" / "Old.sav").exists()
    meta = json.loads((plan.trash_dir / "manifest.json").read_text())
    assert meta["kind"] == "jogo" and "SFC/filelist.csv" in meta["lines"]


def test_restore_blocked_if_file_exists(tmp_path, card):
    c = _setup(card)
    plan = c.plan_delete(c.game("SFC", "Old.zip"))
    c.apply(plan, tmp_path / "bk", tmp_path / "trash")
    (card / "SFC" / "Old.zip").write_bytes(b"novo")
    assert not c.plan_restore(plan.trash_dir).ok
