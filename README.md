# RetroBox

Webapp local para gerenciar os jogos do **R36S (clone HiChip, frontend icube)**.

- **Jogos**: grade de capas por sistema, busca e filtros (favoritos, sem capa, fora da lista do menu).
- **Detalhe do jogo**: editar nome no menu, renomear o arquivo (leva junto capa, saves e states),
  forçar um emulador, trocar/remover a capa, favoritar e excluir.
- **Favoritos**: a lista de favoritos do aparelho na ordem dele; reordenar (↑ ↓ topo), tirar, adicionar
  pela busca ou pelos jogados recentemente (`recent.lst`) e limpar favoritos de jogos que sumiram.
  A ★ também aparece em cada jogo da grade. Essas mudanças gravam na hora (com backup); tirar vários
  de uma vez e limpar passam pela prévia.
- **Adicionar**: uma ou várias ROMs de uma vez; analisa a compatibilidade, gera a capa 320x240
  e grava nas listas do cartão. No lote, cada capa é ligada à ROM de mesmo nome.
- **Mídia**: música, música do menu (`BGM/`, só MP3), vídeos, fotos e ebooks. Envia vários arquivos
  de uma vez e **converte só o que o aparelho não abre** (testado no aparelho, ver `../../notas/diagnostico-hardware.md`):
  vídeo H.264/MPEG-4 de até 640x480 em MP4/MKV/AVI vai como está, o resto (inclusive H.265) vira MP4 H.264 640x480;
  música MP3/OGG/FLAC/WAV/M4A vai como está, o resto vira MP3; foto JPEG/PNG/BMP vai como está (JPEG com rotação
  no EXIF é girado), o resto vira JPEG; ebooks `.txt` viram UTF-8 (detecta GBK, Windows-1252, UTF-16).
  Os nomes dos arquivos perdem os acentos, que desalinham a lista no aparelho.
  Também renomeia, exclui (para a lixeira), toca/mostra a prévia e copia músicas para o menu.
  A conversão de vídeo e áudio usa o `ffmpeg` do sistema ou o do pacote `imageio-ffmpeg` (extra `media`).
- **Manutenção**: verifica o cartão e corrige com um clique: ROMs vazias/corrompidas, jogos fora da lista,
  linhas repetidas ou de jogos inexistentes (CSV, `allfiles.lst`, favoritos, recentes, `filelist.xml`),
  capas sem jogo, capas com nome quase igual ao do jogo (renomeia) e capas fora do padrão 320x240.
- **Saves**: todos os saves e states ligados ao jogo dono, com busca, filtro de órfãos, download e exclusão.
  Na página do jogo dá para enviar um save/state (é renomeado e colocado na pasta certa; `.srm` vira `.sav`).
- **Backup**: baixa um `.zip` com saves, states, listas e configurações (sem ROMs) e restaura a partir dele,
  mostrando antes o que muda. A restauração só grava esses caminhos.
- **Aparelho**: edita o `cubegm/setting.xml` — idioma do menu, volume, brilho, retomar o último jogo
  e os atalhos durante o jogo. Só os valores alterados mudam no arquivo (o resto fica byte a byte igual),
  conflitos de atalho são bloqueados e o resultado é validado antes de gravar.
- **Lixeira**: tudo que é excluído vai para `data/trash/` (no computador) e pode ser restaurado,
  inclusive as linhas das listas.

Toda alteração mostra antes o que vai mudar e faz backup das listas em `data/backups/`
(exceto as mudanças pequenas de favoritos, que gravam na hora, também com backup).

## Rodar

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev,media]'
.venv/bin/uvicorn retrobox.web:app --port 8036
```

Abra http://127.0.0.1:8036 e informe a pasta do cartão montado (ex.: `/media/<usuario>/<cartao>`).
Também dá para passar por variável: `RETROBOX_CARD=/caminho/do/cartao`.

### Cartão de teste

Para testar sem mexer no cartão real, crie uma cópia só com as listas (sem ROMs):

```bash
.venv/bin/python scripts/make_sandbox.py ../R36s data/sandbox-card
```

Com `--amostra 40`, copia também 40 jogos de cada sistema (menos PS), com capas e saves.
Depois informe `data/sandbox-card` como pasta do cartão.

## Testes

```bash
.venv/bin/pytest -q
```

Para conferir mudanças no analisador contra as ROMs reais do cartão (só lê; leva uns 15 minutos no cartão inteiro):

```bash
.venv/bin/python scripts/varrer_roms.py ../R36s            # resumo + lista dos erros
.venv/bin/python scripts/varrer_roms.py ../R36s --sistema GBA --mostrar error,warn
```

As ROMs do cartão funcionam no aparelho, então todo `error` nessa varredura é suspeito de falso positivo.

## Design system

A interface segue um design system próprio (direção "Fliperama noturno") e navega sem recarregar a página
(htmx, servido pelo app; regras em `DESIGN.md`, seção 9):

- documentação viva em <http://127.0.0.1:8036/design>;
- regras e decisões em `DESIGN.md`;
- registro de mudanças em `retrobox/design/CHANGELOG.md`.

Antes de mexer em telas ou CSS, leia `DESIGN.md`, seção 8, e confira tudo com:

```bash
.venv/bin/python scripts/check_design.py
```

Opcional: para rodar essa conferência a cada commit, instale o gancho do git com
`cp scripts/pre-commit .git/hooks/pre-commit`.

## O que o app faz

1. **Análise** (`retrobox/analyze.py`): identifica o sistema pela extensão e pelo cabeçalho
   (iNES, SNES LoROM/HiROM, GBA, GB/GBC, Mega Drive, Game Gear, PC Engine, NGP, Atari,
   imagens de CD de PS1) e diz se deve funcionar, se provavelmente funciona ou se não vai funcionar.
   Arcade: confere se o nome do romset é conhecido pelo aparelho.
2. **Capa** (`retrobox/cover.py`): PNG 320x240 RGB 8 bits, cortando ou com faixas pretas.
3. **Cartão** (`retrobox/card.py`, `retrobox/lists.py`): lê a biblioteca (com cache por data de
   modificação), monta um plano de mudanças, faz backup em `data/backups/<data>/` e grava de forma atômica.
   Ao adicionar um jogo:
   - `<SIS>/<jogo>.zip` (ROMs soltas são zipadas; PS1 `.bin` vira `.img`)
   - `<SIS>/images/<jogo>.png`
   - `<SIS>/filelist.csv` (UTF-8 com BOM, CRLF)
   - `cubegm/allfiles.lst` (opcional)
   - `cubegm/cores/filelist.xml` (só se escolher um emulador específico)

Ao adicionar um jogo, saves, states, favoritos e recentes não são tocados.

## Limitações conhecidas

- Arcade: não valida o CRC de cada chip contra os DATs do FBA/MAME 2000; só o nome.
- PS1 com várias faixas (.cue + vários .bin): só a faixa 1 é usada.
- `.7z`, `.chd`, `.pbp` não são aceitos.
- Ainda não confirmado no aparelho se o `allfiles.lst` é regerado sozinho.

## License

Este projeto está sob a licença MIT. Veja o arquivo [LICENSE](LICENSE).

Componentes de terceiros incluídos mantêm as licenças deles:

- htmx 2.0.4 (`retrobox/static/vendor/`): Zero-Clause BSD, em `LICENSE-htmx.txt`.
- Fontes Press Start 2P e Silkscreen (`retrobox/static/fonts/`): SIL Open Font License 1.1, em `OFL-*.txt`.
