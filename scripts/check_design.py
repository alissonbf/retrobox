"""Confere o design system inteiro com um comando (DESIGN.md, secao 8.6).

Uso: .venv/bin/python scripts/check_design.py

1. tokens.css esta em dia com tokens.json (sem regravar nada)
2. contraste WCAG nos dois temas
3. testes do sistema: tokens, componentes, padroes, catalogo, telas e governanca
Sai com codigo 1 se algo falhar.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from retrobox import designtokens as dt  # noqa: E402
from retrobox.design import catalog  # noqa: E402

TESTS = ["tests/test_tokens.py", "tests/test_components.py", "tests/test_patterns.py",
         "tests/test_catalog.py", "tests/test_templates.py", "tests/test_governance.py"]


def main() -> int:
    print(f"Design system RetroBox {catalog.VERSION}\n")
    failed = []

    fresh = dt.OUTPUT.read_text("utf-8") == dt.build_css()
    print(f"[{'ok' if fresh else 'FALHOU'}] tokens.css em dia com tokens.json")
    if not fresh:
        print("        rode: .venv/bin/python scripts/build_tokens.py")
        failed.append("tokens")

    report = dt.contrast_report()
    bad = [r for r in report if not r["ok"]]
    worst = min(report, key=lambda r: r["ratio"] / r["min"])
    print(f"[{'ok' if not bad else 'FALHOU'}] contraste: {len(report) - len(bad)}/{len(report)} pares"
          f" (mais justo: {worst['fg']} sobre {worst['bg']}, {worst['theme']}, {worst['ratio']:.2f}:1)")
    for r in bad:
        print(f"        {r['theme']} {r['fg']} sobre {r['bg']}: {r['ratio']:.2f} (mínimo {r['min']})")
    if bad:
        failed.append("contraste")

    print("[..] testes do design system", flush=True)
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", *TESTS], cwd=ROOT)
    if run.returncode:
        failed.append("testes")

    print("\n" + ("Tudo certo." if not failed else f"Falhou: {', '.join(failed)}."))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
