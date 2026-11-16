"""Passa o analisador em todas as ROMs de um cartao (ou copia) e resume o resultado.

Uso: .venv/bin/python scripts/varrer_roms.py ../R36s [--sistema GBA] [--mostrar warn]

So le os arquivos; nao muda nada no cartao. Serve para conferir mudancas no analisador:
as ROMs do cartao funcionam no aparelho, entao todo "error" aqui e suspeito de falso positivo.
"""

import argparse
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retrobox.analyze import analyze  # noqa: E402
from retrobox.card import Card  # noqa: E402
from retrobox.systems import SYSTEMS  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cartao", type=Path)
    ap.add_argument("--sistema", action="append", help="so estes sistemas (pode repetir)")
    ap.add_argument("--mostrar", default="error", help="niveis para listar: error, warn ou error,warn")
    args = ap.parse_args()

    card = Card(args.cartao)
    known = card.known_arcade()
    show = set(args.mostrar.split(","))
    totals: dict[str, Counter] = {}
    listed: list[str] = []
    t0 = time.time()
    for code in args.sistema or list(SYSTEMS):
        folder = args.cartao / code
        if not folder.is_dir():
            continue
        c = totals.setdefault(code, Counter())
        for f in sorted(folder.iterdir()):
            if not f.is_file() or f.name.startswith(".") or f.suffix.lower() in (".csv", ".png", ".txt"):
                continue
            a = analyze(f, f.name, known)
            c[a.status] += 1
            if a.status in show:
                msgs = "; ".join(ch.msg for ch in a.checks if ch.level in ("error", "warn"))
                listed.append(f"[{a.status}] {code}/{f.name}: {msgs}")

    print(f"{'sistema':8} {'ok':>6} {'warn':>6} {'error':>6}")
    for code, c in totals.items():
        print(f"{code:8} {c['ok']:6} {c['warn']:6} {c['error']:6}")
    total = sum(totals.values(), Counter())
    print(f"{'TOTAL':8} {total['ok']:6} {total['warn']:6} {total['error']:6}   ({time.time() - t0:.0f} s)")
    if listed:
        print()
        print("\n".join(listed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
