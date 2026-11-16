"""Midia do cartao: Music, BGM (musica do menu), Movie, Photo e Ebook.

Testado no aparelho (notas/diagnostico-hardware.md, arquivos RB-TESTE):
- video: MP4 H.264+AAC, MKV H.264+MP3 e AVI MPEG-4+MP3 tocam (640x480); H.265 toca SO O SOM;
- musica: MP3, OGG Vorbis, FLAC, WAV e M4A tocam;
- foto: JPEG (ate 4000x3000), PNG e BMP abrem;
- ebook: o leitor detecta UTF-8 (com ou sem BOM), Windows-1252 e GBK;
- nomes de arquivo com acento aparecem, mas desalinham o texto da lista.
O menu (rkgame) toca a pasta BGM/ so em MP3 (nao testado com outros formatos). Tela: 640x480.

Regra do envio: converter so o que o aparelho nao abre (ou o que nao foi testado).
"""

from __future__ import annotations

import io
import shutil
import subprocess
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePath

from PIL import Image, ImageOps

from .card import Card, Change, Plan, sanitize_stem

SCREEN = (640, 480)
PHOTO_MAX = (1280, 960)  # 2x a tela: nitido e leve


@dataclass(frozen=True)
class Category:
    folder: str
    label: str
    keep: tuple[str, ...]      # extensoes gravadas como estao
    convert: tuple[str, ...]   # extensoes aceitas que precisam (ou podem) ser convertidas
    hint: str


CATEGORIES: dict[str, Category] = {c.folder: c for c in [
    Category("Music", "Música", (".mp3", ".ogg", ".flac", ".wav", ".aac", ".m4a"),
             (".opus", ".wma", ".ape", ".mp4", ".webm"),
             "MP3, OGG, FLAC, WAV e M4A vão como estão (testados no aparelho); outros formatos viram MP3."),
    Category("BGM", "Música do menu", (".mp3",), (".flac", ".wav", ".aac", ".m4a", ".ogg", ".opus", ".wma", ".ape"),
             "O menu só toca MP3; outros formatos são convertidos."),
    Category("Movie", "Vídeos", (".mp4", ".mkv", ".avi"), (".mov", ".flv", ".webm", ".ts", ".m2ts", ".mpg",
                                                            ".mpeg", ".wmv", ".3gp", ".rmvb", ".m4v"),
             "Vídeos H.264 ou MPEG-4 de até 640×480 (MP4, MKV, AVI) vão como estão. O resto é convertido para "
             "MP4 H.264 640×480, inclusive H.265 (no aparelho, toca só o som)."),
    Category("Photo", "Fotos", (".jpg", ".jpeg", ".png", ".bmp"), (".gif", ".webp", ".tif", ".tiff", ".heic"),
             "JPEG, PNG e BMP vão como estão (até fotos grandes abrem no aparelho). Outros formatos viram JPEG."),
    Category("Ebook", "Ebooks", (), (".txt",),
             "Só .txt. O texto é convertido para UTF-8 (acentos corretos)."),
]}

PREVIEW = {".mp3": "audio", ".wav": "audio", ".flac": "audio", ".aac": "audio", ".m4a": "audio", ".ogg": "audio",
           ".mp4": "video", ".mkv": "video", ".avi": "video",
           ".jpg": "image", ".jpeg": "image", ".png": "image", ".bmp": "image", ".txt": "text"}

# Video que o aparelho toca como esta (testado): codec de video, de audio e tamanho maximo
VIDEO_OK = {"h264", "mpeg4"}
AUDIO_OK = {"aac", "mp3"}


def media_stem(stem: str) -> str:
    """Nome de arquivo de midia: seguro para o cartao e SEM ACENTOS (no aparelho, acento desalinha a lista).
    "Canção de Ação" -> "Cancao de Acao". Outros caracteres (ex.: chines) ficam."""
    s = unicodedata.normalize("NFKD", sanitize_stem(stem))
    return unicodedata.normalize("NFC", "".join(ch for ch in s if not unicodedata.combining(ch))).strip()


@dataclass
class MediaFile:
    rel: str
    size: int
    mtime: float

    @property
    def name(self) -> str:
        return PurePath(self.rel).name

    @property
    def stem(self) -> str:
        return PurePath(self.rel).stem

    @property
    def ext(self) -> str:
        return PurePath(self.rel).suffix.lower()

    @property
    def preview(self) -> str | None:
        return PREVIEW.get(self.ext)

    @property
    def date(self) -> str:
        return datetime.fromtimestamp(self.mtime).strftime("%d/%m/%Y")


