# Design system do RetroBox

Este documento guarda as **regras e decisões** (o porquê). A **referência de uso** (o quê e como) é a
documentação viva em `/design`, gerada pelo próprio app a partir de `retrobox/design/catalog.py`.

## 1. Princípios

Frases curtas que decidem as dúvidas que as regras não cobrem. Em caso de conflito, vale a ordem.

1. **Mostrar antes de mudar.**
   Toda alteração no cartão passa por uma prévia ("O que vai mudar"). A interface deixa
   sempre claro o que é prévia e o que já aconteceu.
2. **O seguro é o caminho fácil; o destrutivo exige intenção.**
   A ação principal de uma tela nunca é destrutiva. Excluir usa a cor de perigo, pede
   confirmação e manda para a lixeira.
3. **Retrô no tempero, legível no prato.**
   A personalidade retrô aparece em títulos, molduras, selos e cores. Texto corrido, dados
   e formulários usam fonte legível e contraste mínimo WCAG AA (4,5:1).
4. **O jogo é a estrela.**
   Capas e nomes de jogos têm destaque; a interface recua e não compete com elas.
5. **Funciona com mouse, teclado e tela pequena.**
   Foco sempre visível, alvos de clique com pelo menos 32 px (44 px no celular),
   temas claro e escuro, layout que cabe em 360 px de largura.

## 2. Direção visual

**Escolhida: B · Fliperama noturno.** Para não cansar a vista (o risco dessa direção), o neon fica só
em acentos — ação principal, foco, títulos — e as superfícies grandes usam o índigo dessaturado `night`.
Fontes: *Press Start 2P* só na marca e em títulos curtos; *Silkscreen* só em selos; fonte do sistema no resto.
As duas fontes pixeladas são servidas pelo app (`static/fonts.css` + `static/fonts/`, licença SIL OFL 1.1, só os blocos
latin e latin-ext): o app funciona sem internet, e `tests/test_templates.py` barra qualquer recurso externo.

Direções exploradas na etapa 1:

- **A · LCD de bolso**: os verdes de uma tela de LCD monocromática de portátil antigo.
- **B · Fliperama noturno**: fundo índigo, neon magenta e ciano, como gabinetes de arcade à noite.
- **C · Console de sala**: plástico creme, vermelho de detalhe e botões roxos dos consoles de mesa.

Elementos retrô comuns às três: fonte pixelada só em títulos e selos, bordas com
"cantos de pixel" (degraus de 4 px) e sombras duras, sem desfoque.

## Achados da auditoria (resolvidos na migração, etapa 6)

- 32 valores diferentes de espaçamento, 8 tamanhos de fonte, 5 raios de borda, cores fixas fora das variáveis.
- `.tag` e `.badge` com papéis sobrepostos; a tabela `.batch` reaproveitada para saves e mídia.
- Nenhum estilo de foco para teclado; contraste nunca medido.
- Lixeira: "Apagar de vez" (irreversível) usa botão fantasma — fere o princípio 2; deve usar o padrão de confirmação destrutiva.
- Estados vazios só dizem "Nenhum … encontrado", sem explicar nem sugerir o próximo passo.
- **Seletores de elemento vazando**: `header { ... }` e `h2 { ... }` estilizam qualquer `<header>`/`<h2>` da
  página, não só os do app. Encontrado ao montar a página `/design`: o cabeçalho das maquetes herdou largura
  e margens do topo do app. Regra para o sistema: estilos de layout só por classe, nunca por elemento.

## 3. Tokens

Fonte única: `retrobox/design/tokens.json`. O CSS (`retrobox/static/tokens.css`) é **gerado**:

```bash
.venv/bin/python scripts/build_tokens.py
```

- **Primitivos** (`primitive`): paleta (`color.night.*`, `color.magenta.*`…), espaço (`space.1`=4px … `space.8`=64px),
  fonte (família, tamanho, peso, entrelinha), raio, `pixel` (4px), duração e tamanhos de controle.
  Viram `--color-night-500`, `--space-4`, `--font-size-md`…
- **Semânticos** (`semantic`): o que os componentes usam. `shared` vale nos dois temas; `light` e `dark`
  apontam para primitivos com `{color.magenta.500}`. Viram `--color-action`, `--color-text-muted`, `--frame`…
- **Contraste** (`contrast.pairs`): pares conferidos nos dois temas pelo teste `tests/test_tokens.py`.

