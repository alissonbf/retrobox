"""Gera a capa no formato que o frontend icube usa: PNG 320x240, RGB 8 bits, sem alfa."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageOps

SIZE = (320, 240)
MODES = ("crop", "fit")


def make_cover(src: bytes | Path, mode: str = "crop", background=(0, 0, 0)) -> bytes:
    """Converte qualquer imagem em PNG 320x240.

    mode="crop": preenche toda a tela e corta as sobras (centralizado).
    mode="fit":  mostra a imagem inteira, com faixas da cor `background`.
    """
    if mode not in MODES:
        raise ValueError(f"modo invalido: {mode}")
    raw = src.read_bytes() if isinstance(src, Path) else src
    with Image.open(io.BytesIO(raw)) as im:
        im.seek(0)  # primeiro quadro de GIF/WebP animado
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            flat = Image.new("RGB", im.size, background)
            flat.paste(im, mask=im.getchannel("A"))
            im = flat
        else:
            im = im.convert("RGB")

        if mode == "crop":
            out = ImageOps.fit(im, SIZE, Image.Resampling.LANCZOS)
        else:
            out = Image.new("RGB", SIZE, background)
            im = ImageOps.contain(im, SIZE, Image.Resampling.LANCZOS)
            out.paste(im, ((SIZE[0] - im.width) // 2, (SIZE[1] - im.height) // 2))

    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()
