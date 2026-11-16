import io
import json
import re
import zipfile

from PIL import Image

from retrobox.backup import included, make_backup, plan_restore_backup
from retrobox.card import Card
from retrobox.cover import make_cover
from retrobox.maintenance import plan_fix, scan
from retrobox.savefiles import list_saves, plan_delete_saves, plan_upload_save

from conftest import png_bytes, zip_bytes

BOM = b"\xef\xbb\xbf"


def _messy(card):
    """Cartao com um pouco de cada problema."""
    sfc = card / "SFC"
    (sfc / "Old.zip").write_bytes(zip_bytes({"o.sfc": b"x" * 100}))
    (sfc / "Vazio.zip").write_bytes(b"")
    (sfc / "Quebrado.zip").write_bytes(b"PK\x03\x04 lixo")
    (sfc / "Solto.zip").write_bytes(zip_bytes({"s.sfc": b"x"}))          # fora do CSV
    (sfc / "Cotton 100% (J).zip").write_bytes(zip_bytes({"c.sfc": b"x"}))
    (sfc / "filelist.csv").write_bytes(BOM + (
        "Old.zip,Old,旧\r\n"
        "Old.zip,Old,旧\r\n"                                                 # repetida
        "Sumiu.zip,Sumiu,Sumiu\r\n"                                          # sem ROM
        "Vazio.zip,Vazio,Vazio\r\nQuebrado.zip,Quebrado,Quebrado\r\n"
        "Cotton 100% (J).zip,Cotton,Cotton\r\n").encode())
    img = sfc / "images"
    (img / "Old.png").write_bytes(make_cover(png_bytes()))
    (img / "Cotton 100 (J).png").write_bytes(make_cover(png_bytes()))      # nome quase igual
    (img / "Orfa.png").write_bytes(make_cover(png_bytes()))               # sem jogo
    buf = io.BytesIO()
    Image.new("RGB", (256, 224)).save(buf, "PNG")
    (img / "Old(1).png").write_bytes(buf.getvalue())                      # tamanho errado
    (card / "cubegm" / "allfiles.lst").write_bytes(
        "SFC/Old.zip|Old|OLD|旧|J\nSFC/Old.zip|Old|OLD|旧|J\nWSC/x.zip|x|X|x|X\n".encode())
    (card / "cubegm" / "favorites.lst").write_bytes(b"\x00\x00\nSFC/Old.zip|Old|OLD|x|X\n")
    saves = card / "cubegm" / "saves"
    saves.mkdir(parents=True)
    (saves / "Old.sav").write_bytes(b"s")
    (saves / "Old.1.sav").write_bytes(b"s1")
    (saves / "Mr. Driller (J).sav").write_bytes(b"orfao com ponto no nome")
    (card / "cubegm" / "states" / "SFC").mkdir(parents=True)
    (card / "cubegm" / "states" / "SFC" / "Old.sv0").write_bytes(b"st")
    (card / "cubegm" / "setting.xml").write_text("<config volume=\"49\" />")
    return Card(card)


def _issues(c):
    return {i.id: i for i in scan(c)}


def test_scan_finds_everything(card):
    i = _issues(_messy(card))
    assert sorted(i["roms_quebradas"].items) == ["SFC/Quebrado.zip (zip corrompido)", "SFC/Vazio.zip (0 bytes)"]
    assert i["fora_csv"].items == ["SFC/Solto.zip"]
    assert i["csv_sem_rom"].items == ["SFC/Batman, The.zip", "SFC/Sumiu.zip"] or "SFC/Sumiu.zip" in i["csv_sem_rom"].items
    assert i["csv_duplicadas"].items == ["SFC/Old.zip"]
    assert i["capas_nome"].items == ["SFC/images/Cotton 100 (J).png => Cotton 100% (J).png"]
    assert i["capas_orfas"].items == ["SFC/images/Orfa.png"]
    assert i["capas_formato"].items == ["SFC/images/Old(1).png (256x224)"]
    lst = i["lst:cubegm/allfiles.lst"].items
    assert "SFC/Old.zip (repetida)" in lst and any(x.startswith("WSC/x.zip") for x in lst)
    assert i["lst:cubegm/favorites.lst"].items[0].startswith("(linha corrompida")
    assert i["saves_orfaos"].items == ["cubegm/saves/Mr. Driller (J).sav"]


