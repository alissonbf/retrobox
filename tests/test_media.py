import importlib
import io
import re
import subprocess

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from retrobox import media
from retrobox.card import Card

from conftest import png_bytes

HAS_FFMPEG = media.ffmpeg_path() is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg nao instalado")


def _ff(*args):
    subprocess.run([media.ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def test_text_encodings():
    assert media.text_to_utf8("Ação, coração".encode("cp1252"))[0].decode() == "Ação, coração"
    assert media.text_to_utf8("天才少年，他叫张若尘。".encode("gbk"))[0].decode() == "天才少年，他叫张若尘。"
    assert media.text_to_utf8("Olá".encode("utf-16")) == ("Olá".encode(), "UTF-16")
    assert media.text_to_utf8(b"\xef\xbb\xbfabc") == (b"abc", "UTF-8 com BOM")


def test_photo_tested_formats_go_as_is(tmp_path):
    """JPEG, PNG e BMP abrem no aparelho (ate 4000x3000): vao como estao."""
    src = tmp_path / "f.png"
    Image.new("RGBA", (4000, 1000), (1, 2, 3, 100)).save(src)
    p = media.prepare("Photo", "Minha Foto.png", src, tmp_path / "out")
    assert p.name == "Minha Foto.png" and p.path == src and not p.error
    j = tmp_path / "g.jpeg"
    Image.new("RGB", (4000, 3000)).save(j, "JPEG")
    p = media.prepare("Photo", "Grande.jpeg", j, tmp_path / "out")
    assert p.name == "Grande.jpg" and p.path == j                      # mesma imagem, extensao padrao
    bad = tmp_path / "falsa.jpg"
    bad.write_bytes(b"nao e imagem")
    assert media.prepare("Photo", "falsa.jpg", bad, tmp_path / "out").error


def test_photo_other_formats_and_exif_rotation_are_converted(tmp_path):
    src = tmp_path / "f.webp"
    Image.new("RGBA", (4000, 1000), (1, 2, 3, 100)).save(src, "WEBP")
    p = media.prepare("Photo", "Minha Foto.webp", src, tmp_path / "out")
    assert p.name == "Minha Foto.jpg" and not p.error
    im = Image.open(p.path)
    assert im.format == "JPEG" and im.size == (1280, 320)
    # foto "deitada" com a rotacao so no EXIF: e girada (o aparelho pode nao respeitar o EXIF)
    rot = tmp_path / "celular.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (400, 300)).save(rot, "JPEG", exif=exif)
    p = media.prepare("Photo", "Celular.jpg", rot, tmp_path / "out2")
    assert p.path != rot and Image.open(p.path).size == (300, 400) and "EXIF" in p.notes[0]


def test_media_names_lose_accents(tmp_path):
    src = tmp_path / "a.mp3"
    src.write_bytes(b"ID3x")
    p = media.prepare("Music", "Canção de Ação.mp3", src, tmp_path / "o")
    assert p.name == "Cancao de Acao.mp3" and "sem acentos" in p.notes[0]
    assert media.media_stem("Pokémon: Edição 天") == "Pokemon Edicao 天"   # outros caracteres ficam
    assert not media.prepare("Music", "Sem acento.mp3", src, tmp_path / "o").notes


def test_rejects_wrong_format(tmp_path):
    src = tmp_path / "x"
    src.write_bytes(b"abc")
    assert media.prepare("Music", "x.exe", src, tmp_path / "o").error
    assert media.prepare("Ebook", "x.pdf", src, tmp_path / "o").error
    (tmp_path / "vazio").write_bytes(b"")
    assert media.prepare("Music", "a.mp3", tmp_path / "vazio", tmp_path / "o").error


@needs_ffmpeg
def test_video_and_audio_conversion(tmp_path):
    _ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=60:duration=1", "-f", "lavfi", "-i",
        "sine=duration=1", "-c:v", "mpeg4", "-c:a", "pcm_s16le", "-shortest", str(tmp_path / "v.avi"))
    _ff("-f", "lavfi", "-i", "sine=duration=1", "-c:a", "libvorbis", str(tmp_path / "a.ogg"))
    v = media.prepare("Movie", "Filme.avi", tmp_path / "v.avi", tmp_path / "o1")
    assert v.name == "Filme.mp4" and not v.error and "maior que a tela (1280×720)" in v.notes[0]
    info = subprocess.run([media.ffmpeg_path(), "-hide_banner", "-i", str(v.path)], capture_output=True, text=True).stderr
    assert "h264" in info and "640x360" in info and "aac" in info
    # Music: OGG toca no aparelho, vai como esta. BGM (menu): so MP3, converte.
    o = media.prepare("Music", "Tema.ogg", tmp_path / "a.ogg", tmp_path / "o4")
    assert o.name == "Tema.ogg" and o.path == tmp_path / "a.ogg"
    a = media.prepare("BGM", "Tema.ogg", tmp_path / "a.ogg", tmp_path / "o2")
    assert a.name == "Tema.mp3" and a.path.read_bytes()[:3] in (b"ID3", b"\xff\xfb", b"\xff\xf3")
    # Music mantem mp3 como esta
    m = media.prepare("Music", "Tema.mp3", a.path, tmp_path / "o3")
    assert m.path == a.path and not m.notes


def test_card_plans(tmp_path, card):
    (card / "Music").mkdir()
    (card / "Music" / "Velha.mp3").write_bytes(b"ID3x")
    (card / "Music" / "Outra.flac").write_bytes(b"fLaC")
    c = Card(card)
    assert [f.name for f in media.list_media(c, "Music")] == ["Outra.flac", "Velha.mp3"]

    p = media.plan_rename(c, "Music/Velha.mp3", "Nova: faixa")
    assert p.changes[0].dst == "Music/Nova faixa.mp3"
    c.apply(p, tmp_path / "bk", tmp_path / "trash")
    assert (card / "Music" / "Nova faixa.mp3").exists()
    assert media.plan_rename(c, "Music/Nova faixa.mp3", "Outra").ok  # Outra.flac tem outra extensao
    assert not media.plan_rename(c, "Music/Nova faixa.mp3", "Nova faixa").ok  # nada mudou
    assert not media.plan_rename(c, "SFC/Old.zip", "x").ok

    assert not media.plan_to_bgm(c, "Music/Outra.flac").ok
    p = media.plan_to_bgm(c, "Music/Nova faixa.mp3")
    c.apply(p, tmp_path / "bk", tmp_path / "trash")
    assert (card / "BGM" / "Nova faixa.mp3").read_bytes() == b"ID3x"
    assert not media.plan_to_bgm(c, "Music/Nova faixa.mp3").ok  # ja esta no menu

    p = media.plan_delete(c, ["Music/Outra.flac"])
    c.apply(p, tmp_path / "bk", tmp_path / "trash")
    assert not (card / "Music" / "Outra.flac").exists()
    c.apply(c.plan_restore(p.trash_dir), tmp_path / "bk", tmp_path / "trash")
    assert (card / "Music" / "Outra.flac").exists()
    assert not media.plan_delete(c, ["cubegm/allfiles.lst"]).ok


def test_media_routes(tmp_path, monkeypatch, card):
    monkeypatch.setenv("RETROBOX_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("RETROBOX_CARD", str(card))
    import retrobox.web as web
    importlib.reload(web)
    client = TestClient(web.app)

    assert "Enviar fotos" in client.get("/media?cat=Photo").text
    assert client.get("/media?cat=Nada").status_code == 404

    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), (200, 0, 0)).save(buf, "PNG")
    r = client.post("/media/Photo/upload", files=[("files", ("Praia.png", buf.getvalue(), "image/png")),
                                                   ("files", ("doc.pdf", b"%PDF", "application/pdf"))],
                    data={"convert": "1"})
    assert "Photo/Praia.png" in r.text and "doc.pdf" in r.text  # PNG vai como esta; pdf vira aviso
    job = re.search(r'name="job" value="([^"]+)"', r.text).group(1)
    client.post("/media/Photo/upload", data={"job": job, "confirm": "1"})
    assert Image.open(card / "Photo" / "Praia.png").size == (3000, 2000)

    assert client.get("/media/thumb", params={"rel": "Photo/Praia.png"}).headers["content-type"] == "image/jpeg"
    assert client.get("/media/file", params={"rel": "Photo/Praia.png"}).status_code == 200
    assert client.get("/media/file", params={"rel": "cubegm/setting.xml"}).status_code == 404
    assert client.get("/media/file", params={"rel": "Photo/../SFC/Old.zip"}).status_code == 404

    r = client.post("/media/Ebook/upload", files={"files": ("Livro.txt", "Ação".encode("cp1252"), "text/plain")})
    job = re.search(r'name="job" value="([^"]+)"', r.text).group(1)
    client.post("/media/Ebook/upload", data={"job": job, "confirm": "1"})
    assert (card / "Ebook" / "Livro.txt").read_text("utf-8") == "Ação"

    client.post("/media/rename", data={"rel": "Ebook/Livro.txt", "stem": "Meu Livro", "confirm": "1"})
    assert (card / "Ebook" / "Meu Livro.txt").exists()
    client.post("/media/delete", data={"rel": ["Ebook/Meu Livro.txt"], "confirm": "1"})
    assert not (card / "Ebook" / "Meu Livro.txt").exists()


