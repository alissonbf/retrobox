# Design system do RetroBox

Este documento é a fonte das regras visuais e de interação do RetroBox.
A versão "viva" (renderizada pelo próprio app) fica em `/design`.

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

Direções exploradas na etapa 1:

- **A · LCD de bolso**: os verdes de uma tela de LCD monocromática de portátil antigo.
- **B · Fliperama noturno**: fundo índigo, neon magenta e ciano, como gabinetes de arcade à noite.
- **C · Console de sala**: plástico creme, vermelho de detalhe e botões roxos dos consoles de mesa.

Elementos retrô comuns às três: fonte pixelada só em títulos e selos, bordas com
"cantos de pixel" (degraus de 4 px) e sombras duras, sem desfoque.

## Achados da auditoria (para a migração, etapa 6)

- 32 valores diferentes de espaçamento, 8 tamanhos de fonte, 5 raios de borda, cores fixas fora das variáveis.
- `.tag` e `.badge` com papéis sobrepostos; a tabela `.batch` reaproveitada para saves e mídia.
- Nenhum estilo de foco para teclado; contraste nunca medido.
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
- Componentes usam só tokens **semânticos**. Primitivo direto num componente é erro.
- Cor nova? Primeiro veja se um semântico existente serve. Só crie um semântico novo se o *papel* for novo.
- Tema escuro segue o sistema; `data-theme="dark|light"` no `<html>` força um tema.