@dataclass
class Prepared:
    """Arquivo pronto para ir ao cartao (ja convertido, numa pasta temporaria)."""
    original: str
    name: str = ""
    path: Path | None = None
    notes: list[str] = field(default_factory=list)
    error: str | None = None


# --------------------------------------------------------------------------- ffmpeg

def ffmpeg_path() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _run_ffmpeg(args: list[str], timeout: int = 3600) -> None:
    exe = ffmpeg_path()
    if not exe:
        raise RuntimeError("ffmpeg não encontrado")
    r = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", *args],
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "falha no ffmpeg").strip().splitlines()[-1][:300])


@dataclass
class VideoInfo:
    vcodec: str
    width: int
    height: int
    acodec: str | None


def video_info(src: Path) -> VideoInfo | None:
    """Codec e tamanho do primeiro video (lidos da saida do `ffmpeg -i`, sem precisar de ffprobe)."""
    exe = ffmpeg_path()
    if not exe:
        return None
    r = subprocess.run([exe, "-hide_banner", "-i", str(src)], capture_output=True, text=True, timeout=120)
    video = audio = None
    for ln in r.stderr.splitlines():
        if "Stream #" not in ln:
            continue
        if video is None and " Video: " in ln and "attached pic" not in ln:
            m = re.search(r"Video: (\w+).*?, (\d{2,5})x(\d{2,5})", ln)
            if m:
                video = (m.group(1), int(m.group(2)), int(m.group(3)))
        elif audio is None and " Audio: " in ln:
            m = re.search(r"Audio: (\w+)", ln)
            audio = m.group(1) if m else None
    if not video:
        return None
    return VideoInfo(video[0], video[1], video[2], audio)


def video_problems(ext: str, info: VideoInfo | None) -> list[str]:
    """Por que o video precisa ser convertido (lista vazia = vai como esta)."""
    if info is None:
        return ["não consegui ler o vídeo"]
    out = []
    if ext not in CATEGORIES["Movie"].keep:
        out.append(f"formato {ext} não testado no aparelho")
    if info.vcodec == "hevc":
        out.append("vídeo em H.265: no aparelho toca só o som")
    elif info.vcodec not in VIDEO_OK:
        out.append(f"vídeo em {info.vcodec}, não testado no aparelho")
    if info.width > SCREEN[0] or info.height > SCREEN[1]:
        out.append(f"maior que a tela ({info.width}×{info.height})")
    if info.acodec and info.acodec not in AUDIO_OK:
        out.append(f"áudio em {info.acodec}, não testado no aparelho")
    return out


def photo_needs_rotation(path: Path) -> bool:
    """Foto de celular "deitada" com a rotacao so no EXIF: o aparelho pode nao girar (nao testado)."""
    try:
        with Image.open(path) as im:
            return im.getexif().get(0x0112, 1) not in (0, 1)
    except Exception:
        return False


def to_mp3(src: Path, dst: Path) -> None:
    _run_ffmpeg(["-i", str(src), "-vn", "-map_metadata", "0", "-c:a", "libmp3lame", "-q:a", "2", str(dst)])


