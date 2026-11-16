import importlib
from pathlib import Path

from fastapi.testclient import TestClient

from retrobox.card import Card
from retrobox.settings import load, plan_save, validate_text

REAL = Path(__file__).resolve().parents[2] / "R36s" / "cubegm" / "setting.xml"
SAMPLE = ('<?xml version="1.0" encoding="utf-8" ?> <autorun file="" driver="" /> <autorestore>00</autorestore>\n'
          '<gamemenuhotkey>SELECT+START</gamemenuhotkey> <quicksavehotkey>FN+A</quicksavehotkey>\n'
          '<quickloadhotkey>FN+B</quickloadhotkey> <quicksnaphotkey>FN+START</quicksnaphotkey>\n'
          '<savestatehotkey>DISABLE</savestatehotkey> <config language="9"\n'
          'volume="49" screen="0" light="75" /> <ui name="English"\nfilename="ui_en.cpd" gamelist="0" /> '
          '<ui name="简体中文"\nfilename="ui_cn.cpd" gamelist="1" /> <ui name="Deutsch" filename="ui_de.cpd" gamelist="0" />'
          ' <ui name="Italiano" filename="ui_it.cpd" gamelist="0" /> <ui name="Español" filename="ui_es.cpd" gamelist="0" />'
          ' <ui name="Russian" filename="ui_ru.cpd" gamelist="0" /> <ui name="x" filename="x" gamelist="0" />'
          ' <ui name="y" filename="y" gamelist="0" /> <ui name="z" filename="z" gamelist="0" />'
          ' <ui name="Protuguês" filename="ui_pt.cpd" gamelist="0" />'
          ' <sound> <bgm file="bgm.mp3" /> <effect0\nfile="MoveYesNo.wav" /> </sound>\n')


def _card(card, text=None):
    (card / "cubegm" / "setting.xml").write_bytes((text or SAMPLE).encode())
    return Card(card)


def test_load(card):
    s, err = load(_card(card))
    assert err is None and s.language == 9 and s.language_name == "Português"
    assert (s.volume, s.light, s.autorestore) == (49, 75, "00")
    assert s.hotkeys["gamemenuhotkey"] == "SELECT+START" and s.hotkeys["savestatehotkey"] == "DISABLE"


def test_save_only_touches_values(tmp_path, card):
    c = _card(card)
    s, _ = load(c)
    plan = plan_save(c, 0, 60, 80, "00", dict(s.hotkeys, quicksnaphotkey="DISABLE"))
    assert plan.ok, plan.errors
    c.apply(plan, tmp_path / "bk")
    new = (card / "cubegm" / "setting.xml").read_text("utf-8")
    expected = (SAMPLE.replace('language="9"', 'language="0"').replace('volume="49"', 'volume="60"')
                .replace('light="75"', 'light="80"')
                .replace("<quicksnaphotkey>FN+START<", "<quicksnaphotkey>DISABLE<"))
    assert new == expected
    assert any((tmp_path / "bk").rglob("setting.xml"))
    s2, _ = load(c)
    assert (s2.language, s2.volume, s2.light, s2.hotkeys["quicksnaphotkey"]) == (0, 60, 80, "DISABLE")


def test_validation(card):
    c = _card(card)
    s, _ = load(c)
    assert not plan_save(c, 99, 49, 75, "00", s.hotkeys).ok          # idioma inexistente
    assert not plan_save(c, 9, 120, 75, "00", s.hotkeys).ok          # volume
    assert not plan_save(c, 9, 49, 3, "00", s.hotkeys).ok            # tela apagada
    assert not plan_save(c, 9, 49, 75, "00", dict(s.hotkeys, quickloadhotkey="FN+A")).ok  # conflito
    assert not plan_save(c, 9, 49, 75, "00", dict(s.hotkeys, gamemenuhotkey="POWER")).ok
    assert not plan_save(c, 9, 49, 75, "00", s.hotkeys).ok           # nada mudou
    p = plan_save(c, 9, 49, 75, "00", dict(s.hotkeys, savestatehotkey="FN+X"))
    assert p.ok and any("não foi testado" in w for w in p.warnings)
    assert validate_text("<a/> <b>") is not None


def test_real_file_roundtrip(tmp_path, card):
    if not REAL.is_file():
        return
    original = REAL.read_bytes()
    c = _card(card, original.decode())
    s, _ = load(c)
    assert len(s.languages) == 25 and s.language_name == "Português"
    plan = plan_save(c, s.language, 50, s.light, s.autorestore, s.hotkeys)
    c.apply(plan, tmp_path / "bk")
    new = (card / "cubegm" / "setting.xml").read_bytes()
    assert new == original.replace(b'volume="49"', b'volume="50"')


def test_device_routes(tmp_path, monkeypatch, card):
    _card(card)
    monkeypatch.setenv("RETROBOX_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("RETROBOX_CARD", str(card))
    import retrobox.web as web
    importlib.reload(web)
    client = TestClient(web.app)
    r = client.get("/device")
    assert "Abrir o menu do jogo" in r.text and 'value="9" selected' in r.text
    form = {"language": "9", "volume": "70", "light": "75", "autorestore": "00", "gamemenuhotkey": "SELECT+START",
            "quicksavehotkey": "FN+A", "quickloadhotkey": "FN+B", "quicksnaphotkey": "FN+START",
            "savestatehotkey": "DISABLE"}
    r = client.post("/device", data=form)
    assert "volume: 49 → 70" in r.text
    assert 'volume="49"' in (card / "cubegm" / "setting.xml").read_text()
    client.post("/device", data={**form, "confirm": "1"})
    assert 'volume="70"' in (card / "cubegm" / "setting.xml").read_text()
