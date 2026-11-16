"""Análise de ROM: descobre o sistema e verifica se deve rodar no R36S."""

from __future__ import annotations

import re
import struct
import zipfile
from dataclasses import dataclass, field, asdict
from pathlib import Path, PurePath

from .systems import EXT_TO_SYSTEM, SYSTEMS

OK, WARN, ERROR, INFO = "ok", "warn", "error", "info"
HEADER_BYTES = 0x410000  # o suficiente para o cabecalho ExHiROM do SNES
PS_BYTES = 0x10000

ARCHIVE_EXTS = {".7z", ".rar", ".gz", ".tar"}


@dataclass
class Check:
    level: str
    msg: str


@dataclass
class Analysis:
    original_name: str
    system: str | None = None
    inner_name: str | None = None   # arquivo da ROM dentro do .zip (ou o proprio arquivo)
    rom_ext: str | None = None      # extensao que define o emulador
    title: str | None = None        # titulo lido do cabecalho, quando existe
    target_ext: str | None = None   # extensao do arquivo que vai para o cartao
    repack: str = "copy"            # copy | zip (zipar arquivo solto)
    checks: list[Check] = field(default_factory=list)

    @property
    def status(self) -> str:
        levels = {c.level for c in self.checks}
        if ERROR in levels or self.system is None:
            return ERROR
        if WARN in levels:
            return WARN
        return OK

    def add(self, level: str, msg: str) -> None:
        self.checks.append(Check(level, msg))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = self.status
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Analysis":
        d = dict(d)
        d.pop("status", None)
        d["checks"] = [Check(**c) for c in d.get("checks", [])]
        return cls(**d)


# --------------------------------------------------------------------------- cabecalhos

def _ascii(b: bytes) -> str:
    return b.split(b"\x00")[0].decode("ascii", "replace").strip()


def check_nes(data: bytes, ext: str, a: Analysis) -> None:
    if ext == ".fds":
        if data[:4] == b"FDS\x1a" or data[1:15] == b"*NINTENDO-HVC*":
            a.add(OK, "Imagem de Famicom Disk System reconhecida.")
        else:
            a.add(WARN, "Arquivo .fds sem assinatura FDS conhecida.")
        return
    if data[:4] == b"NES\x1a":
        mapper = (data[6] >> 4) | (data[7] & 0xF0)
        a.add(OK, f"Cabeçalho iNES válido (mapper {mapper}).")
    elif ext in (".unf", ".unif") and data[:4] == b"UNIF":
        a.add(OK, "Cabeçalho UNIF válido.")
    else:
        a.add(ERROR, "Sem cabeçalho iNES: o emulador não vai abrir esta ROM.")


def check_snes(data: bytes, a: Analysis) -> None:
    off = 512 if len(data) % 1024 == 512 else 0
    if off:
        a.add(INFO, "ROM com cabeçalho extra de copiadora (512 bytes); o Snes9x aceita.")
    for base, kind in ((0x7FC0, "LoROM"), (0xFFC0, "HiROM"), (0x40FFC0, "ExHiROM")):
        p = off + base
        if p + 0x20 > len(data):
            continue
        comp, chk = struct.unpack_from("<HH", data, p + 0x1C)
        if comp ^ chk == 0xFFFF:
            a.title = _ascii(data[p:p + 21])
            chip = data[p + 0x16]
            a.add(OK, f"Cabeçalho SNES válido ({kind}).")
            if chip in (0x13, 0x14, 0x15, 0x1A) or 0xF0 <= chip:
                a.add(WARN, "Usa chip especial (Super FX / SA-1 / outro): pode ficar lento ou não rodar.")
            elif chip in (0x34, 0x35):
                a.add(WARN, "Usa chip SA-1: costuma ficar lento em emuladores leves.")
            return
    a.add(WARN, "Cabeçalho SNES não reconhecido (comum em hacks e traduções); deve rodar, mas sem garantia.")


def check_gba(data: bytes, a: Analysis) -> None:
    if len(data) < 0xC0:
        a.add(ERROR, "Arquivo pequeno demais para ser uma ROM de GBA.")
        return
    chk = (-(sum(data[0xA0:0xBD]) + 0x19)) & 0xFF
    branch = data[3] == 0xEA  # toda ROM de GBA comeca com um salto ARM ("b inicio"); hacks mantem
    if data[0xB2] == 0x96 and chk == data[0xBD]:
        a.title = _ascii(data[0xA0:0xAC])
        a.add(OK, f"Cabeçalho GBA válido (código {_ascii(data[0xAC:0xB0])}).")
    elif branch or data[0xB2] == 0x96:
        a.add(WARN, "Checksum do cabeçalho GBA não confere (hack ou dump alterado).")
    else:
        a.add(ERROR, "Não parece uma ROM de GBA: falta a instrução de início e o cabeçalho não confere.")
    if len(data) > 32 * 1024 * 1024:
        a.add(ERROR, "Maior que 32 MB: não é uma ROM de GBA válida.")