Regras:
- Componentes usam só tokens **semânticos** de cor. Cor primitiva (`--color-magenta-500`) ou hex num componente é erro.
  As escalas (`--space-*`, `--font-size-*`, `--radius-*`, `--pixel`, `--duration-*`) não mudam por tema e são usadas direto.
- Cor nova? Primeiro veja se um semântico existente serve. Só crie um semântico novo se o *papel* for novo.
- Tema escuro segue o sistema; `data-theme="dark|light"` força um tema — no `<html>` ou em qualquer trecho da página.

## 4. Componentes

Arquivo: `retrobox/static/components.css` (carregado em todas as páginas). Vitrine viva em `/design`.

Cada componente é descrito por **anatomia** (as partes), **variantes** (versões com papéis diferentes)
e **estados** (como reage: hover, pressionado, foco, desabilitado, carregando, inválido).

| Componente | Classes | Variantes / estados |
|---|---|---|
| Botão | `rb-btn` | `--secondary`, `--ghost`, `--danger`, `--sm`; `:disabled`, `aria-busy="true"` |
| Campo | `rb-field`, `__label`, `__hint`, `__error`; `rb-input`, `rb-select`, `rb-textarea`, `rb-check` | `aria-invalid="true"`, `:disabled` |
| Badge (status) | `rb-badge` | `--success`, `--warning`, `--danger`, `--info` |
| Tag (categoria/filtro) | `rb-tag` | clicável (`a`/`button`), `is-on` ou `aria-pressed="true"` |
| Alerta | `rb-alert`, `__title` | `--success`, `--warning`, `--danger` (padrão: info) |
| Cartão | `rb-card`, `__title` | `--raised` |
| Tabela | `rb-table-wrap` > `rb-table` | `rb-num`, `rb-nowrap` |
| Abas | `rb-tabs` > `rb-tabs__item` | `aria-current="page"` |
| Paginação | `rb-pagination`, `__item`, `__gap` | `aria-current="page"`, `aria-disabled="true"` |

Regras (conferidas por `tests/test_components.py`):
- Seletores só por classe com prefixo `rb-` — nunca por elemento (`button {}`), para não vazar.
- Nomes: bloco (`rb-btn`), variante com `--` (`rb-btn--danger`), parte com `__` (`rb-field__label`);
  estado preferencialmente pelo atributo de acessibilidade (`aria-current`, `aria-pressed`, `aria-invalid`, `aria-busy`),
  assim o estilo e o leitor de tela nunca discordam.
- Todo componente interativo tem `:focus-visible`.
- Espaço só pela escala (até 3 px tolerado para ajuste fino); tamanho de fonte só pela escala.
- **Badge ≠ Tag**: badge é *estado* (não clica, fonte pixel, cor de status); tag é *categoria* (neutra, pode filtrar).
- Uma ação primária por tela; perigo só para destruir; fantasma para cancelar/voltar.

## 5. Padrões

Um **padrão** é a receita para uma situação que se repete: junta componentes e define estrutura, comportamento e texto.
Estrutura em `retrobox/templates/_patterns.html` (macros Jinja), layout em `retrobox/static/patterns.css`.
Use a macro; não copie o HTML.

```jinja
{% import "_patterns.html" as p %}
{% call p.page_header("Jogos", "12.903 jogos no cartão.") %}<a class="rb-btn" href="/add">Adicionar jogo</a>{% endcall %}
{{ p.changes(plan) }}
{{ p.actions("Mandar para a lixeira", back, danger=true) }}
```

| Padrão | Macro | Situação e regras |
|---|---|---|
| Cabeçalho de página | `page_header(title, lead, back)` + `{% call %}` para ações | Toda tela. Título curto (fonte pixel), uma ação principal à direita. |
| O que vai mudar | `changes(plan, limit=300)` | Antes de gravar no cartão. Selo **Prévia** + "nada foi gravado ainda"; erros bloqueiam; resumo por tipo; cada linha com símbolo + palavra (`+ criar`, `~ substituir`, `✎ editar`, `→ renomear`, `− excluir`). |
| Barra de ações | `actions(button, back, danger, irreversible)` | Fim de formulário/prévia. Ação primeiro, "Cancelar" fantasma. |
| Confirmação destrutiva | `danger_notice(what, reversible)` + `actions(..., danger=true)` | Diz o que some e se volta. Botão de perigo; foco inicial em "Cancelar". Irreversível: caixa "Entendo…" obrigatória. |
| Jogo | `game_tile(game, href, cover_url)` em `rb-game-grid` | Listas de jogos. Capa 4:3 manda; nome, tag do sistema, aviso só se houver. Sem capa: espaço do mesmo tamanho. |
| Estado vazio | `empty_state(title, text, href, label)` | Lista sem nada. O que falta + o que significa + próximo passo. |

