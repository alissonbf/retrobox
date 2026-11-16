"""Padroes (templates/_patterns.html): estrutura e regras de comportamento."""

from types import SimpleNamespace as NS

import pytest

from retrobox import web


@pytest.fixture(scope="module")
def p():
    # o mesmo ambiente Jinja do app (autoescape ligado)
    return web.templates.env.get_template("_patterns.html").module


def plan(changes=(), errors=(), warnings=()):
    return NS(changes=[NS(action=a, rel=r, desc=d) for a, r, d in changes], errors=list(errors), warnings=list(warnings))


def test_changes_preview_says_nothing_was_written(p):
    html = str(p.changes(plan([("criar", "SFC/a.zip", "ROM"), ("criar", "SFC/images/a.png", ""), ("editar", "SFC/filelist.csv", "+1")])))
    assert "Prévia" in html and "nada foi gravado ainda" in html
    assert "3 mudanças" in html
    assert "+ 2 criar" in html and "✎ 1 editar" in html          # resumo por tipo
    assert html.count('class="rb-change"') == 3
    assert "rb-badge--success" in html                           # criar = sucesso
    assert "+ criar" in html                                     # simbolo + palavra, nao so cor


def test_changes_errors_block_and_limit(p):
    html = str(p.changes(plan(errors=["ROM invalida"])))
    assert "Não dá para aplicar" in html and 'role="alert"' in html and "rb-change\"" not in html
    many = plan([("excluir", f"GB/{i}.gb", "") for i in range(5)])
    html = str(p.changes(many, limit=2))
    assert html.count('class="rb-change"') == 2 and "mais 3 mudanças" in html
    assert "rb-badge--danger" in html


def test_changes_escapes_file_names(p):
    html = str(p.changes(plan([("criar", "SFC/<script>.zip", "")])))
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_destructive_actions(p):
    safe = str(p.actions("Aplicar", "/back"))
    assert "rb-btn--danger" not in safe and "autofocus" not in safe and "required" not in safe
    danger = str(p.actions("Excluir", "/back", danger=True))
    assert "rb-btn--danger" in danger and "autofocus" in danger   # foco comeca em Cancelar
    hard = str(p.actions("Apagar de vez", "/back", danger=True, irreversible=True))
    assert 'type="checkbox" required' in hard
    assert "restaurar" in str(p.danger_notice("Excluir 1"))
    assert "Não dá para desfazer" in str(p.danger_notice("Apagar", reversible=False))


def test_game_tile(p):
    g = NS(system="SFC", display="Chrono", favorite=True, in_list=False)
    html = str(p.game_tile(g, "/game/SFC/x.zip", "/cover/SFC/x.png"))
    assert 'src="/cover/SFC/x.png"' in html and "Favorito" in html and "fora da lista" in html
    html = str(p.game_tile(NS(system="GB", display="Tetris", favorite=False, in_list=True), "/g"))
    assert "sem capa" in html and "Favorito" not in html and "fora da lista" not in html


def test_empty_state_and_header(p):
    html = str(p.empty_state("Nada", "Explica.", "/add", "Adicionar"))
    assert "rb-empty" in html and 'href="/add"' in html and 'aria-hidden="true"' in html
    assert "rb-btn" not in str(p.empty_state("Nada", "Explica."))
    assert "rb-page-header__back" in str(p.page_header("Editar", back="/games"))
    assert "rb-page-header__actions" not in str(p.page_header("Jogos"))
