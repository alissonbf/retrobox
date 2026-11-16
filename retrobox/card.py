"""Leitura e escrita no cartao SD do R36S, sempre com plano, backup e lixeira.

Formatos (conferidos na copia do cartao):
- <SIS>/filelist.csv                : `arquivo,nome,nome chines` (ver lists.py)
- <SIS>/images/<stem>.png           : capa 320x240 (tambem <stem>(N).png)
- cubegm/allfiles.lst, favorites.lst, recent.lst : `SIS/arquivo|nome|NOME|nome cn|INICIAIS`
- cubegm/cores/filelist.xml         : `<file name="SIS/arquivo" core="libemu_x.so" />`
- cubegm/saves/<stem>.<ext>         : saves (pasta unica; tambem saves/<SIS>/, saves/cfg/, saves/mame2000/*/)
- cubegm/states/<SIS>/<stem>.svN    : save states
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import lists
from .analyze import Analysis
from .lists import csv_fields, csv_is, csv_line, lst_fields, lst_line, lst_startswith, xml_is
from .systems import SYSTEMS

_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
LIST_FILES = ("cubegm/allfiles.lst", "cubegm/favorites.lst", "cubegm/recent.lst")
CORES_XML = "cubegm/cores/filelist.xml"


def sanitize_stem(stem: str) -> str:
    """Nome de arquivo seguro para FAT32 e para as listas do frontend."""
    s = _BAD_CHARS.sub(" ", stem)
    return re.sub(r"\s+", " ", s).strip().rstrip(".")


def sanitize_display(name: str) -> str:
    s = re.sub(r"[|\r\n\t]", " ", name)
    return re.sub(r"\s+", " ", s).strip()


def _related_re(stem: str) -> re.Pattern:
    # "<stem>.sav", "<stem>.1.sav", "<stem>.sv0" ... mas nao "<stem> 2.sav"
    return re.compile(re.escape(stem) + r"(\.[^. ]+)+")


# --------------------------------------------------------------------------- modelos

@dataclass
class Game:
    system: str
    filename: str
    display: str
    cn: str
    size: int
    covers: list[str]           # nomes dos arquivos em images/
    favorite: bool
    in_list: bool               # tem linha no filelist.csv
    core: str | None

    @property
    def stem(self) -> str:
        return Path(self.filename).stem

    @property
    def rel(self) -> str:
        return f"{self.system}/{self.filename}"

    @property
    def has_cover(self) -> bool:
        return bool(self.covers)


@dataclass
class Change:
    rel: str            # caminho relativo a raiz do cartao
    action: str         # "criar" | "substituir" | "editar" | "renomear" | "excluir"
    desc: str
    content: bytes | None = None     # escrever este conteudo
    src: Path | None = None          # importar arquivo de fora do cartao
    repack_inner: str | None = None  # ... zipando com este nome interno
    dst: str | None = None           # renomear rel -> dst
    trash: bool = False              # mover rel para a lixeira


@dataclass
class Plan:
    changes: list[Change] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    trash_meta: dict = field(default_factory=dict)
    trash_dir: Path | None = None
    backup_dir: Path | None = None

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class ListEntry:
    """Uma linha de favorites.lst ou recent.lst."""
    index: int              # posicao no arquivo (0 = primeira)
    rel: str                # SIS/arquivo
    display: str
    game: "Game | None"     # None: a linha aponta para um jogo que nao esta no cartao


class _Texts:
    """Agrupa as edicoes de listas de um plano (um Change por arquivo)."""

    def __init__(self, root: Path):
        self.root = root
        self.files: dict[str, lists.TextFile] = {}

    def csv(self, rel: str) -> lists.TextFile:
        if rel not in self.files:
            self.files[rel] = lists.open_csv(self.root, rel)
        return self.files[rel]

    def lst(self, rel: str) -> lists.TextFile:
        if rel not in self.files:
            self.files[rel] = lists.open_lst(self.root, rel)
        return self.files[rel]

    def changes(self) -> list[Change]:
        out = []
        for rel, tf in self.files.items():
            if not tf.changed:
                continue
            if not tf.exists and rel == CORES_XML:
                tf.lines.insert(0, '<?xml version="1.0" encoding="utf-8" ?>\n')
            out.append(Change(rel, "editar" if tf.exists else "criar", "; ".join(tf.notes), content=tf.render()))
        return out


# --------------------------------------------------------------------------- cartao

class Card:
    def __init__(self, root: Path | str):
        self.root = Path(root).expanduser()
        self._cache: dict[str, tuple[tuple, list[Game]]] = {}

    @property
    def cubegm(self) -> Path:
        return self.root / "cubegm"

    def problems(self) -> list[str]:
        if not self.root.is_dir():
            return [f"Pasta não encontrada: {self.root}"]
        out = []
        if not (self.cubegm / "cores" / "config.xml").is_file():
            out.append("Não parece o cartão do R36S: falta cubegm/cores/config.xml.")
        if not os.access(self.root, os.W_OK):
            out.append("Sem permissao de escrita no cartão.")
        return out

    def safe_path(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError(f"caminho fora do cartão: {rel}")
        return p

    # ------------------------------------------------------------------ leitura
    def rom_exts(self, system: str) -> set[str]:
        s = SYSTEMS[system]
        exts = {e.lower() for e in s.exts} | {".zip"}
        if system == "MAME":
            exts.add(".fba")
        return exts

    def library(self, system: str) -> list[Game]:
        """Jogos de um sistema (arquivos de ROM presentes na pasta). Usa cache por mtime."""
        d = self.root / system
        if system not in SYSTEMS or not d.is_dir():
            return []
        key = tuple(_mtime(p) for p in (d, d / "filelist.csv", d / "images",
                                         self.cubegm / "favorites.lst", self.cubegm / "cores" / "filelist.xml"))
        hit = self._cache.get(system)
        if hit and hit[0] == key:
            return hit[1]

        names: dict[str, tuple[str, str]] = {}
        csvp = d / "filelist.csv"
        if csvp.is_file():
            for line in csvp.read_text("utf-8-sig", errors="replace").splitlines():
                f = csv_fields(line)
                if f and f[0]:
                    names.setdefault(f[0], (f[1] if len(f) > 1 else "", f[2] if len(f) > 2 else ""))

        covers: dict[str, list[str]] = {}
        img = d / "images"
        if img.is_dir():
            for e in os.scandir(img):
                if e.name.lower().endswith(".png"):
                    stem = e.name[:-4]
                    m = re.fullmatch(r"(.*)\(\d+\)", stem)
                    covers.setdefault(stem, []).append(e.name)
                    if m:
                        covers.setdefault(m.group(1), []).append(e.name)

        favs = {lst_fields(ln)[0] for ln in self._read_lines("cubegm/favorites.lst")}
        cores = self._core_map()
        exts = self.rom_exts(system)
        games = []
        for e in os.scandir(d):
            if not e.is_file() or Path(e.name).suffix.lower() not in exts:
                continue
            disp, cn = names.get(e.name, ("", ""))
            stem = Path(e.name).stem
            rel = f"{system}/{e.name}"
            games.append(Game(
                system=system, filename=e.name, display=disp or stem, cn=cn or disp or stem,
                size=e.stat().st_size, covers=sorted(set(covers.get(stem, []))),
                favorite=rel in favs, in_list=e.name in names, core=cores.get(rel),
            ))
        games.sort(key=lambda g: g.display.lower())
        self._cache[system] = (key, games)
        return games

    def game(self, system: str, filename: str) -> Game | None:
        if system not in SYSTEMS or "/" in filename or filename.startswith("."):
            return None
        return next((g for g in self.library(system) if g.filename == filename), None)

    def summary(self) -> dict[str, int]:
        return {s: len(self.library(s)) for s in SYSTEMS if (self.root / s).is_dir()}

    def related_files(self, system: str, stem: str) -> list[str]:
        """Saves e states de um jogo (caminhos relativos ao cartão)."""
        pat = _related_re(stem)
        out = []
        saves = self.cubegm / "saves"
        if saves.is_dir():
            dirs = [saves, saves / system, saves / "cfg"]
            if system == "MAME":
                dirs += [p for p in (saves / "mame2000").glob("*") if p.is_dir()]
            for dd in dirs:
                if dd.is_dir():
                    out += [str(p.relative_to(self.root)) for p in dd.iterdir() if p.is_file() and pat.fullmatch(p.name)]
        states = self.cubegm / "states" / system
        if states.is_dir():
            out += [str(p.relative_to(self.root)) for p in states.iterdir() if p.is_file() and pat.fullmatch(p.name)]
        return sorted(out)

    def stem_elsewhere(self, system: str, stem: str) -> list[str]:
        """Outros sistemas com ROM de mesmo nome (dividem a pasta única de saves)."""
        return [s for s in SYSTEMS if s != system and any(g.stem == stem for g in self.library(s))]

    def known_arcade(self) -> set[str]:
        names = {g.stem.lower() for g in self.library("MAME")}
        csvp = self.root / "MAME" / "filelist.csv"
        if csvp.is_file():
            for line in csvp.read_text("utf-8-sig", errors="replace").splitlines():
                f = csv_fields(line)
                if f and f[0]:
                    names.add(Path(f[0]).stem.lower())
        return names

    def cores_for(self, rom_ext: str | None) -> list[tuple[str, str]]:
        """(nome, arquivo .so) dos nucleos do config.xml que aceitam a extensão."""
        cfg = self.cubegm / "cores" / "config.xml"
        if not rom_ext or not cfg.is_file():
            return []
        text = cfg.read_text("utf-8", errors="replace")
        want = rom_ext.lstrip(".").upper()
        out = []
        for block in re.findall(r"<core>(.*?)</core>", text, re.S):
            m = re.search(r'emucore\s+name="([^"]*)"\s+file="([^"]+)"', block)
            exts = re.findall(r"<supported_extensions>\s*(\w+)\s*</supported_extensions>", block)
            if m and want in (e.upper() for e in exts):
                out.append((m.group(1), m.group(2)))
        return out

    def rom_ext_of(self, game: Game) -> str | None:
        """Extensão que decide o emulador (a da ROM dentro do zip, se houver)."""
        ext = Path(game.filename).suffix.lower()
        if ext != ".zip" or game.system == "MAME":
            return ext
        try:
            with zipfile.ZipFile(self.root / game.rel) as z:
                for n in z.namelist():
                    if not n.endswith("/"):
                        return Path(n).suffix.lower()
        except (zipfile.BadZipFile, OSError):
            return None
        return None

    def existing_core(self, rel_rom: str) -> str | None:
        return self._core_map().get(rel_rom)

    def _core_map(self) -> dict[str, str]:
        out = {}
        for ln in self._read_lines(CORES_XML):
            m = re.search(r'<file name="([^"]+)" core="([^"]+)"', ln)
            if m:
                out[m.group(1)] = m.group(2)
        return out

    def _read_lines(self, rel: str) -> list[str]:
        p = self.root / rel
        return p.read_text("utf-8", errors="replace").splitlines() if p.is_file() else []

    def _lst_line_for(self, rel_rom: str) -> list[str] | None:
        for ln in self._read_lines("cubegm/allfiles.lst"):
            if ln.startswith(rel_rom + "|"):
                return lst_fields(ln)
        return None

    # ------------------------------------------------------------------ planos
    def plan(self, analysis: Analysis, rom_path: Path, cover_png: bytes | None, stem: str, display: str,
             core: str = "", update_allfiles: bool = True, overwrite: bool = False) -> Plan:
        """Adicionar um jogo novo."""
        plan = Plan()
        if analysis.status == "error" or not analysis.system:
            plan.errors.append("A ROM não passou na analise.")
            return plan
        stem = sanitize_stem(stem)
        display = sanitize_display(display) or stem
        if not stem:
            plan.errors.append("Nome de arquivo vazio.")
            return plan
        folder = analysis.system
        filename = stem + (analysis.target_ext or "")
        rel_rom = f"{folder}/{filename}"
        exists = (self.root / rel_rom).exists()
        if exists and not overwrite:
            plan.errors.append(f"Já existe {rel_rom} no cartão. Marque 'substituir' ou mude o nome.")
            return plan
        plan.changes.append(Change(
            rel=rel_rom, action="substituir" if exists else "criar",
            desc="ROM" + (" (compactada em .zip)" if analysis.repack == "zip" else ""),
            src=rom_path, repack_inner=(analysis.inner_name if analysis.repack == "zip" else None),
        ))
        if cover_png:
            rel_img = f"{folder}/images/{stem}.png"
            plan.changes.append(Change(rel_img, "substituir" if (self.root / rel_img).exists() else "criar",
                                       "Capa 320x240", content=cover_png))

        t = _Texts(self.root)
        f = t.csv(f"{folder}/filelist.csv")
        f.remove(csv_is(filename), "linha antiga substituida")
        f.append(csv_line([filename, display, display]))
        if update_allfiles:
            a = t.lst("cubegm/allfiles.lst")
            a.remove(lst_startswith(rel_rom), "linha antiga substituida")
            a.append(lst_line(rel_rom, display))
        if core:
            if core not in {c for _, c in self.cores_for(analysis.rom_ext)}:
                plan.errors.append(f"Núcleo {core} não aceita {analysis.rom_ext}.")
            else:
                x = t.lst(CORES_XML)
                x.remove(xml_is(rel_rom))
                x.append(f'<file name="{rel_rom}" core="{core}" />\n', f"forçar {core}")
        plan.changes += t.changes()
        return plan

    def plan_edit(self, game: Game, new_stem: str, display: str, core: str | None) -> Plan:
        """Renomear arquivo, mudar nome no menu e/ou emulador. `core=None` = não mexer."""
        plan = Plan()
        new_stem = sanitize_stem(new_stem)
        display = sanitize_display(display) or new_stem
        if not new_stem:
            plan.errors.append("Nome de arquivo vazio.")
            return plan
        ext = Path(game.filename).suffix
        new_file = new_stem + ext
        old_rel, new_rel = game.rel, f"{game.system}/{new_file}"
        renaming = new_file != game.filename

        if renaming:
            dst = self.root / new_rel
            if dst.exists() and not _same_file(dst, self.root / old_rel):
                plan.errors.append(f"Já existe {new_rel}.")
                return plan
            if game.system == "MAME":
                plan.warnings.append("Romsets de arcade precisam do nome original; renomear costuma impedir o jogo de abrir.")
            plan.changes.append(Change(old_rel, "renomear", f"→ {new_file}", dst=new_rel))
            for c in game.covers:
                new_c = new_stem + c[len(game.stem):]
                plan.changes.append(Change(f"{game.system}/images/{c}", "renomear", f"→ {new_c}",
                                           dst=f"{game.system}/images/{new_c}"))
            others = self.stem_elsewhere(game.system, game.stem)
            for r in self.related_files(game.system, game.stem):
                shared = "/" not in r[len("cubegm/saves/"):] and r.startswith("cubegm/saves/")
                if shared and others:
                    plan.warnings.append(f"{r} não foi renomeado: {', '.join(others)} tem jogo com o mesmo nome.")
                    continue
                newname = new_stem + Path(r).name[len(game.stem):]
                newr = str(Path(r).parent / newname)
                if (self.root / newr).exists():
                    plan.warnings.append(f"{newr} já existe; {r} mantido.")
                    continue
                plan.changes.append(Change(r, "renomear", f"→ {newname}", dst=newr))

        cn = display if game.cn in ("", game.display, game.stem) else game.cn
        t = _Texts(self.root)
        f = t.csv(f"{game.system}/filelist.csv")
        if game.in_list:
            f.replace(csv_is(game.filename), lambda ln: csv_line([new_file, display, cn]), "linha alterada")
        else:
            f.append(csv_line([new_file, display, cn]))
        if renaming or display != game.display or cn != game.cn:
            for rel in LIST_FILES:
                lf = t.lst(rel)
                lf.replace(lst_startswith(old_rel), lambda ln: _relist(ln, new_rel, display, cn), "linha alterada")
        x = t.lst(CORES_XML)
        new_core = game.core if core is None else (core or None)
        if new_core and core:
            if core not in {c for _, c in self.cores_for(self.rom_ext_of(game))}:
                plan.errors.append(f"Núcleo {core} não aceita este jogo.")
        if (new_core != game.core) or (renaming and game.core):
            x.remove(xml_is(old_rel), "entrada antiga removida")
            if new_core:
                x.append(f'<file name="{new_rel}" core="{new_core}" />\n', f"forçar {new_core}")
        plan.changes += t.changes()
        if not plan.changes:
            plan.errors.append("Nada mudou.")
        return plan

    def plan_cover(self, game: Game, png: bytes | None) -> Plan:
        """Trocar (png) ou remover (None) a capa. A antiga vai para a lixeira."""
        plan = Plan()
        main = f"{game.system}/images/{game.stem}.png"
        if png is None:
            if not game.covers:
                plan.errors.append("Este jogo não tem capa.")
            for c in game.covers:
                plan.changes.append(Change(f"{game.system}/images/{c}", "excluir", "capa para a lixeira", trash=True))
            plan.trash_meta = {"kind": "capa", "label": f"Capa de {game.display}", "system": game.system}
        else:
            plan.changes.append(Change(main, "substituir" if (self.root / main).exists() else "criar",
                                       "Capa 320x240", content=png))
        return plan

    # ------------------------------------------------------------------ favoritos e recentes
    FAVORITES = "cubegm/favorites.lst"
    RECENT = "cubegm/recent.lst"

    def list_entries(self, rel_list: str) -> list[ListEntry]:
        out = []
        for i, ln in enumerate(self._read_lines(rel_list)):
            if not ln.strip():
                continue
            f = lst_fields(ln)
            rel = f[0]
            game = None
            if rel.count("/") == 1:
                system, filename = rel.split("/")
                game = self.game(system, filename)
            out.append(ListEntry(i, rel, (f[1] if len(f) > 1 and f[1] else rel), game))
        return out

    def favorites(self) -> list[ListEntry]:
        return self.list_entries(self.FAVORITES)

    def recent(self) -> list[ListEntry]:
        """Jogados recentemente (o aparelho grava), sem repetir e so os que existem."""
        seen, out = set(), []
        for e in self.list_entries(self.RECENT):
            if e.game and e.rel not in seen:
                seen.add(e.rel)
                out.append(e)
        return out

    def plan_favorite_move(self, rel: str, where: str) -> Plan:
        plan = Plan()
        t = _Texts(self.root)
        t.lst(self.FAVORITES).move(lst_startswith(rel), where, f"{rel}: {where}")
        plan.changes += t.changes()
        return plan

    def plan_favorites_remove(self, rels: list[str]) -> Plan:
        plan = Plan()
        t = _Texts(self.root)
        wanted = set(rels)
        t.lst(self.FAVORITES).remove(lambda ln: lst_fields(ln)[0] in wanted, "removido dos favoritos")
        plan.changes += t.changes()
        if not plan.changes:
            plan.errors.append("Nenhum dos jogos escolhidos está nos favoritos.")
        return plan

    def plan_favorites_clean(self) -> Plan:
        """Tira as linhas que apontam para jogos que nao estao no cartao (ou corrompidas)."""
        plan = Plan()
        broken = {e.index for e in self.favorites() if e.game is None}
        t = _Texts(self.root)
        f = t.lst(self.FAVORITES)
        if broken:
            keep = [ln for i, ln in enumerate(f.lines) if i not in broken]
            f.lines, f.changed = keep, True
            f.notes.append(f"{len(broken)} linha(s) de jogo inexistente removida(s)")
        plan.changes += t.changes()
        if not plan.changes:
            plan.errors.append("Não há favoritos quebrados.")
        return plan

    def plan_favorite(self, game: Game, on: bool) -> Plan:
        plan = Plan()
        t = _Texts(self.root)
        f = t.lst("cubegm/favorites.lst")
        f.remove(lst_startswith(game.rel), "removido dos favoritos")
        if on:
            base = self._lst_line_for(game.rel)
            if base and len(base) >= 5:
                line = "|".join([game.rel, game.display, game.display.upper(), base[3], base[4]]) + "\n"
            else:
                line = lst_line(game.rel, game.display, game.cn)
            f.append(line, "adicionado aos favoritos")
        plan.changes += t.changes()
        return plan

    def plan_delete(self, game: Game, with_saves: bool = False) -> Plan:
        plan = Plan()
        plan.changes.append(Change(game.rel, "excluir", "ROM para a lixeira", trash=True))
        for c in game.covers:
            plan.changes.append(Change(f"{game.system}/images/{c}", "excluir", "capa para a lixeira", trash=True))
        related = self.related_files(game.system, game.stem)
        if with_saves:
            others = self.stem_elsewhere(game.system, game.stem)
            for r in related:
                shared = r.startswith("cubegm/saves/") and "/" not in r[len("cubegm/saves/"):]
                if shared and others:
                    plan.warnings.append(f"{r} mantido: {', '.join(others)} tem jogo com o mesmo nome.")
                    continue
                plan.changes.append(Change(r, "excluir", "save/state para a lixeira", trash=True))
        elif related:
            plan.warnings.append(f"{len(related)} save(s)/state(s) continuam no cartão.")

        t = _Texts(self.root)
        removed: dict[str, list[str]] = {}
        removed_csv = t.csv(f"{game.system}/filelist.csv").remove(csv_is(game.filename), "linha removida")
        if removed_csv:
            removed[f"{game.system}/filelist.csv"] = removed_csv
        for rel in LIST_FILES:
            r = t.lst(rel).remove(lst_startswith(game.rel), "linha removida")
            if r:
                removed[rel] = r
        r = t.lst(CORES_XML).remove(xml_is(game.rel), "entrada removida")
        if r:
            removed[CORES_XML] = r
        plan.changes += t.changes()
        plan.trash_meta = {"kind": "jogo", "label": game.display, "system": game.system,
                           "rel": game.rel, "lines": removed}
        return plan

    def plan_restore(self, trash_dir: Path) -> Plan:
        """Devolve os arquivos de uma entrada da lixeira e as linhas das listas."""
        plan = Plan()
        meta = json.loads((trash_dir / "manifest.json").read_text("utf-8"))
        for rel in meta.get("files", []):
            if (self.root / rel).exists():
                plan.errors.append(f"Já existe {rel} no cartão; renomeie ou exclua antes de restaurar.")
            plan.changes.append(Change(rel, "criar", "restaurar da lixeira", src=trash_dir / "files" / rel))
        t = _Texts(self.root)
        for rel, lines in meta.get("lines", {}).items():
            tf = t.csv(rel) if rel.endswith(".csv") else t.lst(rel)
            for ln in lines:
                key = ln.split("|")[0] if not rel.endswith(".csv") else None
                if key and any(x.startswith(key + "|") for x in tf.lines):
                    continue
                if ln not in tf.lines:
                    tf.append(ln if ln.endswith(("\n", "\r")) else ln + tf.newline, "linha restaurada")
        plan.changes += t.changes()
        return plan

    # ------------------------------------------------------------------ escrita
    def apply(self, plan: Plan, backup_root: Path, trash_root: Path | None = None) -> Path:
        """Executa o plano. Faz backup do que será sobrescrito e move exclusoes para a lixeira."""
        if not plan.ok:
            raise ValueError("; ".join(plan.errors))
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = backup_root / stamp
        for ch in plan.changes:
            if ch.content is not None or ch.src is not None:
                cur = self.root / ch.rel
                if cur.exists():
                    dst = backup / ch.rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(cur, dst)
        plan.backup_dir = backup if backup.exists() else None

        trashed = [ch for ch in plan.changes if ch.trash]
        if trashed or (plan.trash_meta.get("lines") and trash_root is not None):
            if trash_root is None:
                raise ValueError("lixeira não configurada")
            tdir = trash_root / stamp
            tdir.mkdir(parents=True, exist_ok=True)
            for ch in trashed:
                dst = tdir / "files" / ch.rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(self.safe_path(ch.rel), dst)
            meta = dict(plan.trash_meta, files=[ch.rel for ch in trashed], date=stamp)
            (tdir / "manifest.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
            plan.trash_dir = tdir

        for ch in plan.changes:
            if ch.dst:
                src, dst = self.safe_path(ch.rel), self.safe_path(ch.dst)
                if dst.exists() and not _same_file(src, dst):
                    raise FileExistsError(ch.dst)
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.rename(src, dst)

        for ch in plan.changes:
            if ch.trash or ch.dst:
                continue
            dst = self.safe_path(ch.rel)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if ch.content is not None:
                _atomic_write(dst, lambda f, c=ch.content: f.write(c))
            elif ch.repack_inner:
                _atomic_zip(dst, ch.src, ch.repack_inner)
            elif ch.src is not None:
                _atomic_write(dst, lambda f, s=ch.src: _copy_into(s, f))
        self._cache.clear()
        return backup


# --------------------------------------------------------------------------- lixeira

def trash_entries(trash_root: Path) -> list[dict]:
    out = []
    if trash_root.is_dir():
        for d in sorted(trash_root.iterdir(), reverse=True):
            m = d / "manifest.json"
            if m.is_file():
                meta = json.loads(m.read_text("utf-8"))
                meta["id"] = d.name
                meta["size"] = sum(p.stat().st_size for p in (d / "files").rglob("*") if p.is_file())
                out.append(meta)
    return out


# --------------------------------------------------------------------------- utilitarios

def _relist(line: str, new_rel: str, display: str, cn: str) -> str:
    f = lst_fields(line)
    initials = f[4] if len(f) >= 5 and len(f) > 3 and f[3] == cn else cn.upper()
    end = line[len(line.rstrip("\r\n")):]
    return "|".join([new_rel, display, display.upper(), cn, initials]) + (end or "\n")


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return 0


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _copy_into(src: Path, f) -> None:
    with open(src, "rb") as r:
        shutil.copyfileobj(r, f, 1024 * 1024)


def _keep_mode(tmp: str, dst: Path) -> None:
    """mkstemp cria com 0600; usa a permissao do arquivo antigo ou 0644."""
    try:
        mode = dst.stat().st_mode & 0o777 if dst.exists() else 0o644
        os.chmod(tmp, mode)
    except OSError:
        pass  # FAT32 ignora permissoes


def _atomic_write(dst: Path, writer) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".retrobox-", dir=dst.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            writer(f)
            f.flush()
            os.fsync(f.fileno())
        _keep_mode(tmp, dst)
        os.replace(tmp, dst)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _atomic_zip(dst: Path, src: Path, inner: str) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".retrobox-", dir=dst.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            z.write(src, arcname=inner)
        _keep_mode(tmp, dst)
        os.replace(tmp, dst)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
