"""Catalogo do design system: a fonte da documentacao viva em /design.

Cada exemplo e um trecho de template (HTML + macros Jinja). A pagina /design RENDERIZA o trecho
e MOSTRA o mesmo trecho como codigo. Assim o exemplo e o codigo nunca discordam: nao ha
uma copia do HTML escrita a mao para ficar desatualizada.

Nos exemplos, `p` e o modulo de padroes (templates/_patterns.html), ja importado.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from textwrap import dedent


@dataclass
class Example:
    label: str
    source: str
    form: bool = False  # envolve num <form> que nao envia (para padroes com botao submit)

    def __post_init__(self):
        self.source = dedent(self.source).strip("\n")


@dataclass
class Entry:
    id: str
    kind: str          # "componente" | "padrao"
    name: str
    summary: str
    use: list[str]
    avoid: list[str]
    examples: list[Example]
    classes: list[str] = field(default_factory=list)  # classes rb- que esta entrada documenta
    macro: str | None = None


PRINCIPLES = [
    ("Mostrar antes de mudar.", "Toda alteração no cartão passa por uma prévia. Fica sempre claro o que é prévia e o que já aconteceu."),
    ("O seguro é o caminho fácil; o destrutivo exige intenção.", "A ação principal nunca é destrutiva. Excluir usa a cor de perigo, pede confirmação e manda para a lixeira."),
    ("Retrô no tempero, legível no prato.", "Personalidade em títulos, molduras, selos e cores. Texto, dados e formulários legíveis, com contraste AA."),
    ("O jogo é a estrela.", "Capas e nomes de jogos têm destaque; a interface recua."),
    ("Funciona com mouse, teclado e tela pequena.", "Foco sempre visível, alvos de clique grandes, temas claro e escuro, cabe em 360 px."),
]


COMPONENTS = [
    Entry(
        "botao", "componente", "Botão",
        "Dispara uma ação. A variante diz o peso da ação; ao clicar, o botão afunda 1 pixel.",
        use=["Uma ação primária por tela (a que a pessoa veio fazer).",
             "Secundária para alternativas; fantasma para cancelar ou voltar.",
             "Perigo só para destruir (excluir, apagar de vez)."],
        avoid=["Para navegar para outra página sem ação: use um link comum.",
               "Dois botões primários lado a lado: escolha um.",
               "Perigo como ação principal da tela (princípio 2)."],
        classes=["rb-btn"],
        examples=[
            Example("Variantes", """
                <button class="rb-btn">Adicionar ao cartão</button>
                <button class="rb-btn rb-btn--secondary">Revisar</button>
                <button class="rb-btn rb-btn--ghost">Cancelar</button>
                <button class="rb-btn rb-btn--danger">Mandar para a lixeira</button>
            """),
            Example("Estados", """
                <button class="rb-btn" disabled>Desabilitado</button>
                <button class="rb-btn" aria-busy="true">Gravando</button>
                <a class="rb-btn rb-btn--secondary" href="#botao">Link com cara de botão</a>
            """),
            Example("Pequeno", """
                <button class="rb-btn rb-btn--sm">Salvar</button>
                <button class="rb-btn rb-btn--sm rb-btn--secondary">Editar</button>
            """),
        ],
    ),
    Entry(
        "campo", "componente", "Campo de formulário",
        "Rótulo + controle + dica ou erro. O erro fica ligado ao campo por aria-describedby.",
        use=["Todo dado que a pessoa digita ou escolhe.",
             "Dica antes (o que esperar); erro depois (o que corrigir)."],
        avoid=["Placeholder no lugar do rótulo: some quando a pessoa digita.",
               "Erro só com cor vermelha, sem texto."],
        classes=["rb-field", "rb-input", "rb-select", "rb-textarea", "rb-check"],
        examples=[
            Example("Texto com dica", """
                <div class="rb-field">
                  <label class="rb-field__label" for="ex-nome">Nome do jogo</label>
                  <input class="rb-input" id="ex-nome" value="Super Mario World" aria-describedby="ex-nome-dica">
                  <span class="rb-field__hint" id="ex-nome-dica">Aparece no menu do aparelho.</span>
                </div>
            """),
            Example("Com erro", """
                <div class="rb-field">
                  <label class="rb-field__label" for="ex-arq">Arquivo</label>
                  <input class="rb-input" id="ex-arq" value="mario/world.zip" aria-invalid="true" aria-describedby="ex-arq-erro">
                  <span class="rb-field__error" id="ex-arq-erro">Use só letras, números, espaço, ponto e hífen.</span>
                </div>
            """),
            Example("Lista, texto longo e caixas", """
                <div class="rb-field">
                  <label class="rb-field__label" for="ex-sis">Sistema</label>
                  <select class="rb-select" id="ex-sis"><option>SFC (Super Nintendo)</option><option>GBA</option></select>
                </div>
                <div class="rb-field">
                  <label class="rb-field__label" for="ex-obs">Observação</label>
                  <textarea class="rb-textarea" id="ex-obs">Tradução PT-BR</textarea>
                </div>
                <label class="rb-check"><input type="checkbox" checked> Marcar como favorito</label>
            """),
        ],
    ),
    Entry(
        "badge", "componente", "Badge (status)",
        "Diz o ESTADO de algo: funciona, aviso, erro, info. Fonte pixel, cor de status, não clica.",
        use=["Resultado de uma análise ou checagem.", "Tipo de uma mudança na prévia."],
        avoid=["Para categoria ou filtro (sistema, favorito): use Tag.",
               "Para frases: badge tem uma ou duas palavras. Frase vai num Alerta."],
        classes=["rb-badge"],
        examples=[Example("Variantes", """
            <span class="rb-badge rb-badge--success">Funciona</span>
            <span class="rb-badge rb-badge--warning">Aviso</span>
            <span class="rb-badge rb-badge--danger">Erro</span>
            <span class="rb-badge rb-badge--info">Info</span>
        """)],
    ),
    Entry(
        "tag", "componente", "Tag (categoria)",
        "Diz a que GRUPO algo pertence. Neutra e arredondada; pode ser clicável para filtrar.",
        use=["Sistema do jogo, pasta de mídia, favorito.", "Filtros liga/desliga (aria-pressed)."],
        avoid=["Para estado ou resultado: use Badge.", "Como botão de ação: use Botão."],
        classes=["rb-tag"],
        examples=[
            Example("Rótulo", """
                <span class="rb-tag">SFC</span> <span class="rb-tag">★ favorito</span>
            """),
            Example("Filtro", """
                <button type="button" class="rb-tag" aria-pressed="true">GBA</button>
                <button type="button" class="rb-tag" aria-pressed="false">MD</button>
                <button type="button" class="rb-tag" aria-pressed="false">PS</button>
            """),
        ],
    ),
    Entry(
        "alerta", "componente", "Alerta",
        "Mensagem sobre a tela ou uma seção inteira. Título diz a intenção; a cor só reforça.",
        use=["Resultado de uma operação (gravou, falhou).", "Aviso que a pessoa precisa ler antes de seguir."],
        avoid=["Para o estado de um item numa lista: use Badge.", "Vários alertas empilhados: junte num só, com lista."],
        classes=["rb-alert"],
        examples=[Example("Variantes", """
            <div class="rb-alert rb-alert--success"><strong class="rb-alert__title">Pronto</strong>3 jogos adicionados ao cartão.</div>
            <div class="rb-alert rb-alert--warning"><strong class="rb-alert__title">Atenção</strong>Esta ROM é uma tradução.</div>
            <div class="rb-alert rb-alert--danger"><strong class="rb-alert__title">Não deu</strong>O zip está corrompido.</div>
            <div class="rb-alert"><strong class="rb-alert__title">Dica</strong>Faça um backup antes de corrigir as listas.</div>
        """)],
    ),
    Entry(
        "cartao", "componente", "Cartão",
        "Agrupa um assunto, com moldura de cantos de pixel. --raised ganha sombra dura.",
        use=["Seções de uma tela (Geral, Atalhos).", "Resumos lado a lado."],
        avoid=["Cartão dentro de cartão.", "Para um jogo: use o padrão Jogo."],
        classes=["rb-card"],
        examples=[Example("Normal e elevado", """
            <div class="rb-card"><h4 class="rb-card__title">Saves</h4>74 saves sem jogo correspondente.</div>
            <div class="rb-card rb-card--raised"><h4 class="rb-card__title">Backup</h4>Último backup: hoje, 14:02.</div>
        """)],
    ),
    Entry(
        "tabela", "componente", "Tabela",
        "Dados com várias colunas. Rola na horizontal em tela pequena; números à direita.",
        use=["Saves, mídia, resultados de um lote."],
        avoid=["Para jogos com capa: use o padrão Jogo.", "Para layout de página."],
        classes=["rb-table-wrap", "rb-table"],
        examples=[Example("Com status e tamanho", """
            <div class="rb-table-wrap">
              <table class="rb-table">
                <thead><tr><th>Arquivo</th><th>Sistema</th><th>Status</th><th class="rb-num">Tamanho</th></tr></thead>
                <tbody>
                  <tr><td class="rb-nowrap">Chrono Trigger (USA).zip</td><td><span class="rb-tag">SFC</span></td><td><span class="rb-badge rb-badge--success">Funciona</span></td><td class="rb-num">2,1 MB</td></tr>
                  <tr><td class="rb-nowrap">tribe.zip</td><td><span class="rb-tag">MD</span></td><td><span class="rb-badge rb-badge--danger">Erro</span></td><td class="rb-num">0,4 MB</td></tr>
                </tbody>
              </table>
            </div>
        """)],
    ),
    Entry(
        "abas", "componente", "Abas",
        "Navegação entre telas irmãs. A atual tem aria-current=\"page\".",
        use=["Menu principal do app.", "Subtelas de um mesmo assunto (Música, BGM, Vídeo...)."],
        avoid=["Para filtrar uma lista: use Tags de filtro.", "Mais de ~9 itens."],
        classes=["rb-tabs"],
        examples=[Example("Com a atual marcada", """
            <nav class="rb-tabs" aria-label="Exemplo">
              <a class="rb-tabs__item" href="#abas" aria-current="page">Jogos</a>
              <a class="rb-tabs__item" href="#abas">Mídia</a>
              <a class="rb-tabs__item" href="#abas">Saves</a>
            </nav>
        """)],
    ),
    Entry(
        "paginacao", "componente", "Paginação",
        "Navega por listas longas. Alvos de 36 px; reticências quando há muitas páginas.",
        use=["Listas com mais de uma página (jogos, mídia)."],
        avoid=["Listas curtas: mostre tudo."],
        classes=["rb-pagination"],
        examples=[Example("Primeira página", """
            <nav class="rb-pagination" aria-label="Páginas">
              <a class="rb-pagination__item" aria-disabled="true">‹ Anterior</a>
              <a class="rb-pagination__item" href="#paginacao" aria-current="page">1</a>
              <a class="rb-pagination__item" href="#paginacao">2</a>
              <span class="rb-pagination__gap">…</span>
              <a class="rb-pagination__item" href="#paginacao">9</a>
              <a class="rb-pagination__item" href="#paginacao">Próxima ›</a>
            </nav>
        """)],
    ),
]


PATTERNS = [
    Entry(
        "cabecalho", "padrao", "Cabeçalho de página",
        "Onde estou e o que dá para fazer aqui. Título curto em fonte pixel; ação principal à direita.",
        use=["No topo de toda tela."],
        avoid=["Título longo (a fonte pixel cansa): mova o detalhe para a linha de apoio.",
               "Mais de uma ação primária."],
        classes=["rb-page-header"], macro="page_header",
        examples=[
            Example("Com ação", """
                {% call p.page_header("Jogos", "12.903 jogos em 12 sistemas.") %}
                  <a class="rb-btn" href="#cabecalho">Adicionar jogo</a>
                {% endcall %}
            """),
            Example("Com voltar", """
                {{ p.page_header("Editar jogo", back="#cabecalho") }}
            """),
        ],
    ),
    Entry(
        "o-que-vai-mudar", "padrao", "O que vai mudar",
        "A prévia antes de gravar no cartão (princípio 1). Erros bloqueiam; avisos pedem atenção.",
        use=["Antes de qualquer gravação no cartão: adicionar, editar, excluir, corrigir, restaurar."],
        avoid=["Depois de gravar: aí é um Alerta de sucesso, sem o selo Prévia."],
        classes=["rb-changes", "rb-change"], macro="changes",
        examples=[
            Example("Prévia com aviso", """
                {% set plano = {"errors": [], "warnings": ["Esta ROM é uma tradução."], "changes": [
                  {"action": "criar", "rel": "SFC/Chrono Trigger (PT-BR).zip", "desc": "ROM nova"},
                  {"action": "criar", "rel": "SFC/images/Chrono Trigger (PT-BR).png", "desc": "capa 320×240"},
                  {"action": "editar", "rel": "SFC/filelist.csv", "desc": "+1 linha"},
                  {"action": "substituir", "rel": "cubegm/saves/Chrono Trigger (PT-BR).sav", "desc": "save enviado"}]} %}
                {{ p.changes(plano) }}
                {{ p.actions("Aplicar no cartão", "#o-que-vai-mudar") }}
            """, form=True),
            Example("Com erro (sem botão de aplicar)", """
                {{ p.changes({"errors": ["Não é uma ROM de GBA (cabeçalho inválido)."], "warnings": [], "changes": []}) }}
            """),
        ],
    ),
    Entry(
        "confirmacao-destrutiva", "padrao", "Confirmação destrutiva",
        "O destrutivo exige intenção (princípio 2): diz o que some e se dá para voltar atrás.",
        use=["Excluir jogos, saves, mídia.", "Apagar de vez da lixeira (irreversible=true)."],
        avoid=["Para ações seguras: não treine a pessoa a clicar em 'Entendo' sem ler.",
               "Botão de perigo com rótulo vago ('OK', 'Confirmar')."],
        classes=["rb-actions"], macro="actions",
        examples=[
            Example("Vai para a lixeira", """
                {{ p.danger_notice("Excluir 3 jogos e 2 saves") }}
                {{ p.actions("Mandar para a lixeira", "#confirmacao-destrutiva", danger=true) }}
            """, form=True),
            Example("Irreversível", """
                {{ p.danger_notice("Apagar de vez 1 item da lixeira", reversible=false) }}
                {{ p.actions("Apagar de vez", "#confirmacao-destrutiva", danger=true, irreversible=true) }}
            """, form=True),
        ],
    ),
    Entry(
        "jogo", "padrao", "Jogo",
        "Capa 4:3 (a tela do aparelho) + nome + sistema. O jogo é a estrela (princípio 4).",
        use=["Grade de jogos, resultados de busca."],
        avoid=["Tabelas de dados (saves, lote): use Tabela."],
        classes=["rb-game-grid", "rb-game"], macro="game_tile",
        examples=[Example("Com capa, sem capa e fora da lista", """
            <div class="rb-game-grid">
              {{ p.game_tile({"system": "SFC", "display": "Pôr do sol", "favorite": true, "in_list": true}, "#jogo", "/static/demo-cover.png") }}
              {{ p.game_tile({"system": "GBA", "display": "Golden Sun", "favorite": false, "in_list": true}, "#jogo") }}
              {{ p.game_tile({"system": "MD", "display": "Um nome bem comprido para ver a quebra de linha", "favorite": false, "in_list": false}, "#jogo") }}
            </div>
        """)],
    ),
    Entry(
        "estado-vazio", "padrao", "Estado vazio",
        "O que falta + o que significa + próximo passo. Nunca só 'Nenhum resultado'.",
        use=["Filtro sem resultado, lixeira vazia, pasta sem arquivos."],
        avoid=["Durante o carregamento: isso é estado de carregando, não vazio."],
        classes=["rb-empty"], macro="empty_state",
        examples=[
            Example("Com próximo passo", """
                {{ p.empty_state("Nenhum jogo", "Nenhum jogo combina com este filtro. Tente outro sistema.", "#estado-vazio", "Limpar filtro") }}
            """),
            Example("Só informativo", """
                {{ p.empty_state("Lixeira vazia", "O que você excluir pelo app fica aqui até ser restaurado.") }}
            """),
        ],
    ),
]

ENTRIES = COMPONENTS + PATTERNS