@needs_ffmpeg
def test_video_goes_as_is_only_when_the_device_plays_it(tmp_path):
    base = ["-f", "lavfi", "-i", "testsrc=size=640x480:rate=30:duration=1", "-f", "lavfi", "-i", "sine=duration=1",
            "-shortest", "-pix_fmt", "yuv420p"]
    _ff(*base, "-c:v", "libx264", "-c:a", "aac", str(tmp_path / "ok.mp4"))
    _ff(*base, "-c:v", "libx264", "-c:a", "libmp3lame", str(tmp_path / "ok.mkv"))
    _ff(*base, "-c:v", "libx265", "-c:a", "aac", str(tmp_path / "hevc.mp4"))
    p = media.prepare("Movie", "Ok.mp4", tmp_path / "ok.mp4", tmp_path / "o1")
    assert p.path == tmp_path / "ok.mp4" and "sem converter" in p.notes[0]
    p = media.prepare("Movie", "Ok.mkv", tmp_path / "ok.mkv", tmp_path / "o2")
    assert p.name == "Ok.mkv" and p.path == tmp_path / "ok.mkv"
    p = media.prepare("Movie", "Novo.mp4", tmp_path / "hevc.mp4", tmp_path / "o3")
    assert p.path != tmp_path / "hevc.mp4" and "H.265" in p.notes[0]
    info = subprocess.run([media.ffmpeg_path(), "-hide_banner", "-i", str(p.path)], capture_output=True, text=True).stderr
    assert "h264" in info
    # sem converter, a pedido: vai como esta, com o aviso
    p = media.prepare("Movie", "Novo.mp4", tmp_path / "hevc.mp4", tmp_path / "o4", convert=False)
    assert p.path == tmp_path / "hevc.mp4" and "pode não tocar" in p.notes[0]


def test_video_problems_rules():
    VI = media.VideoInfo
    assert media.video_problems(".mp4", VI("h264", 640, 480, "aac")) == []
    assert media.video_problems(".avi", VI("mpeg4", 320, 240, "mp3")) == []
    assert media.video_problems(".mp4", VI("h264", 640, 480, None)) == []          # sem audio
    assert any("H.265" in x for x in media.video_problems(".mp4", VI("hevc", 640, 480, "aac")))
    assert any("maior" in x for x in media.video_problems(".mp4", VI("h264", 1080, 1920, "aac")))
    assert any("ac3" in x for x in media.video_problems(".mkv", VI("h264", 640, 480, "ac3")))
    assert any(".mov" in x for x in media.video_problems(".mov", VI("h264", 640, 480, "aac")))
    assert media.video_problems(".mp4", None) == ["não consegui ler o vídeo"]


def test_rename_loses_accents(tmp_path, card):
    (card / "Music").mkdir()
    (card / "Music" / "Velha.mp3").write_bytes(b"ID3x")
    p = media.plan_rename(Card(card), "Music/Velha.mp3", "Canção")
    assert p.changes[0].dst == "Music/Cancao.mp3" and "sem acentos" in p.changes[0].desc
