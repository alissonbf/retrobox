"""Tela de favoritos: grava na hora (com backup), ordem do arquivo, busca, recentes e limpeza."""

import re

import pytest

from conftest import BOM
from test_web import _client

FAV = "cubegm/favorites.lst"


@pytest.fixture
def fav_card(card):
    for name in ("Alfa.zip", "Beta.zip", "Gama.zip"):
        (card / "SFC" / name).write_bytes(b"x")
    (card / "SFC" / "filelist.csv").write_bytes(
        (BOM + "Old.zip,Old,旧\r\nAlfa.zip,Alfa,A\r\nBeta.zip,Beta,B\r\nGama.zip,Gama,G\r\n").encode())
    # ultima linha sem quebra de linha de proposito; uma linha aponta para jogo que nao existe
    (card / FAV).write_bytes(
        "SFC/Alfa.zip|Alfa|ALFA|A|A\nSFC/Sumiu.zip|Sumiu|SUMIU|S|S\nSFC/Beta.zip|Beta|BETA|B|B".encode())
    (card / "cubegm" / "recent.lst").write_bytes(
        "SFC/Gama.zip|Gama|GAMA|G|G\nSFC/Gama.zip|Gama|GAMA|G|G\nSFC/Nada.zip|Nada|NADA|N|N\n".encode())
    return card


def _rels(card):
    return [ln.split("|")[0] for ln in (card / FAV).read_text("utf-8").splitlines()]


def test_page_shows_order_broken_and_recent(tmp_path, monkeypatch, fav_card):
    client, _ = _client(tmp_path, monkeypatch, fav_card)
    html = client.get("/favorites").text
    assert html.index("Alfa") < html.index("Sumiu") < html.index("Beta")   # ordem do arquivo
    assert "1 favorito quebrado" in html and "não encontrado neste cartão" in html
    assert f"<code>{fav_card}</code>" in html                          # diz em que pasta procurou
    recent = html[html.index('id="fav-recent"'):]
    assert recent.count("SFC/Gama.zip") >= 1 and "Nada" not in recent       # sem repetir e so os que existem
    assert 'aria-current="page"' in html and ">Favoritos<" in html


def test_move_writes_immediately_and_keeps_lines_intact(tmp_path, monkeypatch, fav_card):
    client, web = _client(tmp_path, monkeypatch, fav_card)
    r = client.post("/favorites/move", data={"rel": "SFC/Beta.zip", "where": "top"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/favorites"
    assert _rels(fav_card) == ["SFC/Beta.zip", "SFC/Alfa.zip", "SFC/Sumiu.zip"]
    # a ultima linha nao tinha quebra; ao ir para o topo nao pode grudar na seguinte
    assert (fav_card / FAV).read_text("utf-8").startswith("SFC/Beta.zip|Beta|BETA|B|B\nSFC/Alfa.zip|")
    client.post("/favorites/move", data={"rel": "SFC/Alfa.zip", "where": "down"})
    assert _rels(fav_card) == ["SFC/Beta.zip", "SFC/Sumiu.zip", "SFC/Alfa.zip"]
    assert any(web.BACKUPS.rglob("favorites.lst")), "gravar na hora tambem guarda copia de seguranca"
    assert client.post("/favorites/move", data={"rel": "SFC/Alfa.zip", "where": "x"}).status_code == 400


def test_star_toggle_fragment_and_redirect(tmp_path, monkeypatch, fav_card):
    client, _ = _client(tmp_path, monkeypatch, fav_card)
    r = client.post("/favorites/toggle", data={"rel": "SFC/Gama.zip", "on": "1", "back": "/games"},
                    headers={"X-Fragment": "1"})
    assert 'aria-pressed="true"' in r.text and "<html" not in r.text      # so a estrela nova
    assert _rels(fav_card)[-1] == "SFC/Gama.zip"
    r = client.post("/favorites/toggle", data={"rel": "SFC/Gama.zip", "on": "0", "back": "https://evil.example/"},
                    follow_redirects=False)
    assert r.headers["location"] == "/favorites"                         # nunca volta para fora do app
    assert "SFC/Gama.zip" not in _rels(fav_card)
    r = client.post("/favorites/toggle", data={"rel": "SFC/Sumiu.zip", "on": "0"}, follow_redirects=False)
    assert r.status_code == 303 and "SFC/Sumiu.zip" not in _rels(fav_card)  # tira mesmo sem o jogo no cartao
    assert client.post("/favorites/toggle", data={"rel": "SFC/Sumiu.zip", "on": "1"}).status_code == 404


def test_remove_many_goes_through_preview(tmp_path, monkeypatch, fav_card):
    client, _ = _client(tmp_path, monkeypatch, fav_card)
    r = client.post("/favorites/remove", data={"rel": ["SFC/Alfa.zip", "SFC/Beta.zip"]})
    assert "O que vai mudar" in r.text and len(_rels(fav_card)) == 3        # previa: nada gravado
    client.post("/favorites/remove", data={"rel": ["SFC/Alfa.zip", "SFC/Beta.zip"], "confirm": "1"})
    assert _rels(fav_card) == ["SFC/Sumiu.zip"]


def test_clean_removes_only_broken(tmp_path, monkeypatch, fav_card):
    client, _ = _client(tmp_path, monkeypatch, fav_card)
    assert "O que vai mudar" in client.post("/favorites/clean").text
    client.post("/favorites/clean", data={"confirm": "1"})
    assert _rels(fav_card) == ["SFC/Alfa.zip", "SFC/Beta.zip"]


def test_search_and_grid_star(tmp_path, monkeypatch, fav_card):
    client, _ = _client(tmp_path, monkeypatch, fav_card)
    html = client.get("/favorites?q=gam").text
    results = html[html.index('id="fav-results"'):html.index('id="fav-recent"')]
    assert "Gama" in results and "Alfa" not in results
    assert 'value="/favorites?q=gam"' in results                          # volta para a mesma busca
    grid = client.get("/games?system=SFC").text
    assert grid.count('class="rb-star"') == 4                             # uma estrela por jogo
    assert len(re.findall(r'aria-pressed="true"', grid)) >= 2             # Alfa e Beta favoritos


def test_topbar_shows_card_in_use_and_test_badge(tmp_path, monkeypatch, fav_card):
    client, _ = _client(tmp_path, monkeypatch, fav_card)
    html = client.get("/games").text
    top = html[html.index('class="rb-topbar"'):html.index("</header>")]
    assert f"<strong class=\"rb-topbar__card-name\">{fav_card.name}</strong>" in top
    assert str(fav_card) in top and "Cartão de teste" not in top          # cartao comum: sem selo
    (fav_card / ".retrobox-teste").write_text("x")
    html = client.get("/favorites").text
    assert "Cartão de teste" in html[:html.index("</header>")]           # marcador: selo no topo
    assert "só tem uma amostra das ROMs" in html                           # e explica os favoritos quebrados


def test_card_inside_app_data_counts_as_test(tmp_path, monkeypatch, fav_card):
    import shutil
    inside = tmp_path / "data" / "sandbox-card"
    shutil.copytree(fav_card, inside)
    client, _ = _client(tmp_path, monkeypatch, inside)
    html = client.get("/games").text
    assert "Cartão de teste" in html[:html.index("</header>")]
