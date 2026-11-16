"""Gera retrobox/static/tokens.css a partir de retrobox/design/tokens.json e confere o contraste.

Uso: python scripts/build_tokens.py
"""

import sys

from retrobox.designtokens import OUTPUT, build_css, contrast_report


def main() -> int:
    OUTPUT.write_text(build_css(), "utf-8")
    print(f"gerado {OUTPUT}")
    bad = [r for r in contrast_report() if not r["ok"]]
    for r in contrast_report():
        mark = "ok " if r["ok"] else "RUIM"
        print(f"  {mark} {r['theme']:5} {r['fg']:22} sobre {r['bg']:22} {r['ratio']:5.2f} (mín. {r['min']})")
    if bad:
        print(f"{len(bad)} par(es) abaixo do contraste mínimo", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