Texto (voz do app):
- Diga o que acontece com os arquivos do usuário em palavras concretas ("vai para a Lixeira", "nada foi gravado ainda").
- Botões dizem a ação com verbo ("Mandar para a lixeira"), nunca "OK" ou "Confirmar".
- Erro explica o problema e, se der, como resolver.

Testes: `tests/test_patterns.py` (comportamento das macros) e `tests/test_components.py` (regras de CSS valem para os padrões).

## 6. Documentação viva

`/design` é montada a partir de três fontes, sem HTML de exemplo escrito à mão:

| Fonte | Vira na página |
|---|---|
| `retrobox/design/tokens.json` | temas, paletas, cores semânticas, contraste, escalas |
| `retrobox/design/catalog.py` | princípios; para cada componente e padrão: resumo, "use quando", "evite", exemplos |
| `static/components.css`, `static/patterns.css`, `templates/_patterns.html` | a aparência e a estrutura dos exemplos |

Cada exemplo do catálogo é um trecho de template: a página **renderiza** o trecho e **mostra o mesmo trecho** em
"Ver código". O exemplo e o código não podem discordar, porque são o mesmo texto.

`tests/test_catalog.py` confere a cobertura nos dois sentidos:
- todo bloco `rb-` do CSS tem entrada no catálogo; toda variante (`--x`) aparece em algum exemplo;
- toda macro de `_patterns.html` aparece em algum exemplo;
- todo exemplo só usa classes que existem no CSS (pega erro de digitação);
- os princípios do catálogo são os mesmos deste arquivo; toda entrada tem "use quando" e "evite".

Para documentar algo novo: adicione um `Entry` em `catalog.py` (id, resumo, use, avoid, exemplos, classes) e rode os testes.

## 7. Migração (etapa 6)

Todas as telas usam só o design system. O `style.css` antigo foi removido.

Camadas de CSS, nesta ordem (`base.html`):

| Arquivo | O que tem |
|---|---|
| `tokens.css` | variáveis (gerado) |
| `layout.css` | base mínima por elemento (só cor e fonte), a casca do app (barra do topo, área principal) e utilitários de layout |
| `components.css` | componentes |
| `patterns.css` | padrões |

O que mudou para quem usa o app:
- tema claro/escuro escolhido na barra do topo (guardado no navegador);
- foco de teclado visível em tudo; menu vira faixa rolável no celular;
- "Apagar de vez" na Lixeira usa o padrão de confirmação destrutiva com a caixa "Entendo…";
- listas vazias explicam o que falta e o próximo passo; prévias e resultados usam o mesmo padrão.

Regras que os testes garantem (`tests/test_templates.py`):
- nenhuma tela tem `style=` ou `<style>` (exceto a documentação `/design`);
- toda classe usada numa tela existe no CSS e começa com `rb-` (ou é o estado `is-on`);
- seletores de elemento só em `layout.css`, só os da lista permitida, e só com propriedades de cor e fonte.

Falta um arranjo? Crie um utilitário em `layout.css` e documente no catálogo, em vez de `style=`.

## 8. Governança: como o sistema evolui

Um design system sem regras de mudança vira, em poucos meses, o CSS antigo de novo. Estas regras dizem
**quem decide o quê**, **como propor** e **como mudar sem quebrar**. O dono do sistema é o dono do app;
estas regras valem também para mim (Claude) quando eu mexer nas telas.

### 8.1 Antes de criar algo novo (árvore de decisão)

1. **Um padrão resolve a situação?** Use a macro (`/design`, seção Padrões).
2. **Um componente resolve?** Use as classes `rb-`.
3. **Uma variante de um componente existente resolve?** (ex.: botão menor, alerta de outro tipo)
   Adicione a variante (`rb-x--y`) no componente. É uma mudança MENOR.
4. **É só arranjo (lado a lado, espaço)?** Use ou crie um utilitário em `layout.css`.
5. **Nada disso?** Proponha um componente ou padrão novo (8.2).

Nunca: `style=` numa tela, cor em hex fora do `tokens.json`, cópia de um componente com outro nome.

### 8.2 Proposta de componente, padrão ou token

Copie para a conversa ou para um commit antes de construir:

