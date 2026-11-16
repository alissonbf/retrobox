import copy

import pytest

from retrobox.designtokens import OUTPUT, build_css, contrast_ratio, contrast_report, load, theme_colors


def test_css_is_up_to_date():
    assert OUTPUT.read_text("utf-8") == build_css(), "rode: python scripts/build_tokens.py"


def test_all_contrast_pairs_pass():
    bad = [f"{r['theme']}: {r['fg']} / {r['bg']} = {r['ratio']}" for r in contrast_report() if not r["ok"]]
    assert not bad, bad


def test_both_themes_define_the_same_tokens():
    t = load()
    assert set(t["semantic"]["light"]) == set(t["semantic"]["dark"])


def test_broken_reference_fails_early():
    t = copy.deepcopy(load())
    t["semantic"]["dark"]["color-action"] = "{color.magenta.999}"
    with pytest.raises(KeyError):
        build_css(t)


def test_contrast_math():
    assert round(contrast_ratio("#000000", "#ffffff"), 1) == 21.0
    assert contrast_ratio("#777777", "#777777") == 1.0
    assert theme_colors(load(), "dark")["color-bg"].startswith("#")


def test_semantic_colors_only_reference_primitives():
    """Regra das duas camadas: cor semantica sempre aponta para um primitivo, nunca um hex solto."""
    t = load()
    loose = [f"{th}.{k}={v}" for th in ("light", "dark") for k, v in t["semantic"][th].items()
             if k.startswith("color-") and not (v.startswith("{") and v.endswith("}"))]
    assert not loose, loose