def to_mp4(src: Path, dst: Path) -> None:
    w, h = SCREEN
    vf = (f"scale='min({w},iw)':'min({h},ih)':force_original_aspect_ratio=decrease,"
          "scale=trunc(iw/2)*2:trunc(ih/2)*2,fps='min(30,source_fps)'")
    _run_ffmpeg(["-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-vf", vf,
                 "-c:v", "libx264", "-profile:v", "main", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart", str(dst)])


# --------------------------------------------------------------------------- conversoes

def photo_to_jpeg(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as im:
        im.seek(0)
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            flat = Image.new("RGB", im.size, (0, 0, 0))
            flat.paste(im, mask=im.getchannel("A"))
            im = flat
        else:
            im = im.convert("RGB")
        im.thumbnail(PHOTO_MAX, Image.Resampling.LANCZOS)
        out = io.BytesIO()
        im.save(out, "JPEG", quality=88, optimize=True, progressive=False)
        return out.getvalue()


def text_to_utf8(data: bytes) -> tuple[bytes, str]:
    """Detecta a codificacao do .txt e devolve (utf-8, codificacao original)."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:], "UTF-8 com BOM"
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16").encode("utf-8"), "UTF-16"
    for enc, label in (("utf-8", "UTF-8"), ("gb18030", "GBK"), ("cp1252", "Windows-1252")):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        if enc == "gb18030" and not _looks_cjk(text):
            continue  # bytes latinos decodificam como GBK "valido" por acaso
        return text.encode("utf-8"), label
    return data.decode("latin-1").encode("utf-8"), "Latin-1"


def _looks_cjk(text: str) -> bool:
    """GBK de verdade tem ideogramas entre ideogramas/pontuacao; texto latino lido como GBK
    produz ideogramas no meio de palavras ('Ação' -> 'A玢o')."""
    sample = text[:4000]
    cjk = inword = 0
    for i, ch in enumerate(sample):
        if "一" <= ch <= "鿿":
            cjk += 1
            prev = sample[i - 1] if i else " "
            nxt = sample[i + 1] if i + 1 < len(sample) else " "
            if (prev.isascii() and prev.isalpha()) or (nxt.isascii() and nxt.isalpha()):
                inword += 1
    high = sum(1 for ch in sample if ord(ch) > 127)
    if high == 0:
        return True
    return cjk / high > 0.5 and inword / max(1, cjk) < 0.2


def prepare(cat: str, original: str, src: Path, workdir: Path, convert: bool = True) -> Prepared:
    """Valida e, se preciso, converte um arquivo enviado. O resultado fica em `workdir`.
    convert=False (so videos): envia como esta mesmo que o aparelho talvez nao toque."""
    c = CATEGORIES[cat]
    p = Prepared(original=original)
    raw_stem = PurePath(original).stem
    stem = media_stem(raw_stem) or "arquivo"
    if stem != sanitize_stem(raw_stem):
        p.notes.append(f"Nome sem acentos: “{stem}” (no aparelho, acento desalinha a lista).")
    ext = PurePath(original).suffix.lower()
    if ext not in c.keep + c.convert:
        p.error = f"Formato {ext or '(sem extensão)'} não é aceito em {c.label}."
        return p
    if src.stat().st_size == 0:
        p.error = "Arquivo vazio."
        return p
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        if cat == "Photo":
            _prepare_photo(p, ext, stem, src, workdir)
        elif cat == "Ebook":
            data, enc = text_to_utf8(src.read_bytes())
            p.name = stem + ".txt"
            p.path = workdir / p.name
            p.path.write_bytes(data)
            if enc not in ("UTF-8",):
                p.notes.append(f"Convertido de {enc} para UTF-8.")
        elif cat == "Movie":
            _prepare_video(p, ext, stem, src, workdir, convert)
        elif ext in c.keep:
            p.name, p.path = stem + ext, src
        elif not ffmpeg_path():
            p.error = "Precisa converter, mas o ffmpeg não está instalado (sudo apt install ffmpeg)."
        else:
            p.name = stem + ".mp3"
            p.path = workdir / p.name
            to_mp3(src, p.path)
            p.notes.append(f"Convertido de {ext} para MP3.")
    except Exception as e:  # imagem/arquivo invalido ou falha do ffmpeg
        p.error = f"Não consegui converter: {e}"
        p.path = None
    return p


def _prepare_photo(p: Prepared, ext: str, stem: str, src: Path, workdir: Path) -> None:
    if ext in CATEGORIES["Photo"].keep and not photo_needs_rotation(src):
        with Image.open(src) as im:  # confere que e mesmo uma imagem
            im.verify()
        p.name = stem + (".jpg" if ext == ".jpeg" else ext)
        p.path = src
        p.notes.append("Enviada como está.")
        return
    p.name = stem + ".jpg"
    p.path = workdir / p.name
    p.path.write_bytes(photo_to_jpeg(src.read_bytes()))
    p.notes.append("Girada conforme o EXIF e salva em JPEG." if ext in CATEGORIES["Photo"].keep
                   else f"Convertida de {ext} para JPEG (até 1280×960).")


def _prepare_video(p: Prepared, ext: str, stem: str, src: Path, workdir: Path, convert: bool) -> None:
    keep = ext in CATEGORIES["Movie"].keep
    if not ffmpeg_path():
        if keep:
            p.name, p.path = stem + ext, src
            p.notes.append("ffmpeg não instalado: enviado sem verificar o vídeo.")
        else:
            p.error = "Precisa converter, mas o ffmpeg não está instalado (sudo apt install ffmpeg)."
        return
    info = video_info(src)
    problems = video_problems(ext, info)
    if keep and (not problems or not convert):
        p.name, p.path = stem + ext, src
        if not problems:
            p.notes.append(f"Já toca no aparelho ({info.vcodec} {info.width}×{info.height}): enviado sem converter.")
        else:
            p.notes.append("Enviado sem converter, a pedido; pode não tocar: " + "; ".join(problems) + ".")
        return
    p.name = stem + ".mp4"
    p.path = workdir / p.name
    to_mp4(src, p.path)
    p.notes.append("Convertido para MP4 H.264 640×480: " + "; ".join(problems) + ".")


# --------------------------------------------------------------------------- cartao

def is_media_path(rel: str) -> bool:
    parts = PurePath(rel).parts
    return len(parts) == 2 and parts[0] in CATEGORIES and ".." not in parts and not parts[1].startswith(".")


def list_media(card: Card, cat: str) -> list[MediaFile]:
    d = card.root / cat
    if not d.is_dir():
        return []
    out = []
    for p in d.iterdir():
        if p.is_file() and not p.name.startswith("."):
            st = p.stat()
            out.append(MediaFile(f"{cat}/{p.name}", st.st_size, st.st_mtime))
    return sorted(out, key=lambda m: m.name.lower())


def media_summary(card: Card) -> dict[str, tuple[int, int]]:
    out = {}
    for cat in CATEGORIES:
        files = list_media(card, cat)
        out[cat] = (len(files), sum(f.size for f in files))
    return out


def plan_add(card: Card, cat: str, items: list[Prepared], overwrite: bool = False) -> Plan:
    plan = Plan()
    names = set()
    for it in items:
        if it.error or not it.path:
            plan.warnings.append(f"{it.original}: {it.error}")
            continue
        rel = f"{cat}/{it.name}"
        if rel.lower() in names:
            plan.warnings.append(f"{it.original}: nome repetido no envio, ignorado.")
            continue
        names.add(rel.lower())
        exists = (card.root / rel).exists()
        if exists and not overwrite:
            plan.warnings.append(f"{it.original}: já existe {rel} (marque substituir para trocar).")
            continue
        desc = "; ".join(it.notes) or "enviar"
        plan.changes.append(Change(rel, "substituir" if exists else "criar", desc, src=it.path))
    if not plan.changes:
        plan.errors.append("Nenhum arquivo para gravar.")
    return plan


def plan_rename(card: Card, rel: str, new_stem: str) -> Plan:
    plan = Plan()
    if not is_media_path(rel) or not (card.root / rel).is_file():
        plan.errors.append("Arquivo não encontrado.")
        return plan
    stem = media_stem(new_stem)
    if not stem:
        plan.errors.append("Nome vazio.")
        return plan
    cat = PurePath(rel).parts[0]
    dst = f"{cat}/{stem}{PurePath(rel).suffix}"
    if dst == rel:
        plan.errors.append("Nada mudou.")
    elif (card.root / dst).exists():
        plan.errors.append(f"Já existe {dst}.")
    else:
        note = " (sem acentos: no aparelho, acento desalinha a lista)" if stem != sanitize_stem(new_stem) else ""
        plan.changes.append(Change(rel, "renomear", f"→ {PurePath(dst).name}{note}", dst=dst))
    return plan


def plan_delete(card: Card, rels: list[str]) -> Plan:
    plan = Plan()
    for rel in rels:
        if not is_media_path(rel) or not (card.root / rel).is_file():
            plan.errors.append(f"Arquivo inválido: {rel}")
            continue
        plan.changes.append(Change(rel, "excluir", "para a lixeira", trash=True))
    plan.trash_meta = {"kind": "mídia", "system": "",
                       "label": PurePath(rels[0]).name if len(rels) == 1 else f"{len(rels)} arquivos de mídia"}
    if not plan.changes and not plan.errors:
        plan.errors.append("Nenhum arquivo selecionado.")
    return plan


def plan_to_bgm(card: Card, rel: str) -> Plan:
    """Copia uma musica de Music/ para BGM/ (musica do menu). Precisa ser MP3."""
    plan = Plan()
    if not is_media_path(rel) or not rel.startswith("Music/") or not (card.root / rel).is_file():
        plan.errors.append("Música não encontrada.")
        return plan
    if PurePath(rel).suffix.lower() != ".mp3":
        plan.errors.append("O menu só toca MP3. Envie a música pela categoria 'Música do menu' para converter.")
        return plan
    dst = f"BGM/{PurePath(rel).name}"
    if (card.root / dst).exists():
        plan.errors.append("Esta música já está na música do menu.")
        return plan
    plan.changes.append(Change(dst, "criar", "cópia de Music/", src=card.root / rel))
    return plan