def check_gb(data: bytes, a: Analysis) -> str | None:
    """Valida GB/GBC e devolve 'GB' ou 'GBC' conforme a flag CGB."""
    if len(data) < 0x150:
        a.add(ERROR, "Arquivo pequeno demais para ser uma ROM de Game Boy.")
        return None
    x = 0
    for b in data[0x134:0x14D]:
        x = (x - b - 1) & 0xFF
    logo_ok = data[0x104:0x108] == b"\xCE\xED\x66\x66"  # logotipo da Nintendo: o aparelho original exige
    if logo_ok and x == data[0x14D]:
        a.add(OK, "Cabeçalho Game Boy válido.")
    elif logo_ok or x == data[0x14D]:
        a.add(WARN, "Cabeçalho Game Boy não confere (hack ou dump alterado).")
    else:
        a.add(ERROR, "Não parece uma ROM de Game Boy: falta o logotipo da Nintendo e o checksum não confere.")
        return None
    a.title = _ascii(data[0x134:0x143])
    cgb = data[0x143]
    if cgb == 0xC0:
        return "GBC"
    if cgb == 0x80:
        a.add(INFO, "Compatível com GB e GBC; vai para a pasta GBC para ter cores.")
        return "GBC"
    return "GB"


def check_md(data: bytes, ext: str, a: Analysis) -> None:
    if ext == ".smd":
        a.add(INFO, "Formato .smd (intercalado); o PicoDrive aceita.")
        return
    if data[0x100:0x104] == b"SEGA" or data[0x101:0x105] == b"SEGA":
        a.title = _ascii(data[0x150:0x180])
        a.add(OK, "Cabeçalho Mega Drive válido.")
    else:
        a.add(WARN, "Sem a assinatura 'SEGA' no cabeçalho; pode não ser ROM de Mega Drive.")


def check_gg(data: bytes, a: Analysis) -> None:
    for p in (0x7FF0, 0x3FF0, 0x1FF0):
        if data[p:p + 8] == b"TMR SEGA":
            a.add(OK, "Cabeçalho Sega (TMR SEGA) encontrado.")
            return
    a.add(INFO, "Sem cabeçalho TMR SEGA (normal em alguns jogos de Game Gear).")


def check_pce(data: bytes, size: int, a: Analysis) -> None:
    if size % 8192 in (0, 512):
        a.add(OK, "Tamanho compatível com ROM de PC Engine.")
    else:
        a.add(WARN, "Tamanho incomum para ROM de PC Engine.")


def check_ngp(data: bytes, a: Analysis) -> None:
    if b"SNK CORPORATION" in data[:0x40]:
        a.title = _ascii(data[0x24:0x30])
        a.add(OK, "Cabeçalho Neo Geo Pocket válido.")
    else:
        a.add(WARN, "Sem assinatura SNK no cabeçalho.")


def check_a26(size: int, a: Analysis) -> None:
    if size <= 32 * 1024 and size in (2048, 4096, 8192, 12288, 16384, 32768):
        a.add(OK, f"Tamanho típico de cartucho Atari 2600 ({size // 1024} KB).")
    else:
        a.add(WARN, "Tamanho incomum para Atari 2600.")


def ps_info(data: bytes) -> str | None:
    """Detecta imagem de CD de PlayStation. Devolve 'raw' (2352) ou 'iso' (2048)."""
    raw = data[:12] == b"\x00" + b"\xff" * 10 + b"\x00"
    if raw:
        for pvd in (16 * 2352 + 24, 16 * 2352 + 16):
            if data[pvd + 1:pvd + 6] == b"CD001":
                return "raw" if data[pvd + 8:pvd + 19] == b"PLAYSTATION" else "raw-cd"
        return "raw-cd"
    if data[0x8001:0x8006] == b"CD001":
        return "iso" if data[0x8008:0x8013] == b"PLAYSTATION" else "iso-cd"
    return None


# --------------------------------------------------------------------------- principal

def _read_head(path: Path, n: int) -> bytes:
    with open(path, "rb") as f:
        return f.read(n)