def test_fixes(tmp_path, card):
    c = _messy(card)
    bk, tr = tmp_path / "bk", tmp_path / "trash"
    for issue in ("roms_quebradas", "fora_csv", "csv_sem_rom", "csv_duplicadas", "capas_nome",
                  "capas_orfas", "capas_formato", "lst:cubegm/allfiles.lst", "lst:cubegm/favorites.lst"):
        plan = plan_fix(c, issue)
        assert plan.ok, (issue, plan.errors)
        c.apply(plan, bk, tr)
    left = {k: v.count for k, v in _issues(c).items() if v.fix_label}
    assert not any(left.values()), left

    csv_text = (card / "SFC" / "filelist.csv").read_bytes()
    assert csv_text.startswith(BOM) and csv_text.count(BOM) == 1
    lines = csv_text[3:].decode().split("\r\n")
    assert lines[0] == "Old.zip,Old,旧" and lines.count("Old.zip,Old,旧") == 1
    assert "Solto.zip,Solto,Solto" in lines
    assert (card / "SFC" / "images" / "Cotton 100% (J).png").exists()
    assert Image.open(card / "SFC" / "images" / "Old(1).png").size == (320, 240)
    assert (card / "cubegm" / "allfiles.lst").read_text() == "SFC/Old.zip|Old|OLD|旧|J\n"
    assert (card / "cubegm" / "favorites.lst").read_bytes() == b"SFC/Old.zip|Old|OLD|x|X\n"
    assert not (card / "SFC" / "Vazio.zip").exists()


def test_line_only_fix_goes_to_trash_and_restores(tmp_path, card):
    c = _messy(card)
    plan = plan_fix(c, "csv_sem_rom")
    c.apply(plan, tmp_path / "bk", tmp_path / "trash")
    assert plan.trash_dir and (plan.trash_dir / "manifest.json").is_file()
    assert "Sumiu.zip" not in (card / "SFC" / "filelist.csv").read_text("utf-8-sig")
    c.apply(c.plan_restore(plan.trash_dir), tmp_path / "bk", tmp_path / "trash")
    assert "Sumiu.zip,Sumiu,Sumiu" in (card / "SFC" / "filelist.csv").read_text("utf-8-sig")


def test_list_saves(card):
    c = _messy(card)
    by = {s.rel: s for s in list_saves(c)}
    assert by["cubegm/saves/Old.sav"].game.filename == "Old.zip"
    assert by["cubegm/saves/Old.1.sav"].game.filename == "Old.zip"
    assert by["cubegm/states/SFC/Old.sv0"].kind == "state" and by["cubegm/states/SFC/Old.sv0"].game
    assert by["cubegm/saves/Mr. Driller (J).sav"].game is None


def test_upload_and_delete_saves(tmp_path, card):
    c = _messy(card)
    g = c.game("SFC", "Old.zip")
    p = plan_upload_save(c, g, "qualquer.srm", b"sram")
    assert p.changes[0].rel == "cubegm/saves/Old.sav" and p.changes[0].action == "substituir"
    c.apply(p, tmp_path / "bk", tmp_path / "trash")
    assert (card / "cubegm" / "saves" / "Old.sav").read_bytes() == b"sram"
    assert any((tmp_path / "bk").rglob("Old.sav"))  # versao anterior no backup
    p = plan_upload_save(c, g, "slot.sv3", b"state")
    assert p.changes[0].rel == "cubegm/states/SFC/Old.sv3"
    assert not plan_upload_save(c, g, "x.sav", b"").ok

    p = plan_delete_saves(c, ["cubegm/saves/Mr. Driller (J).sav", "SFC/Old.zip"])
    assert not p.ok  # nao deixa excluir ROM por aqui
    p = plan_delete_saves(c, ["cubegm/saves/Mr. Driller (J).sav"])
    c.apply(p, tmp_path / "bk", tmp_path / "trash")
    assert not (card / "cubegm" / "saves" / "Mr. Driller (J).sav").exists()


def test_backup_roundtrip(tmp_path, card):
    c = _messy(card)
    out = tmp_path / "b.zip"
    meta = make_backup(c, out)
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
    assert "cubegm/saves/Old.sav" in names and "cubegm/states/SFC/Old.sv0" in names
    assert "SFC/filelist.csv" in names and "cubegm/setting.xml" in names and "retrobox-backup.json" in names
    assert not any(n.endswith(".zip") for n in names)
    assert meta["files"] == len(names) - 1

    plan, _ = plan_restore_backup(c, out)
    assert not plan.ok  # nada mudou

    (card / "cubegm" / "saves" / "Old.sav").write_bytes(b"perdi o save")
    (card / "cubegm" / "states" / "SFC" / "Old.sv0").unlink()
    plan, _ = plan_restore_backup(c, out)
    assert sorted(ch.rel for ch in plan.changes) == ["cubegm/saves/Old.sav", "cubegm/states/SFC/Old.sv0"]
    c.apply(plan, tmp_path / "bk")
    assert (card / "cubegm" / "saves" / "Old.sav").read_bytes() == b"s"


def test_restore_rejects_foreign_paths(tmp_path, card):
    c = Card(card)
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("retrobox-backup.json", json.dumps({"date": "x"}))
        z.writestr("../fora.txt", "x")
        z.writestr("SFC/jogo.zip", "x")
        z.writestr("cubegm/saves/ok.sav", "x")
    plan, _ = plan_restore_backup(c, evil)
    assert [ch.rel for ch in plan.changes] == ["cubegm/saves/ok.sav"]
    assert not included("cubegm/saves/../../x") and not included("/etc/passwd")
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.writestr("cubegm/saves/a.sav", "x")
    assert not plan_restore_backup(c, tmp_path / "x.zip")[0].ok  # sem manifesto
