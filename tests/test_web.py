import importlib
import re

from fastapi.testclient import TestClient

from conftest import png_bytes, snes_rom, zip_bytes


def _client(tmp_path, monkeypatch, card):
    monkeypatch.setenv("RETROBOX_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("RETROBOX_CARD", str(card))
    import retrobox.web as web
    importlib.reload(web)
    return TestClient(web.app), web


def test_upload_review_apply(tmp_path, monkeypatch, card):
    client, web = _client(tmp_path, monkeypatch, card)
    assert "Adicionar jogos" in client.get("/add").text

    r = client.post("/analyze", files={
        "rom": ("Teste (USA).zip", zip_bytes({"t.sfc": snes_rom()}), "application/zip"),
        "image": ("capa.png", png_bytes(), "image/png"),
    }, data={"cover_mode": "fit"})
    assert r.status_code == 200 and "Deve funcionar" in r.text
    job = re.search(r"/apply/([0-9a-f-]+)", r.text).group(1)
    assert client.get(f"/jobs/{job}/cover.png").headers["content-type"] == "image/png"

    r = client.post(f"/review/{job}", data={"stem": "Teste (USA)", "display": "Teste", "update_allfiles": "1"})
    assert "SFC/images/Teste (USA).png" in r.text

    r = client.post(f"/apply/{job}", data={"stem": "Teste (USA)", "display": "Teste", "update_allfiles": "1"})
    assert "Pronto!" in r.text
    assert (card / "SFC" / "Teste (USA).zip").is_file()
    assert (card / "SFC" / "images" / "Teste (USA).png").is_file()


def test_bad_rom_has_no_apply(tmp_path, monkeypatch, card):
    client, _ = _client(tmp_path, monkeypatch, card)
    r = client.post("/analyze", files={"rom": ("x.exe", b"MZ", "application/octet-stream")})
    assert "Não vai funcionar" in r.text and "/apply/" not in r.text


def test_library_pages_and_actions(tmp_path, monkeypatch, card):
    client, web = _client(tmp_path, monkeypatch, card)
    r = client.get("/games?system=SFC")
    assert "/game/SFC/Old.zip" in r.text
    assert "Batman" not in r.text  # linha do CSV sem arquivo nao aparece
    assert client.get("/games?q=old").text.count("/game/SFC/Old.zip") == 1
    assert "/game/SFC/Old.zip" not in client.get("/games?f=fav").text

    assert "Editar" in client.get("/game/SFC/Old.zip").text
    assert client.get("/game/SFC/Nada.zip").status_code == 404

    r = client.post("/game/SFC/Old.zip/edit", data={"display": "Velho", "stem": "Velho"})
    assert "O que vai mudar" in r.text and "Velho.zip" in r.text
    assert (card / "SFC" / "Old.zip").exists()  # so previa
    r = client.post("/game/SFC/Old.zip/edit", data={"display": "Velho", "stem": "Velho", "confirm": "1"})
    assert "Jogo atualizado" in r.text and (card / "SFC" / "Velho.zip").exists()

    client.post("/game/SFC/Velho.zip/favorite", data={"on": "1"})
    assert "/game/SFC/Velho.zip" in client.get("/games?f=fav").text

    r = client.post("/game/SFC/Velho.zip/cover", files={"image": ("c.png", png_bytes(), "image/png")})
    job = re.search(r'name="job" value="([^"]+)"', r.text).group(1)
    client.post("/game/SFC/Velho.zip/cover", data={"job": job, "confirm": "1"})
    assert (card / "SFC" / "images" / "Velho.png").is_file()
    assert client.get("/cover/SFC/Velho.png").status_code == 200

    r = client.post("/game/SFC/Velho.zip/delete", data={"confirm": "1"})
    assert "excluído" in r.text and not (card / "SFC" / "Velho.zip").exists()
    r = client.get("/trash")
    entry = re.search(r"/trash/([0-9-]+)/restore", r.text).group(1)
    client.post(f"/trash/{entry}/restore", data={"confirm": "1"})
    assert (card / "SFC" / "Velho.zip").exists()
    assert "vazia" in client.get("/trash").text


def test_batch_upload(tmp_path, monkeypatch, card):
    client, _ = _client(tmp_path, monkeypatch, card)
    r = client.post("/analyze", files=[
        ("rom", ("Jogo A.sfc", snes_rom(), "application/octet-stream")),
        ("rom", ("Jogo B.zip", zip_bytes({"b.sfc": snes_rom()}), "application/zip")),
        ("rom", ("Old.zip", zip_bytes({"o.sfc": snes_rom()}), "application/zip")),
        ("rom", ("lixo.exe", b"MZ", "application/octet-stream")),
        ("image", ("jogo a.png", png_bytes(), "image/png")),
        ("image", ("sobrando.png", png_bytes(), "image/png")),
    ])
    assert "4 jogos analisados" in r.text and "sobrando.png" in r.text
    batch = re.search(r"/apply-batch/([0-9a-f-]+)", r.text).group(1)
    checked = re.findall(r'name="sel" value="([^"]+)"[^>]*\n?[^>]*checked', r.text)
    assert len(checked) == 2  # Old.zip ja existe e lixo.exe falha
    r = client.post(f"/apply-batch/{batch}", data={"sel": checked, "update_allfiles": "1"})
    assert "2 gravados" in r.text
    assert (card / "SFC" / "Jogo A.zip").is_file() and (card / "SFC" / "images" / "Jogo A.png").is_file()
    assert (card / "SFC" / "Jogo B.zip").is_file() and not (card / "SFC" / "images" / "Jogo B.png").exists()


def test_phase2_pages(tmp_path, monkeypatch, card):
    client, _ = _client(tmp_path, monkeypatch, card)
    (card / "SFC" / "Solto.zip").write_bytes(zip_bytes({"s.sfc": b"x"}))
    saves = card / "cubegm" / "saves"
    saves.mkdir(parents=True)
    (saves / "Old.sav").write_bytes(b"s")
    (saves / "Ninguem.sav").write_bytes(b"orfao")

    r = client.get("/maintenance")
    assert "Jogos fora da lista do sistema" in r.text
    r = client.post("/maintenance/fix", data={"issue": "fora_csv"})
    assert "SFC/filelist.csv" in r.text and "Corrigir" in r.text
    client.post("/maintenance/fix", data={"issue": "fora_csv", "confirm": "1"})
    assert "Solto.zip,Solto,Solto" in (card / "SFC" / "filelist.csv").read_text("utf-8-sig")

    r = client.get("/saves?f=orphan")
    assert "Ninguem.sav" in r.text and "saves/Old.sav" not in r.text
    assert client.get("/saves/file", params={"rel": "cubegm/saves/Old.sav"}).content == b"s"
    assert client.get("/saves/file", params={"rel": "SFC/Old.zip"}).status_code == 404
    assert client.get("/saves/file", params={"rel": "cubegm/saves/../../SFC/Old.zip"}).status_code == 404
    r = client.post("/saves/delete", data={"rel": ["cubegm/saves/Ninguem.sav"]})
    assert 'name="rel" value="cubegm/saves/Ninguem.sav"' in r.text
    client.post("/saves/delete", data={"rel": ["cubegm/saves/Ninguem.sav"], "confirm": "1"})
    assert not (saves / "Ninguem.sav").exists()

    r = client.post("/game/SFC/Old.zip/saves", files={"file": ("x.sv2", b"st", "application/octet-stream")})
    job = re.search(r'name="job" value="([^"]+)"', r.text).group(1)
    client.post("/game/SFC/Old.zip/saves", data={"job": job, "confirm": "1"})
    assert (card / "cubegm" / "states" / "SFC" / "Old.sv2").read_bytes() == b"st"

    assert "Baixar backup" in client.get("/backup").text
    z = client.get("/backup/download")
    assert z.headers["content-type"] == "application/zip"
    (saves / "Old.sav").write_bytes(b"estragado")
    r = client.post("/backup/restore", files={"file": ("b.zip", z.content, "application/zip")})
    assert "cubegm/saves/Old.sav" in r.text
    job = re.search(r'name="job" value="([^"]+)"', r.text).group(1)
    client.post("/backup/restore", data={"job": job, "confirm": "1"})
    assert (saves / "Old.sav").read_bytes() == b"s"