```markdown
**Proposta:** <nome>  (componente | padrão | token)
**Situação:** em que tela(s) aparece e qual problema resolve
**Por que o que existe não serve:** (passe pela árvore 8.1)
**Anatomia / valor:** partes (componente), estrutura (padrão) ou papel (token)
**Variantes e estados:** …
**Acessibilidade:** foco, rótulos, contraste, o que o leitor de tela anuncia
**Use quando / Evite:** …
```

Regra dos três: um componente novo precisa servir em **pelo menos duas telas** (ou uma tela e um uso
claro a seguir). Coisa de uma tela só fica na tela, como composição dos componentes existentes.

### 8.3 Tokens

- **Primitivo novo** (uma cor, um passo de escala): só quando um semântico precisar dele.
- **Semântico novo**: só quando o *papel* é novo. "Preciso de um rosa mais claro" não é papel;
  "fundo de item selecionado" é.
- Todo par texto/fundo novo entra em `contrast.pairs` e precisa passar nos dois temas.
- Depois de editar: `.venv/bin/python scripts/build_tokens.py`.

### 8.4 Versão (MAIOR.MENOR.CORREÇÃO)

A versão fica em `retrobox/design/catalog.py` (`VERSION`) e cada mudança vai para
`retrobox/design/CHANGELOG.md` (Adicionado, Mudado, Descontinuado, Removido, Corrigido).

| Muda | Quando | Exemplo |
|---|---|---|
| CORREÇÃO (1.0.**1**) | ajuste sem mudar nome nem uso | contraste de uma cor, espaço errado |
| MENOR (1.**1**.0) | algo novo, nada quebra | componente, variante, token, macro nova |
| MAIOR (**2**.0.0) | algo que telas usam muda ou sai | classe renomeada/removida, macro com parâmetro novo obrigatório |

### 8.5 Descontinuar sem quebrar

1. Marque em `DEPRECATED` (`catalog.py`): `"rb-velho": "use rb-novo"`. Versão MENOR, registre em "Descontinuado".
2. A classe continua no CSS, mas o teste `test_governance.py` falha se uma tela ainda a usa — migre as telas.
3. Na próxima versão MAIOR, apague do CSS e de `DEPRECATED`; registre em "Removido".

### 8.6 Checklist de revisão (toda mudança visual)

- [ ] Passou pela árvore 8.1; nada duplicado.
- [ ] Só tokens semânticos; nenhuma cor/espaço solto; nenhum `style=` nas telas.
- [ ] Foco visível; funciona só com teclado; alvos ≥ 32 px (36 px nos controles).
- [ ] Claro e escuro conferidos; contraste passa; nada estoura em 360 px.
- [ ] Texto segue a voz do app (verbo no botão; consequência concreta na mensagem).
- [ ] Documentado no catálogo (`/design`) com "Use quando" e "Evite".
- [ ] `VERSION` e `CHANGELOG.md` atualizados.
- [ ] `.venv/bin/python scripts/check_design.py` passa.

## 9. Navegação fluida (htmx)

O app usa **htmx 2.0.4** (`static/vendor/`, servido pelo app, licença 0BSD) com `hx-boost` no `<body>`:
links e formulários buscam a página nova e trocam só o `<body>`, sem recarregar. O servidor continua
devolvendo páginas inteiras (Jinja); nada mudou nas rotas.

Regras (conferidas em `tests/test_templates.py`):
- **O `<head>` não é trocado**: nenhuma página usa `{% block head %}`; estilo de página fica no `<body>`.
- **Script de página roda de novo a cada visita**: precisa ser uma IIFE (`(() => { ... })();`).
  Comportamentos gerais ficam em `static/app.js`, carregado uma vez, escutando no `document`.
- **Download, nova aba e `javascript:`** levam `hx-boost="false"` (senão o arquivo viraria o `<body>`).
- **Tela vinda de POST não entra no histórico** (o servidor responde `HX-Push-Url: false`): F5 ou Voltar nela
  dariam erro. POST que redireciona registra a página final.
- **Voltar/Avançar busca a página de novo** (`historyCacheSize: 0`): nunca mostra uma cópia velha do cartão.
- Erros (4xx/5xx) também aparecem na tela (`responseHandling` no `<meta name="htmx-config">`).
- Trocar só um pedaço da página: `hx-post` + `hx-target` + `hx-headers='{"X-Fragment": "1"}'` (o servidor
  devolve o fragmento). Exemplo: Adicionar → análise → gravar.
