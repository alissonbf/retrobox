# RetroBox

Webapp local para adicionar jogos ao **R36S (clone HiChip, frontend icube)**:
envia a ROM e uma imagem, o app analisa a compatibilidade, gera a capa 320x240,
coloca a ROM na pasta certa e atualiza as listas do cartão SD.

## Rodar

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/uvicorn retrobox.web:app --port 8036
```

Abra http://127.0.0.1:8036 e informe a pasta do cartão montado (ex.: `/media/<usuario>/<cartao>`).
Também dá para passar por variável: `RETROBOX_CARD=/caminho/do/cartao`.

### Cartão de teste

Para testar sem mexer no cartão real, crie uma cópia só com as listas (sem ROMs):

```bash
.venv/bin/python scripts/make_sandbox.py ../R36s data/sandbox-card
```

e informe `data/sandbox-card` como pasta do cartão.

## Testes

```bash
.venv/bin/pytest -q
```

## O que o app faz

1. **Análise** (`retrobox/analyze.py`): identifica o sistema pela extensão e pelo cabeçalho
   (iNES, SNES LoROM/HiROM, GBA, GB/GBC, Mega Drive, Game Gear, PC Engine, NGP, Atari,
   imagens de CD de PS1) e diz se deve funcionar, se provavelmente funciona ou se não vai funcionar.
   Arcade: confere se o nome do romset é conhecido pelo aparelho.
2. **Capa** (`retrobox/cover.py`): PNG 320x240 RGB 8 bits, cortando ou com faixas pretas.
3. **Cartão** (`retrobox/card.py`): monta um plano de mudanças, faz backup dos arquivos
   alterados em `data/backups/<data>/` e grava de forma atômica:
   - `<SIS>/<jogo>.zip` (ROMs soltas são zipadas; PS1 `.bin` vira `.img`)
   - `<SIS>/images/<jogo>.png`
   - `<SIS>/filelist.csv` (UTF-8 com BOM, CRLF)
   - `cubegm/allfiles.lst` (opcional)
   - `cubegm/cores/filelist.xml` (só se escolher um emulador específico)

Saves, states, favoritos e recentes nunca são tocados.

## Limitações conhecidas

- Arcade: não valida o CRC de cada chip contra os DATs do FBA/MAME 2000; só o nome.
- PS1 com várias faixas (.cue + vários .bin): só a faixa 1 é usada.
- `.7z`, `.chd`, `.pbp` não são aceitos.
- Ainda não confirmado no aparelho se o `allfiles.lst` é regerado sozinho.