def analyze(path: Path, original_name: str, known_arcade: set[str] | None = None) -> Analysis:
    """Analisa o arquivo enviado. `known_arcade` são os nomes de .zip já conhecidos pelo aparelho."""
    a = Analysis(original_name=original_name)
    ext = PurePath(original_name).suffix.lower()
    size = path.stat().st_size

    if size == 0:
        a.add(ERROR, "Arquivo vazio (0 bytes). A cópia provavelmente falhou.")
        return a
    if ext in ARCHIVE_EXTS:
        a.add(ERROR, f"Formato {ext} não suportado pelo app. Envie .zip ou o arquivo da ROM.")
        return a

    if ext == ".zip":
        return _analyze_zip(path, original_name, a, known_arcade or set())

    if ext in (".cue", ".pbp", ".chd", ".cso", ".ecm"):
        a.system = "PS"
        msg = {
            ".cue": "Envie o .bin (faixa única) em vez do .cue; o aparelho usa .img/.iso.",
            ".pbp": "Formato .pbp (EBOOT) não confirmado neste aparelho.",
        }.get(ext, f"Formato {ext} não é usado pelo aparelho; converta para .bin/.img.")
        a.add(ERROR, msg)
        return a

    sys_ = EXT_TO_SYSTEM.get(ext)
    if ext in (".bin", ".img", ".iso"):
        kind = ps_info(_read_head(path, 0x9400 + 64))
        if kind:
            return _analyze_ps(kind, ext, size, a)
        if ext != ".bin":
            a.add(ERROR, "Imagem de disco sem sistema de arquivos de CD reconhecido.")
            return a
    if sys_ is None:
        a.add(ERROR, f"Extensão {ext or '(nenhuma)'} não corresponde a nenhum sistema do R36S.")
        return a

    a.inner_name = original_name
    a.rom_ext = ext
    data = _read_head(path, HEADER_BYTES)
    a.system = _check_console(sys_, ext, data, size, a)
    if a.system:
        s = SYSTEMS[a.system]
        if s.container == "zip":
            a.repack, a.target_ext = "zip", ".zip"
            a.add(INFO, "Arquivo solto será compactado em .zip, como os outros jogos do cartão.")
        else:
            a.target_ext = ext if a.system != "ATARI" else ".A26"
    return a


EMPTY_SHARE = 0.99  # acima disto, o arquivo e "praticamente um byte so": nao e um jogo


def empty_share(data: bytes) -> tuple[float, int]:
    """Fracao do byte mais comum e qual e ele. ROMs de verdade tem codigo e graficos variados;
    um arquivo so de zeros (ou de 0xFF) e copia que falhou, arquivo errado ou cartucho mal lido."""
    if not data:
        return 1.0, 0
    counts = [0] * 256
    for b in data[:1 << 20]:  # o primeiro 1 MB basta
        counts[b] += 1
    top = max(range(256), key=counts.__getitem__)
    return counts[top] / min(len(data), 1 << 20), top


def _check_console(sys_: str, ext: str, data: bytes, size: int, a: Analysis) -> str | None:
    share, byte = empty_share(data)
    if share >= EMPTY_SHARE:
        a.add(ERROR, f"O arquivo está praticamente vazio ({share:.0%} do conteúdo é o byte 0x{byte:02X}): "
                     "não é uma ROM, ou a cópia falhou.")
        return None
    if sys_ == "FC":
        check_nes(data, ext, a)
    elif sys_ == "SFC":
        check_snes(data, a)
    elif sys_ in ("GB", "GBC"):
        detected = check_gb(data, a)
        if detected is None:
            return None
        if ext == ".gbc" and detected == "GB":
            a.add(INFO, "Extensão .gbc, mas cabeçalho de GB comum; mantido em GBC.")
            detected = "GBC"
        return detected
    elif sys_ == "GBA":
        check_gba(data, a)
    elif sys_ == "MD":
        check_md(data, ext, a)
    elif sys_ == "GG":
        check_gg(data, a)
    elif sys_ == "PCE":
        check_pce(data, size, a)
    elif sys_ == "NGPC":
        check_ngp(data, a)
    elif sys_ == "ATARI":
        check_a26(size, a)
    return sys_


def _analyze_ps(kind: str, ext: str, size: int, a: Analysis) -> Analysis:
    a.system = "PS"
    a.inner_name = a.original_name
    a.rom_ext = ext
    if kind == "raw":
        a.target_ext = ".img"
        a.add(OK, "Imagem de CD de PlayStation (setores de 2352 bytes), igual as do cartão.")
        if ext == ".bin":
            a.add(INFO, "O .bin será salvo como .img (mesmo formato, só muda o nome).")
            a.add(WARN, "Se o jogo tem várias faixas (.cue com vários .bin), só a faixa 1 vai: música de CD pode faltar.")
    elif kind == "raw-cd":
        a.target_ext = ".img"
        a.add(WARN, "Imagem de CD (2352) sem a identificação 'PLAYSTATION' (comum em traduções); confira se e mesmo de PS1.")
    elif kind == "iso":
        a.target_ext = ".iso"
        a.add(WARN, "ISO de 2048 bytes por setor: as do cartão são 2352. Pode não abrir; prefira o .bin.")
    else:
        a.target_ext = ".iso"
        a.add(WARN, "ISO de 2048 bytes sem a identificação 'PLAYSTATION'; pode não ser de PS1 e pode não abrir.")
    if size > 800 * 1024 * 1024:
        a.add(WARN, "Maior que 800 MB: confira se não é um DVD ou vários discos juntos.")
    return a


