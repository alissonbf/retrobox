"""Cria um "cartao de teste" a partir da copia do cartao real.

Copia as listas e configs (sem ROMs). Com --amostra N, copia tambem os N primeiros
jogos de cada sistema (exceto PS) com capas, alem de saves, states e listas do menu.

Uso: python scripts/make_sandbox.py <copia-do-cartao> [destino] [--amostra N]
Padrao do destino: data/sandbox-card
"""

import argparse
import shutil
from pathlib import Path

from retrobox.systems import SYSTEMS


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst", nargs="?", default="data/sandbox-card")
    ap.add_argument("--amostra", type=int, default=0, help="jogos por sistema a copiar")
    args = ap.parse_args()
    src, dst = Path(args.src).expanduser(), Path(args.dst)
    if dst.exists():
        shutil.rmtree(dst)
    (dst / "cubegm" / "cores").mkdir(parents=True)
    for rel in ["cubegm/allfiles.lst", "cubegm/favorites.lst", "cubegm/recent.lst",
                "cubegm/cores/config.xml", "cubegm/cores/filelist.xml", "cubegm/setting.xml"]:
        if (src / rel).is_file():
            shutil.copy2(src / rel, dst / rel)

    stems: set[str] = set()
    for folder in SYSTEMS:
        d = src / folder
        if not d.is_dir():
            continue
        (dst / folder / "images").mkdir(parents=True)
        if (d / "filelist.csv").is_file():
            shutil.copy2(d / "filelist.csv", dst / folder / "filelist.csv")
        roms = sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() != ".csv")
        if args.amostra and folder != "PS":
            for p in roms[: args.amostra]:
                shutil.copy2(p, dst / folder / p.name)
                stems.add(p.stem)
                for img in (d / "images").glob(glob_escape(p.stem) + "*.png"):
                    shutil.copy2(img, dst / folder / "images" / img.name)

    if args.amostra:
        for folder in ("Music", "BGM", "Photo", "Ebook"):  # Movie fica de fora (arquivo grande)
            if (src / folder).is_dir():
                shutil.copytree(src / folder, dst / folder)
        (dst / "Movie").mkdir(exist_ok=True)
        for sub in ("saves", "states"):
            base = src / "cubegm" / sub
            for p in base.rglob("*") if base.is_dir() else []:
                if p.is_file() and p.name.split(".")[0] in stems:
                    out = dst / p.relative_to(src)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, out)
    # marcador: o app mostra o selo "Cartao de teste" na barra do topo quando o cartao em uso tem este arquivo
    (dst / ".retrobox-teste").write_text("Cartao de teste criado por scripts/make_sandbox.py (amostra, nao e o cartao real).\n")
    print(f"Cartao de teste criado em {dst.resolve()}")


def glob_escape(s: str) -> str:
    return "".join(f"[{c}]" if c in "[]*?" else c for c in s)


if __name__ == "__main__":
    main()
