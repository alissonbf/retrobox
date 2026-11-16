"""Cria um "cartao de teste" so com as listas e configs do cartao real (sem ROMs).

Uso: python scripts/make_sandbox.py <copia-do-cartao> [destino]
Padrao do destino: data/sandbox-card
"""

import shutil
import sys
from pathlib import Path

from retrobox.systems import SYSTEMS


def main() -> None:
    src = Path(sys.argv[1]).expanduser()
    dst = Path(sys.argv[2] if len(sys.argv) > 2 else "data/sandbox-card")
    if dst.exists():
        shutil.rmtree(dst)
    (dst / "cubegm" / "cores").mkdir(parents=True)
    for rel in ["cubegm/allfiles.lst", "cubegm/cores/config.xml", "cubegm/cores/filelist.xml"]:
        if (src / rel).is_file():
            shutil.copy2(src / rel, dst / rel)
    for folder in SYSTEMS:
        d = src / folder
        if not d.is_dir():
            continue
        (dst / folder / "images").mkdir(parents=True)
        if (d / "filelist.csv").is_file():
            shutil.copy2(d / "filelist.csv", dst / folder / "filelist.csv")
        if folder == "MAME":  # nomes de arcade conhecidos (arquivos vazios)
            for p in d.iterdir():
                if p.suffix.lower() in (".zip", ".fba"):
                    (dst / folder / p.name).touch()
    print(f"Cartao de teste criado em {dst.resolve()}")


if __name__ == "__main__":
    main()
