# Registro de mudanças do design system

Versão no formato MAIOR.MENOR.CORREÇÃO (a regra de cada número está no DESIGN.md, seção 8).
A versão mais recente fica em cima e precisa ser igual a `VERSION` em `retrobox/design/catalog.py`
(o teste `tests/test_governance.py` confere).

## 1.4.0 — 2026-11-16

- Adicionado: a barra do topo mostra o cartão em uso (`rb-topbar__card`, leva à aba Cartão), com o selo "Cartão de teste"
  quando a pasta tem o marcador `.retrobox-teste` ou fica dentro de `data/` do app.
- Adicionado: função global dos templates `card_info()`, que vale em qualquer página.
- Mudado: favorito quebrado diz "não encontrado neste cartão" e o aviso mostra em que pasta o app procurou.

## 1.3.0 — 2026-11-16

- Adicionado: componente Estrela (`rb-star`), para favoritar.
- Adicionado: padrão Lista ordenável (`rb-orderlist`), mover com botões ↑ ↓ e topo.
- Adicionado: vaga sobre a capa no padrão Jogo (`{% call p.game_tile(...) %}`, `rb-game-cell`).
- Mudado: "Marcar todos" também marca caixas ligadas ao formulário pelo atributo `form`.
- Mudado: o menu principal fica sempre na própria linha, abaixo da marca (com 10 abas, ao lado dela quebrava).
- Corrigido: o `?v=` dos arquivos estáticos acompanha a data do arquivo mais recente (antes, CSS editado ficava velho no navegador).

## 1.2.0 — 2026-11-16

- Adicionado: componente Barra de carregando (`rb-progress`), ligado em todas as páginas.
- Mudado: navegação fluida com htmx 2.0.4 (`hx-boost` no `<body>`, servido pelo app em `static/vendor/`): cliques e formulários trocam só o conteúdo, sem recarregar a página.
- Mudado: o estilo de `/design` fica no `<body>` e scripts de página usam IIFE, porque o htmx só troca o `<body>` e pode rodar o script de novo.

## 1.1.0 — 2026-11-16

- Adicionado: parte `rb-tag__count` na Tag, para a contagem ("Game Boy 40") com contraste certo também na tag selecionada.
- Mudado: etiquetas e filtros mostram o nome do console ("Super Nintendo") em vez do código da pasta ("SFC"); o código aparece só como "pasta SFC/" na ficha do jogo.

## 1.0.1 — 2026-11-16

- Mudado: as fontes Press Start 2P e Silkscreen são servidas pelo app (`static/fonts/`, licença SIL OFL 1.1); o app não depende mais do Google Fonts e funciona sem internet.

## 1.0.0 — 2026-11-16

Primeira versão estável: todas as telas do app usam o sistema.

- Adicionado: `layout.css` (base mínima, casca do app, utilitários `rb-row`, `rb-stack`, `rb-split`, `rb-grow`, `rb-fit`, `rb-gap-*`).
- Adicionado: componentes Lista de checagem, Ficha, Capa, Detalhes; `rb-fieldset` e `rb-range` no Campo.
- Adicionado: macros `level_badge`, `checks`, `pagination`; `changes(applied=true)` para o resultado gravado.
- Adicionado: tema claro/escuro escolhido na barra do topo.
- Mudado: "Apagar de vez" na Lixeira passa a usar a confirmação destrutiva irreversível.
- Removido: `style.css` antigo.
- Adicionado: governança (regras de evolução, proposta, descontinuação, `scripts/check_design.py`).

## 0.4.0 — 2026-11-16

- Adicionado: documentação viva em `/design` gerada de `catalog.py`; teste de cobertura da documentação.

## 0.3.0 — 2026-11-16

- Adicionado: padrões Cabeçalho de página, O que vai mudar, Barra de ações, Confirmação destrutiva, Jogo, Estado vazio.

## 0.2.0 — 2026-11-16

- Adicionado: componentes Botão, Campo, Badge, Tag, Alerta, Cartão, Tabela, Abas, Paginação.
- Mudado: `[data-theme]` passa a valer em qualquer elemento.

## 0.1.0 — 2026-11-16

- Adicionado: princípios, direção B (Fliperama noturno), tokens primitivos e semânticos, checagem de contraste.