def _analyze_zip(path: Path, original_name: str, a: Analysis, known_arcade: set[str]) -> Analysis:
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        a.add(ERROR, "O .zip está corrompido ou não é um zip.")
        return a
    with z:
        bad = z.testzip()
        if bad:
            a.add(ERROR, f"O .zip tem um arquivo corrompido: {bad}")
            return a
        entries = [i for i in z.infolist() if not i.is_dir()]
        if not entries:
            a.add(ERROR, "O .zip está vazio.")
            return a
        stem = PurePath(original_name).stem
        consoles = [i for i in entries if PurePath(i.filename).suffix.lower() in EXT_TO_SYSTEM]
        arcade_like = bool(re.fullmatch(r"[a-z0-9_]{1,20}", stem))  # romsets: nome curto, minusculo
        if len(entries) > 1 and all(PurePath(i.filename).suffix.lower() == ".bin" for i in consoles):
            consoles = []  # varios ".bin" = chips de placa de arcade
        elif len(entries) == 1 and consoles and PurePath(consoles[0].filename).suffix.lower() == ".bin":
            with z.open(consoles[0]) as f:
                head = f.read(0x9400 + 64)
            has_header = head[0x100:0x104] == b"SEGA" or head[0x101:0x105] == b"SEGA" or ps_info(head)
            if not has_header and (arcade_like or stem.lower() in known_arcade):
                consoles = []  # ".bin" sem cabecalho e nome de romset: clone de arcade

        if len(entries) == 1 and consoles:
            info = consoles[0]
            ext = PurePath(info.filename).suffix.lower()
            a.inner_name = PurePath(info.filename).name
            a.rom_ext = ext
            with z.open(info) as f:
                data = f.read(HEADER_BYTES)
            if ext in (".bin", ".img", ".iso") and ps_info(data[:0x9400 + 64]):
                a.add(ERROR, "Jogo de PlayStation dentro de .zip: o aparelho precisa do .img/.iso solto. Extraia e envie o arquivo.")
                a.system = "PS"
                return a
            sys_ = EXT_TO_SYSTEM[ext]
            if sys_ == "PS":
                a.add(ERROR, "Imagem de disco dentro de .zip não é suportada.")
                return a
            if sys_ == "ATARI":
                a.add(ERROR, "Jogos de Atari ficam soltos (.A26) no cartão; extraia o .zip e envie o arquivo.")
                a.system = "ATARI"
                return a
            a.system = _check_console(sys_, ext, data, info.file_size, a)
            a.target_ext = ".zip"
            a.repack = "copy"
            return a

        if consoles and len(consoles) < len(entries) and all(
            PurePath(i.filename).suffix.lower() in EXT_TO_SYSTEM | {".txt": "", ".nfo": "", ".diz": ""}
            for i in entries
        ):
            a.add(WARN, "O .zip tem a ROM junto com textos; será usado como está.")
            # trata como o primeiro arquivo de console
            info = consoles[0]
            ext = PurePath(info.filename).suffix.lower()
            a.inner_name = PurePath(info.filename).name
            a.rom_ext = ext
            with z.open(info) as f:
                data = f.read(HEADER_BYTES)
            a.system = _check_console(EXT_TO_SYSTEM[ext], ext, data, info.file_size, a)
            a.target_ext = ".zip"
            return a

        if consoles:
            a.add(ERROR, "O .zip tem várias ROMs de console; envie um jogo por vez.")
            return a

        # Arcade: varios arquivos de chip sem extensao de console.
        a.system = "MAME"
        a.inner_name = None
        a.rom_ext = ".zip"
        a.target_ext = ".zip"
        a.add(INFO, f"Parece um romset de arcade ({len(entries)} arquivos internos).")
        if len(entries) <= 3:
            a.add(INFO, "Poucos arquivos: se for um clone, o zip do jogo original (pai) também precisa estar na pasta MAME.")
        if stem.lower() in known_arcade:
            a.add(OK, f"O nome '{stem}' está na lista de arcade do aparelho.")
        else:
            a.add(WARN, f"O nome '{stem}' não está na lista de arcade do aparelho. "
                        "O romset precisa ser da versão FBA/FBAlpha 2012 ou MAME 2000; de outra versão, não abre.")
        if stem != stem.lower():
            a.add(WARN, "Romsets de arcade usam nome curto em minusculas (ex.: 'kof98.zip'); não renomeie.")
    return a
