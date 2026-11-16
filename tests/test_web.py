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
    assert "Novo jogo" in client.get("/").text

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
