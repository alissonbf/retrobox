"""Webapp local para gerenciar o conteúdo do cartão do R36S."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path, PurePath
from urllib.parse import quote, urlencode

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .analyze import Analysis, Check, analyze
from .backup import backup_files, make_backup, plan_restore_backup
from .card import Card, Game, Plan, sanitize_stem, trash_entries
from .maintenance import MAX_ITEMS, plan_fix, scan
from . import media as mediamod
from . import settings as settingsmod
from .savefiles import is_save_path, list_saves, plan_delete_saves, plan_upload_save
from .cover import make_cover
from .systems import SYSTEMS

HERE = Path(__file__).parent
DATA = Path(os.environ.get("RETROBOX_DATA", Path.cwd() / "data")).resolve()
JOBS = DATA / "jobs"
BACKUPS = DATA / "backups"
TRASH = DATA / "trash"
CONFIG = DATA / "config.json"
PAGE_SIZE = 60

app = FastAPI(title="RetroBox")


@app.middleware("http")
async def htmx_history(request: Request, call_next):
    """Tela gerada por um envio (POST) nao entra no historico do navegador: o endereco dela so aceita POST,
    entao F5 ou Voltar dariam erro. Se o POST redireciona (303), o htmx segue e registra a pagina final."""
    response = await call_next(request)
    if request.method == "POST" and request.headers.get("hx-request") and not 300 <= response.status_code < 400:
        response.headers["HX-Push-Url"] = "false"
    return response
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")
# {{ "SFC" | console }} -> "Super Nintendo": as telas mostram o console, nao o codigo da pasta
# {{ "SFC/Jogo.zip" | dom_id }} -> id estavel e seguro para HTML (o htmx devolve o foco ao elemento de mesmo id)
templates.env.filters["dom_id"] = lambda text: "i" + hashlib.sha1(str(text).encode("utf-8", "surrogateescape")).hexdigest()[:10]
templates.env.filters["console"] = lambda code: SYSTEMS[code].label if code in SYSTEMS else code


def fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def fmt_date(stamp: str) -> str:
    try:
        return datetime.strptime(stamp[:15], "%Y%m%d-%H%M%S").strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return stamp


class _AssetVersion:
    """?v= dos arquivos estaticos: a data do mais recente. Muda quando um CSS/JS muda (o servidor
    nao reinicia por isso), entao o navegador nunca fica com uma versao velha guardada."""

    def __str__(self) -> str:
        static = Path(__file__).parent / "static"
        return str(max(p.stat().st_mtime_ns for p in static.rglob("*") if p.is_file()) // 1_000_000_000)


templates.env.globals.update(fmt_size=fmt_size, fmt_date=fmt_date, asset_v=_AssetVersion())


# ------------------------------------------------------------------ configuracao
def load_config() -> dict:
    cfg = {"card": os.environ.get("RETROBOX_CARD", "")}
    if CONFIG.is_file():
        cfg.update({k: v for k, v in json.loads(CONFIG.read_text()).items() if v})
    return cfg


def save_config(cfg: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


_cards: dict[str, Card] = {}


def current_card() -> Card | None:
    path = load_config().get("card")
    if not path:
        return None
    if path not in _cards:  # reaproveita o cache da biblioteca entre requisicoes
        _cards.clear()
        _cards[path] = Card(path)
    return _cards[path]


def ready_card() -> Card:
    card = current_card()
    if not card or card.problems():
        raise HTTPException(409, "Configure uma pasta de cartão válida na aba Cartão.")
    return card


SANDBOX_MARK = ".retrobox-teste"  # criado por scripts/make_sandbox.py


def card_info() -> dict | None:
    """Cartao em uso, para a barra do topo: nome, caminho e se e um cartao de teste."""
    path = load_config().get("card")
    if not path:
        return None
    p = Path(path)
    try:
        inside_data = p.resolve().is_relative_to(DATA)
    except OSError:
        inside_data = False
    return {"name": p.name or str(p), "path": str(p), "test": (p / SANDBOX_MARK).is_file() or inside_data}


# funcao global dos templates: {% set ci = card_info() %}. Vale ate para rotas que montam o template direto.
templates.env.globals["card_info"] = card_info


def page(request: Request, name: str, ctx: dict, status_code: int = 200) -> HTMLResponse:
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    if exc.status_code == 409 and request.method == "GET":
        return RedirectResponse("/settings", status_code=303)
    name = "_error.html" if request.headers.get("x-fragment") else "error.html"
    return page(request, name, {"msg": exc.detail}, status_code=exc.status_code)


# ------------------------------------------------------------------ cartao
@app.get("/")
def root():
    card = current_card()
    return RedirectResponse("/games" if card and not card.problems() else "/settings", status_code=303)


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    card = current_card()
    problems = card.problems() if card else ["Informe a pasta do cartão SD."]
    return page(request, "settings.html", {
        "tab": "settings", "card": card, "problems": problems,
        "summary": card.summary() if card and not problems else {},
    })


@app.post("/settings")
def settings(card: str = Form(...)):
    cfg = load_config()
    cfg["card"] = card.strip()
    save_config(cfg)
    return RedirectResponse("/settings", status_code=303)


# ------------------------------------------------------------------ biblioteca
@app.get("/games", response_class=HTMLResponse)
def games(request: Request, system: str = "", q: str = "", f: str = "", page: int = 1):
    card = ready_card()
    summary = card.summary()
    if system and system not in SYSTEMS:
        system = ""
    pool: list[Game] = card.library(system) if system else [g for s in summary for g in card.library(s)]
    if not system:
        pool = sorted(pool, key=lambda g: g.display.lower())
    if q:
        needle = q.lower()
        pool = [g for g in pool if needle in g.display.lower() or needle in g.filename.lower() or needle in g.cn.lower()]
    if f == "fav":
        pool = [g for g in pool if g.favorite]
    elif f == "nocover":
        pool = [g for g in pool if not g.covers]
    elif f == "unlisted":
        pool = [g for g in pool if not g.in_list]
    pages = max(1, math.ceil(len(pool) / PAGE_SIZE))
    pg = min(max(page, 1), pages)

    def qs(**over) -> str:
        params = {"system": system, "q": q, "f": f, "page": pg}
        params.update(over)
        return urlencode({k: v for k, v in params.items() if v not in ("", None)})

    return templates.TemplateResponse(request, "games.html", {
        "tab": "games", "summary": summary, "total_all": sum(summary.values()), "systems": SYSTEMS,
        "system": system, "q": q, "f": f, "page": pg, "pages": pages, "count": len(pool),
        "games": pool[(pg - 1) * PAGE_SIZE: pg * PAGE_SIZE], "qs": qs,
    })


@app.get("/cover/{system}/{name}")
def cover_file(system: str, name: str):
    card = ready_card()
    if system not in SYSTEMS or "/" in name or not name.lower().endswith(".png"):
        raise HTTPException(404)
    p = card.root / system / "images" / name
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-cache"})


def _game(system: str, filename: str) -> tuple[Card, Game]:
    card = ready_card()
    g = card.game(system, filename)
    if not g:
        raise HTTPException(404, "Jogo não encontrado no cartão.")
    return card, g


def _game_url(g: Game) -> str:
    return f"/game/{g.system}/{quote(g.filename)}"


@app.get("/game/{system}/{filename}", response_class=HTMLResponse)
def game_page(request: Request, system: str, filename: str):
    card, g = _game(system, filename)
    return page(request, "game.html", {
        "tab": "games", "g": g, "system": SYSTEMS[system], "size": fmt_size(g.size),
        "related": card.related_files(system, g.stem), "cores": card.cores_for(card.rom_ext_of(g)),
    })


def _confirm(request: Request, plan: Plan, title: str, action: str, back: str, hidden: dict,
             button: str = "Confirmar", danger: bool = False, preview: dict | None = None, tab="games"):
    return page(request, "confirm.html", {
        "tab": tab, "plan": plan, "title": title, "action": action, "back": back, "hidden": hidden,
        "button": button, "danger": danger, "preview": preview,
    })


def _done(request: Request, plan: Plan, title: str, links: list[tuple[str, str]], tab="games"):
    return page(request, "done.html", {"tab": tab, "plan": plan, "title": title, "links": links})


@app.post("/game/{system}/{filename}/edit", response_class=HTMLResponse)
def game_edit(request: Request, system: str, filename: str, display: str = Form(""), stem: str = Form(""),
              core: str | None = Form(None), confirm: str | None = Form(None)):
    card, g = _game(system, filename)
    plan = card.plan_edit(g, stem or g.stem, display, core)
    if not confirm:
        hidden = {"display": display, "stem": stem}
        if core is not None:
            hidden["core"] = core
        return _confirm(request, plan, f"Editar {g.display}", f"{_game_url(g)}/edit", _game_url(g), hidden, "Salvar")
    card.apply(plan, BACKUPS, TRASH)
    new = card.game(system, sanitize_stem(stem or g.stem) + PurePath(g.filename).suffix) or g
    return _done(request, plan, "Jogo atualizado", [("Ver jogo", _game_url(new)), ("Voltar à lista", f"/games?system={system}")])


@app.post("/game/{system}/{filename}/favorite")
def game_favorite(system: str, filename: str, on: str = Form("1")):
    card, g = _game(system, filename)
    plan = card.plan_favorite(g, on == "1")
    if plan.changes:
        card.apply(plan, BACKUPS, TRASH)
    return RedirectResponse(_game_url(g), status_code=303)


@app.post("/game/{system}/{filename}/cover", response_class=HTMLResponse)
async def game_cover(request: Request, system: str, filename: str, image: UploadFile | None = File(None),
                     cover_mode: str = Form("crop"), job: str = Form(""), confirm: str | None = Form(None)):
    card, g = _game(system, filename)
    if confirm:
        png = (_job_dir(job) / "cover.png").read_bytes()
        plan = card.plan_cover(g, png)
        card.apply(plan, BACKUPS, TRASH)
        shutil.rmtree(_job_dir(job), ignore_errors=True)
        return _done(request, plan, "Capa atualizada", [("Ver jogo", _game_url(g)), ("Voltar à lista", f"/games?system={system}")])
    if image is None or not image.filename:
        raise HTTPException(400, "Escolha uma imagem.")
    try:
        png = make_cover(await image.read(), cover_mode)
    except Exception as e:
        raise HTTPException(400, f"Não consegui ler a imagem: {e}")
    job_id = str(uuid.uuid4())
    (JOBS / job_id).mkdir(parents=True)
    (JOBS / job_id / "cover.png").write_bytes(png)
    (JOBS / job_id / "job.json").write_text("{}")
    plan = card.plan_cover(g, png)
    preview = {"new": f"/jobs/{job_id}/cover.png",
               "old": f"/cover/{system}/{quote(g.covers[0])}" if g.covers else None}
    return _confirm(request, plan, f"Nova capa para {g.display}", f"{_game_url(g)}/cover", _game_url(g),
                    {"job": job_id}, "Usar esta capa", preview=preview)


@app.post("/game/{system}/{filename}/cover/remove", response_class=HTMLResponse)
def game_cover_remove(request: Request, system: str, filename: str, confirm: str | None = Form(None)):
    card, g = _game(system, filename)
    plan = card.plan_cover(g, None)
    if not confirm:
        return _confirm(request, plan, f"Remover capa de {g.display}", f"{_game_url(g)}/cover/remove",
                        _game_url(g), {}, "Remover capa", danger=True)
    card.apply(plan, BACKUPS, TRASH)
    return _done(request, plan, "Capa removida", [("Ver jogo", _game_url(g))])


@app.post("/game/{system}/{filename}/delete", response_class=HTMLResponse)
def game_delete(request: Request, system: str, filename: str, with_saves: str | None = Form(None),
                confirm: str | None = Form(None)):
    card, g = _game(system, filename)
    plan = card.plan_delete(g, bool(with_saves))
    if not confirm:
        return _confirm(request, plan, f"Excluir {g.display}", f"{_game_url(g)}/delete", _game_url(g),
                        {"with_saves": "1"} if with_saves else {}, "Excluir", danger=True)
    card.apply(plan, BACKUPS, TRASH)
    return _done(request, plan, f"{g.display} excluído", [("Voltar à lista", f"/games?system={system}"), ("Abrir lixeira", "/trash")])


@app.post("/game/{system}/{filename}/saves", response_class=HTMLResponse)
async def game_save_upload(request: Request, system: str, filename: str, file: UploadFile | None = File(None),
                           job: str = Form(""), confirm: str | None = Form(None)):
    card, g = _game(system, filename)
    if confirm:
        d = _job_dir(job)
        meta = json.loads((d / "job.json").read_text())
        plan = plan_upload_save(card, g, meta["name"], (d / "save.bin").read_bytes())
        card.apply(plan, BACKUPS, TRASH)
        shutil.rmtree(d, ignore_errors=True)
        return _done(request, plan, "Save enviado", [("Ver jogo", _game_url(g)), ("Saves", "/saves")])
    if file is None or not file.filename:
        raise HTTPException(400, "Escolha um arquivo.")
    data = await file.read()
    plan = plan_upload_save(card, g, file.filename, data)
    job_id = str(uuid.uuid4())
    (JOBS / job_id).mkdir(parents=True)
    (JOBS / job_id / "save.bin").write_bytes(data)
    (JOBS / job_id / "job.json").write_text(json.dumps({"name": PurePath(file.filename).name}))
    return _confirm(request, plan, f"Enviar save para {g.display}", f"{_game_url(g)}/saves", _game_url(g),
                    {"job": job_id}, "Gravar no cartão")


# ------------------------------------------------------------------ manutencao
@app.get("/maintenance", response_class=HTMLResponse)
def maintenance_page(request: Request):
    card = ready_card()
    issues = scan(card)
    return page(request, "maintenance.html", {
        "tab": "maintenance", "issues": issues, "max_items": MAX_ITEMS,
        "problems": sum(1 for i in issues if i.count and i.level in ("error", "warn")),
    })


@app.post("/maintenance/fix", response_class=HTMLResponse)
def maintenance_fix(request: Request, issue: str = Form(...), confirm: str | None = Form(None)):
    card = ready_card()
    plan = plan_fix(card, issue)
    if not confirm:
        title = next((i.title for i in scan(card) if i.id == issue), "Correção")
        return _confirm(request, plan, title, "/maintenance/fix", "/maintenance", {"issue": issue},
                        "Corrigir", tab="maintenance")
    card.apply(plan, BACKUPS, TRASH)
    return _done(request, plan, "Corrigido", [("Voltar à manutenção", "/maintenance")], tab="maintenance")


# ------------------------------------------------------------------ saves
SAVES_LIMIT = 500


@app.get("/saves", response_class=HTMLResponse)
def saves_page(request: Request, q: str = "", f: str = ""):
    card = ready_card()
    allsaves = list_saves(card)
    rows = allsaves
    if f == "orphan":
        rows = [s for s in rows if s.game is None]
    elif f in ("save", "state"):
        rows = [s for s in rows if s.kind == f]
    if q:
        n = q.lower()
        rows = [s for s in rows if n in s.rel.lower() or (s.game and n in s.game.display.lower())]
    return page(request, "saves.html", {
        "tab": "saves", "rows": rows[:SAVES_LIMIT], "count": len(rows), "more": len(rows) > SAVES_LIMIT,
        "total": len(allsaves), "orphans": sum(1 for s in allsaves if s.game is None), "q": q, "f": f,
    })


@app.get("/saves/file")
def saves_file(rel: str):
    card = ready_card()
    if not is_save_path(rel):
        raise HTTPException(404)
    p = card.safe_path(rel)
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, filename=p.name, media_type="application/octet-stream")


@app.post("/saves/delete", response_class=HTMLResponse)
def saves_delete(request: Request, rel: list[str] = Form([]), confirm: str | None = Form(None)):
    card = ready_card()
    if not rel:
        raise HTTPException(400, "Nenhum arquivo selecionado.")
    plan = plan_delete_saves(card, rel)
    if not confirm:
        return page(request, "confirm.html", {
            "tab": "saves", "plan": plan, "title": f"Excluir {len(rel)} save(s)/state(s)", "action": "/saves/delete",
            "back": "/saves", "hidden": {}, "hidden_multi": {"rel": rel}, "button": "Excluir", "danger": True,
            "preview": None,
        })
    card.apply(plan, BACKUPS, TRASH)
    return _done(request, plan, "Excluído", [("Voltar aos saves", "/saves"), ("Lixeira", "/trash")], tab="saves")


# ------------------------------------------------------------------ favoritos
# Gravam na hora (com copia de seguranca em data/backups), como o botao Favoritar da pagina do jogo:
# mudar um favorito e pequeno e se desfaz com outro clique. Tirar varios de uma vez passa pela previa.
SEARCH_LIMIT = 40


def _local(path: str, default: str) -> str:
    """So aceita caminho deste app para voltar depois de gravar (nunca um endereco de fora)."""
    return path if path.startswith("/") and not path.startswith("//") else default


def _game_by_rel(card: Card, rel: str) -> Game | None:
    if rel.count("/") != 1:
        return None
    system, filename = rel.split("/")
    return card.game(system, filename)


@app.get("/favorites", response_class=HTMLResponse)
def favorites_page(request: Request, q: str = ""):
    card = ready_card()
    favs = card.favorites()
    fav_rels = {e.rel for e in favs}
    results = []
    needle = q.strip().lower()
    if needle:
        for system in SYSTEMS:
            for g in card.library(system):
                if needle in g.display.lower() or needle in g.filename.lower():
                    results.append(g)
        results.sort(key=lambda g: g.display.lower())
    back = "/favorites" + (f"?q={quote(q)}" if q else "")
    return page(request, "favorites.html", {
        "tab": "favorites", "favs": favs, "fav_rels": fav_rels, "broken": sum(1 for e in favs if e.game is None),
        "recent": card.recent()[:24], "results": results[:SEARCH_LIMIT], "more": len(results) > SEARCH_LIMIT,
        "q": q, "back": back,
    })


@app.post("/favorites/toggle", response_class=HTMLResponse)
def favorites_toggle(request: Request, rel: str = Form(...), on: str = Form("1"), back: str = Form("/favorites")):
    card = ready_card()
    game = _game_by_rel(card, rel)
    if game:
        plan = card.plan_favorite(game, on == "1")
    elif on == "1":
        raise HTTPException(404, "Jogo não encontrado no cartão.")
    else:
        plan = card.plan_favorites_remove([rel])  # favorito de um jogo que ja nao esta no cartao
    if plan.changes:
        card.apply(plan, BACKUPS, TRASH)
    if request.headers.get("x-fragment"):  # estrela isolada (grade de jogos): devolve so a estrela nova
        return page(request, "_fav_star.html", {"rel": rel, "on": on == "1", "name": game.display if game else rel,
                                                "back": back})
    return RedirectResponse(_local(back, "/favorites"), status_code=303)


@app.post("/favorites/move")
def favorites_move(rel: str = Form(...), where: str = Form(...), back: str = Form("/favorites")):
    if where not in ("up", "down", "top", "bottom"):
        raise HTTPException(400, "Movimento inválido.")
    card = ready_card()
    plan = card.plan_favorite_move(rel, where)
    if plan.changes:
        card.apply(plan, BACKUPS, TRASH)
    return RedirectResponse(_local(back, "/favorites"), status_code=303)


@app.post("/favorites/remove", response_class=HTMLResponse)
def favorites_remove(request: Request, rel: list[str] = Form([]), confirm: str | None = Form(None)):
    card = ready_card()
    if not rel:
        raise HTTPException(400, "Nenhum favorito selecionado.")
    plan = card.plan_favorites_remove(rel)
    if not confirm:
        return page(request, "confirm.html", {
            "tab": "favorites", "plan": plan, "title": f"Tirar {len(rel)} jogo(s) dos favoritos",
            "action": "/favorites/remove", "back": "/favorites", "hidden": {}, "hidden_multi": {"rel": rel},
            "button": "Tirar dos favoritos", "danger": False, "preview": None,
        })
    card.apply(plan, BACKUPS, TRASH)
    return _done(request, plan, "Favoritos atualizados", [("Voltar aos favoritos", "/favorites")], tab="favorites")


@app.post("/favorites/clean", response_class=HTMLResponse)
def favorites_clean(request: Request, confirm: str | None = Form(None)):
    card = ready_card()
    plan = card.plan_favorites_clean()
    if not confirm:
        return _confirm(request, plan, "Limpar favoritos quebrados", "/favorites/clean", "/favorites", {},
                        "Limpar", tab="favorites")
    card.apply(plan, BACKUPS, TRASH)
    return _done(request, plan, "Favoritos limpos", [("Voltar aos favoritos", "/favorites")], tab="favorites")


# ------------------------------------------------------------------ backup
@app.get("/backup", response_class=HTMLResponse)
def backup_page(request: Request):
    card = ready_card()
    files = backup_files(card)
    return page(request, "backup.html", {"tab": "backup", "count": len(files),
                                          "size": sum(p.stat().st_size for p in files)})


@app.get("/backup/download")
def backup_download():
    card = ready_card()
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out = DATA / "exports" / f"r36s-backup-{stamp}.zip"
    make_backup(card, out)
    return FileResponse(out, filename=out.name, media_type="application/zip")


@app.post("/backup/restore", response_class=HTMLResponse)
async def backup_restore(request: Request, file: UploadFile | None = File(None), job: str = Form(""),
                         confirm: str | None = Form(None)):
    card = ready_card()
    if confirm:
        d = _job_dir(job)
        plan, _ = plan_restore_backup(card, d / "backup.zip")
        card.apply(plan, BACKUPS, TRASH)
        shutil.rmtree(d, ignore_errors=True)
        return _done(request, plan, "Backup restaurado", [("Ver saves", "/saves")], tab="backup")
    if file is None or not file.filename:
        raise HTTPException(400, "Escolha o arquivo do backup.")
    job_id = str(uuid.uuid4())
    d = JOBS / job_id
    d.mkdir(parents=True)
    with open(d / "backup.zip", "wb") as fh:
        shutil.copyfileobj(file.file, fh, 1024 * 1024)
    (d / "job.json").write_text("{}")
    plan, meta = plan_restore_backup(card, d / "backup.zip")
    title = "Restaurar backup" + (f" de {meta['date'].replace('T', ' ')}" if meta.get("date") else "")
    return _confirm(request, plan, title, "/backup/restore", "/backup", {"job": job_id}, "Restaurar", tab="backup")


# ------------------------------------------------------------------ midia
THUMBS = DATA / "thumbs"


def _media_cat(cat: str) -> str:
    if cat not in mediamod.CATEGORIES:
        raise HTTPException(404, "Categoria de mídia inválida.")
    return cat


@app.get("/media", response_class=HTMLResponse)
def media_page(request: Request, cat: str = "Music"):
    card = ready_card()
    cat = _media_cat(cat)
    files = mediamod.list_media(card, cat)
    return page(request, "media.html", {
        "tab": "media", "cat": cat, "c": mediamod.CATEGORIES[cat], "categories": mediamod.CATEGORIES,
        "summary": mediamod.media_summary(card), "files": files, "total": sum(f.size for f in files),
        "ffmpeg": mediamod.ffmpeg_path() is not None,
    })


def _media_file(rel: str) -> Path:
    card = ready_card()
    if not mediamod.is_media_path(rel):
        raise HTTPException(404)
    p = card.safe_path(rel)
    if not p.is_file():
        raise HTTPException(404)
    return p


@app.get("/media/file")
def media_file(rel: str):
    p = _media_file(rel)
    return FileResponse(p, filename=p.name, content_disposition_type="inline")


@app.get("/media/thumb")
def media_thumb(rel: str):
    p = _media_file(rel)
    st = p.stat()
    key = re.sub(r"[^\w.-]", "_", rel) + f"-{int(st.st_mtime)}-{st.st_size}.jpg"
    out = THUMBS / key
    if not out.is_file():
        from PIL import Image, ImageOps
        THUMBS.mkdir(parents=True, exist_ok=True)
        try:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((320, 240))
                im.save(out, "JPEG", quality=80)
        except Exception:
            raise HTTPException(404)
    return FileResponse(out, media_type="image/jpeg")


@app.post("/media/{cat}/upload", response_class=HTMLResponse)
async def media_upload(request: Request, cat: str, files: list[UploadFile] | None = File(None),
                       convert: str | None = Form(None), overwrite: str | None = Form(None),
                       job: str = Form(""), confirm: str | None = Form(None)):
    card = ready_card()
    cat = _media_cat(cat)
    if confirm:
        d = _job_dir(job)
        meta = json.loads((d / "job.json").read_text())
        items = [mediamod.Prepared(original=i["original"], name=i["name"],
                                   path=Path(i["path"]) if i["path"] else None, notes=i["notes"], error=i["error"])
                 for i in meta["items"]]
        for it in items:  # so aceita arquivos dentro da pasta do envio
            if it.path and d not in it.path.parents:
                raise HTTPException(400, "Envio inválido.")
        plan = mediamod.plan_add(card, cat, items, meta["overwrite"])
        card.apply(plan, BACKUPS, TRASH)
        shutil.rmtree(d, ignore_errors=True)
        return _done(request, plan, f"{mediamod.CATEGORIES[cat].label}: enviado",
                     [(f"Ver {mediamod.CATEGORIES[cat].label.lower()}", f"/media?cat={cat}")], tab="media")
    ups = [f for f in (files or []) if f.filename]
    if not ups:
        raise HTTPException(400, "Escolha ao menos um arquivo.")
    _cleanup_jobs()
    job_id = str(uuid.uuid4())
    d = JOBS / job_id
    (d / "in").mkdir(parents=True)
    items = []
    for n, up in enumerate(ups):
        name = PurePath(up.filename).name
        src = d / "in" / f"{n}{PurePath(name).suffix.lower()}"
        with open(src, "wb") as fh:
            shutil.copyfileobj(up.file, fh, 1024 * 1024)
        items.append(mediamod.prepare(cat, name, src, d / "out" / str(n), convert=bool(convert)))
    (d / "job.json").write_text(json.dumps({"overwrite": bool(overwrite), "items": [
        {"original": i.original, "name": i.name, "path": str(i.path) if i.path else None,
         "notes": i.notes, "error": i.error} for i in items]}, ensure_ascii=False))
    plan = mediamod.plan_add(card, cat, items, bool(overwrite))
    return _confirm(request, plan, f"Enviar para {mediamod.CATEGORIES[cat].label}", f"/media/{cat}/upload",
                    f"/media?cat={cat}", {"job": job_id}, "Gravar no cartão", tab="media")


@app.post("/media/rename", response_class=HTMLResponse)
def media_rename(request: Request, rel: str = Form(...), stem: str = Form(""), confirm: str | None = Form(None)):
    card = ready_card()
    plan = mediamod.plan_rename(card, rel, stem)
    cat = PurePath(rel).parts[0] if mediamod.is_media_path(rel) else "Music"
    if not confirm:
        return _confirm(request, plan, f"Renomear {PurePath(rel).name}", "/media/rename", f"/media?cat={cat}",
                        {"rel": rel, "stem": stem}, "Renomear", tab="media")
    card.apply(plan, BACKUPS, TRASH)
    return RedirectResponse(f"/media?cat={cat}", status_code=303)


@app.post("/media/delete", response_class=HTMLResponse)
def media_delete(request: Request, rel: list[str] = Form([]), confirm: str | None = Form(None)):
    card = ready_card()
    if not rel:
        raise HTTPException(400, "Nenhum arquivo selecionado.")
    plan = mediamod.plan_delete(card, rel)
    cat = PurePath(rel[0]).parts[0] if mediamod.is_media_path(rel[0]) else "Music"
    if not confirm:
        return page(request, "confirm.html", {
            "tab": "media", "plan": plan, "title": f"Excluir {len(rel)} arquivo(s)", "action": "/media/delete",
            "back": f"/media?cat={cat}", "hidden": {}, "hidden_multi": {"rel": rel}, "button": "Excluir",
            "danger": True, "preview": None,
        })
    card.apply(plan, BACKUPS, TRASH)
    return _done(request, plan, "Excluído", [("Voltar", f"/media?cat={cat}"), ("Lixeira", "/trash")], tab="media")


@app.post("/media/to-bgm", response_class=HTMLResponse)
def media_to_bgm(request: Request, rel: str = Form(...), confirm: str | None = Form(None)):
    card = ready_card()
    plan = mediamod.plan_to_bgm(card, rel)
    if not confirm:
        return _confirm(request, plan, "Usar como música do menu", "/media/to-bgm", "/media?cat=Music",
                        {"rel": rel}, "Copiar para BGM", tab="media")
    card.apply(plan, BACKUPS, TRASH)
    return _done(request, plan, "Música do menu atualizada", [("Ver música do menu", "/media?cat=BGM")], tab="media")


# ------------------------------------------------------------------ aparelho (setting.xml)
@app.get("/device", response_class=HTMLResponse)
def device_page(request: Request):
    card = ready_card()
    s, err = settingsmod.load(card)
    return page(request, "device.html", {
        "tab": "device", "s": s, "error": err, "hotkeys": settingsmod.HOTKEYS,
        "confirmed": settingsmod.HOTKEY_CONFIRMED, "untested": settingsmod.HOTKEY_UNTESTED,
        "autorestore": settingsmod.AUTORESTORE,
    })


@app.post("/device", response_class=HTMLResponse)
async def device_save(request: Request):
    card = ready_card()
    form = await request.form()
    try:
        language, volume, light = int(form.get("language", -1)), int(form.get("volume", -1)), int(form.get("light", -1))
    except ValueError:
        raise HTTPException(400, "Valores inválidos.")
    hotkeys = {k: str(form[k]) for k in settingsmod.HOTKEYS if k in form}
    autorestore = str(form.get("autorestore", ""))
    plan = settingsmod.plan_save(card, language, volume, light, autorestore, hotkeys)
    if not form.get("confirm"):
        hidden = {"language": language, "volume": volume, "light": light, "autorestore": autorestore, **hotkeys}
        return _confirm(request, plan, "Configurações do aparelho", "/device", "/device", hidden, "Gravar", tab="device")
    card.apply(plan, BACKUPS, TRASH)
    return _done(request, plan, "Configurações gravadas", [("Voltar", "/device")], tab="device")


# ------------------------------------------------------------------ design system
def render_catalog() -> dict:
    """Renderiza cada exemplo do catalogo. O mesmo texto vira o exemplo vivo e o codigo mostrado."""
    from markupsafe import Markup, escape

    from .design import catalog
    env = templates.env

    def render(entry):
        out = []
        for ex in entry.examples:
            html = env.from_string('{% import "_patterns.html" as p %}' + ex.source).render()
            if ex.form:
                html = f'<form onsubmit="return false">{html}</form>'
            out.append({"label": ex.label, "source": ex.source, "html": Markup(html)})
        return {"e": entry, "examples": out}

    # registro de mudancas: "## 1.0.0 — data" seguido de "- Categoria: texto"
    import re as _re
    from .design import governance
    changelog = []
    for block in _re.split(r"^## ", governance.CHANGELOG.read_text("utf-8"), flags=_re.M)[1:]:
        head, _, body = block.partition("\n")
        version, _, date = head.partition(" — ")
        items = [(cat, Markup(_re.sub(r"`([^`]+)`", r"<code>\1</code>", str(escape(text)))))  # escapa antes de marcar
                 for cat, text in _re.findall(r"^- (\w+): (.+)$", body, flags=_re.M)]
        changelog.append({"version": version.strip(), "date": date.strip(), "items": items})

    return {
        "version": catalog.VERSION, "changelog": changelog, "deprecated": catalog.DEPRECATED,
        "principles": catalog.PRINCIPLES,
        "components": [render(e) for e in catalog.COMPONENTS],
        "patterns": [render(e) for e in catalog.PATTERNS],
    }


@app.get("/design", response_class=HTMLResponse)
def design_page(request: Request):
    from . import designtokens as dt
    t = dt.load()
    prims = dt.primitives(t)
    palettes = [(name, list(shades.items()) if isinstance(shades, dict) else [("", shades)])
                for name, shades in t["primitive"]["color"].items()]
    semantic_rows = []
    for name, light in t["semantic"]["light"].items():
        if not name.startswith("color-"):
            continue
        dark = t["semantic"]["dark"][name]
        semantic_rows.append((name, {"ref": light.strip("{}"), "hex": dt.resolve(light, prims)},
                              {"ref": dark.strip("{}"), "hex": dt.resolve(dark, prims)}))
    report = dt.contrast_report(t)
    by = {}
    for r in report:
        by.setdefault((r["fg"], r["bg"]), {"fg": r["fg"], "bg": r["bg"], "min": r["min"]})[r["theme"]] = r
    return page(request, "design.html", {
        "tab": "design", "palettes": palettes, "catalog": render_catalog(), "semantic_rows": semantic_rows, "contrast_rows": list(by.values()),
        "space": list(t["primitive"]["space"].items()), "sizes": t["primitive"]["font"]["size"],
    })


# ------------------------------------------------------------------ lixeira
def _trash_dir(entry: str) -> Path:
    if not re.fullmatch(r"[0-9-]+", entry) or not (TRASH / entry / "manifest.json").is_file():
        raise HTTPException(404, "Item da lixeira não encontrado.")
    return TRASH / entry


@app.get("/trash", response_class=HTMLResponse)
def trash_page(request: Request):
    return page(request, "trash.html", {"tab": "trash", "entries": trash_entries(TRASH), "trash_root": TRASH})


@app.post("/trash/{entry}/restore", response_class=HTMLResponse)
def trash_restore(request: Request, entry: str, confirm: str | None = Form(None)):
    card = ready_card()
    d = _trash_dir(entry)
    plan = card.plan_restore(d)
    if not confirm:
        return _confirm(request, plan, "Restaurar da lixeira", f"/trash/{entry}/restore", "/trash", {}, "Restaurar", tab="trash")
    card.apply(plan, BACKUPS, TRASH)
    shutil.rmtree(d)
    return _done(request, plan, "Restaurado", [("Ver jogos", "/games"), ("Lixeira", "/trash")], tab="trash")


@app.post("/trash/{entry}/purge", response_class=HTMLResponse)
def trash_purge(request: Request, entry: str, confirm: str | None = Form(None)):
    d = _trash_dir(entry)
    meta = json.loads((d / "manifest.json").read_text("utf-8"))
    if not confirm:
        plan = Plan()  # nada muda no cartao: o aviso de irreversivel vem do padrao de confirmacao destrutiva
        return page(request, "confirm.html", {
            "tab": "trash", "plan": plan, "title": f"Apagar de vez: {meta.get('label')}",
            "action": f"/trash/{entry}/purge", "back": "/trash", "hidden": {},
            "button": "Apagar de vez", "danger": True, "irreversible": True, "preview": None,
            "files": meta.get("files", []),
        })
    shutil.rmtree(d)
    return RedirectResponse("/trash", status_code=303)


# ------------------------------------------------------------------ adicionar
def _job_dir(job_id: str) -> Path:
    try:
        uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(404)
    d = JOBS / job_id
    if not d.is_dir():
        raise HTTPException(404, "Envio não encontrado; faça o upload de novo.")
    return d


@app.get("/add", response_class=HTMLResponse)
def add_page(request: Request):
    ready_card()
    return page(request, "add.html", {"tab": "add"})


def _cleanup_jobs(max_age_h: int = 24) -> None:
    """Apaga envios analisados e nunca gravados."""
    if not JOBS.is_dir():
        return
    limit = datetime.now().timestamp() - max_age_h * 3600
    for p in JOBS.iterdir():
        try:
            if p.stat().st_mtime < limit:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        except OSError:
            pass


def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", PurePath(name).stem).strip().lower()


async def _save_job(card: Card, rom: UploadFile, image_bytes: bytes | None, cover_mode: str) -> tuple[str, str | None]:
    job_id = str(uuid.uuid4())
    job = JOBS / job_id
    job.mkdir(parents=True)
    rom_name = PurePath(rom.filename).name
    with open(job / "rom.bin", "wb") as f:
        shutil.copyfileobj(rom.file, f, 1024 * 1024)
    result = analyze(job / "rom.bin", rom_name, card.known_arcade())
    cover_error = None
    if image_bytes:
        try:
            (job / "cover.png").write_bytes(make_cover(image_bytes, cover_mode))
        except Exception as e:
            cover_error = f"Não consegui ler a imagem: {e}"
    (job / "job.json").write_text(json.dumps({"analysis": result.to_dict(), "rom_name": rom_name},
                                             ensure_ascii=False))
    return job_id, cover_error


@app.post("/analyze", response_class=HTMLResponse)
async def analyze_upload(request: Request, rom: list[UploadFile] = File(...),
                         image: list[UploadFile] | None = File(None), cover_mode: str = Form("crop")):
    card = current_card()
    if not card or card.problems():
        return page(request, "_error.html", {"msg": "Configure uma pasta de cartão válida antes de enviar."}, 400)
    _cleanup_jobs()
    roms = [r for r in rom if r.filename]
    if not roms:
        return page(request, "_error.html", {"msg": "Escolha o arquivo da ROM."}, 400)
    images = [i for i in (image or []) if i.filename]

    if len(roms) == 1:
        img = await images[0].read() if images else None
        job_id, cover_error = await _save_job(card, roms[0], img, cover_mode)
        return _review(request, job_id, cover_error=cover_error)

    by_name = {_norm(i.filename): i for i in images}
    used = set()
    rows = []
    for r in roms:
        key = _norm(r.filename)
        img = by_name.get(key)
        if img:
            used.add(key)
        job_id, cover_error = await _save_job(card, r, await img.read() if img else None, cover_mode)
        rows.append(_batch_row(card, job_id, cover_error))
    batch_id = str(uuid.uuid4())
    (JOBS / f"batch-{batch_id}.json").write_text(json.dumps([r["job_id"] for r in rows]))
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("ok", "warn", "error")}
    unmatched = [i.filename for k, i in by_name.items() if k not in used]
    return page(request, "_batch.html", {"rows": rows, "batch_id": batch_id, "counts": counts, "unmatched": unmatched})


def _batch_row(card: Card, job_id: str, cover_error: str | None) -> dict:
    job = JOBS / job_id
    meta = json.loads((job / "job.json").read_text())
    a = Analysis.from_dict(meta["analysis"])
    stem = sanitize_stem(PurePath(meta["rom_name"]).stem)
    status = a.status
    messages = [c for c in a.checks if c.level in ("warn", "error")]
    target = f"{a.system}/{stem}{a.target_ext}" if a.system and a.target_ext else None
    selectable = status != "error"
    if target and (card.root / target).exists():
        messages.append(Check("error", "Já existe no cartão (use o envio individual para substituir)."))
        selectable = False
    if cover_error:
        messages.append(Check("warn", cover_error))
    return {"job_id": job_id, "name": meta["rom_name"], "status": status, "messages": messages,
            "target": target, "selectable": selectable, "has_cover": (job / "cover.png").is_file()}


@app.post("/apply-batch/{batch_id}", response_class=HTMLResponse)
def apply_batch(request: Request, batch_id: str, sel: list[str] = Form([]),
                update_allfiles: str | None = Form(None)):
    card = ready_card()
    try:
        uuid.UUID(batch_id)
        allowed = set(json.loads((JOBS / f"batch-{batch_id}.json").read_text()))
    except (ValueError, OSError):
        raise HTTPException(404, "Lote não encontrado; faça o upload de novo.")
    results = []
    for job_id in sel:
        if job_id not in allowed:
            continue
        job = _job_dir(job_id)
        meta = json.loads((job / "job.json").read_text())
        a = Analysis.from_dict(meta["analysis"])
        stem = sanitize_stem(PurePath(meta["rom_name"]).stem)
        cover = job / "cover.png"
        plan = card.plan(a, job / "rom.bin", cover.read_bytes() if cover.is_file() else None,
                         stem, stem, "", bool(update_allfiles), False)
        if not plan.ok:
            results.append({"ok": False, "name": meta["rom_name"], "msg": "; ".join(plan.errors)})
            continue
        card.apply(plan, BACKUPS, TRASH)
        shutil.rmtree(job, ignore_errors=True)
        results.append({"ok": True, "rel": plan.changes[0].rel, "msg": ""})
    ok = sum(1 for r in results if r["ok"])
    return page(request, "_batch_done.html", {"results": results, "ok": ok, "failed": len(results) - ok})


def _review(request: Request, job_id: str, cover_error: str | None = None,
            form: dict | None = None, plan=None) -> HTMLResponse:
    job = _job_dir(job_id)
    meta = json.loads((job / "job.json").read_text())
    a = Analysis.from_dict(meta["analysis"])
    card = current_card()
    stem = sanitize_stem(PurePath(meta["rom_name"]).stem)
    form = form or {"stem": stem, "display": stem, "core": "", "update_allfiles": True, "overwrite": False}
    has_cover = (job / "cover.png").is_file()
    if plan is None and card and a.status != "error":
        plan = card.plan(a, job / "rom.bin", (job / "cover.png").read_bytes() if has_cover else None,
                         form["stem"], form["display"], form["core"], form["update_allfiles"], form["overwrite"])
    return page(request, "_review.html", {
        "job_id": job_id, "a": a, "system": SYSTEMS.get(a.system or ""), "form": form,
        "cores": card.cores_for(a.rom_ext) if card else [],
        "has_cover": has_cover, "cover_error": cover_error, "plan": plan,
        "size_mb": (job / "rom.bin").stat().st_size / 1024 / 1024,
    })


def _form(stem: str, display: str, core: str, update_allfiles: str | None, overwrite: str | None) -> dict:
    return {"stem": stem, "display": display, "core": core,
            "update_allfiles": bool(update_allfiles), "overwrite": bool(overwrite)}


@app.post("/review/{job_id}", response_class=HTMLResponse)
def review(request: Request, job_id: str, stem: str = Form(""), display: str = Form(""),
           core: str = Form(""), update_allfiles: str | None = Form(None), overwrite: str | None = Form(None)):
    """Recalcula a previa quando o usuario muda nome, núcleo ou opcoes."""
    return _review(request, job_id, form=_form(stem, display, core, update_allfiles, overwrite))


@app.post("/apply/{job_id}", response_class=HTMLResponse)
def apply(request: Request, job_id: str, stem: str = Form(...), display: str = Form(""),
          core: str = Form(""), update_allfiles: str | None = Form(None), overwrite: str | None = Form(None)):
    job = _job_dir(job_id)
    meta = json.loads((job / "job.json").read_text())
    a = Analysis.from_dict(meta["analysis"])
    card = current_card()
    if not card or card.problems():
        return page(request, "_error.html", {"msg": "Cartão não encontrado. Ele foi desmontado?"}, 400)
    form = _form(stem, display, core, update_allfiles, overwrite)
    cover = job / "cover.png"
    plan = card.plan(a, job / "rom.bin", cover.read_bytes() if cover.is_file() else None,
                     form["stem"], form["display"], form["core"], form["update_allfiles"], form["overwrite"])
    if not plan.ok:
        return _review(request, job_id, form=form, plan=plan)
    card.apply(plan, BACKUPS, TRASH)
    shutil.rmtree(job, ignore_errors=True)
    rel = plan.changes[0].rel
    sys_, fname = rel.split("/", 1)
    return page(request, "_done.html", {
        "plan": plan, "title": "Pronto!",
        "links": [("Ver jogo", f"/game/{sys_}/{quote(fname)}"), ("Adicionar outro", "/add")],
    })


@app.get("/jobs/{job_id}/cover.png")
def cover_preview(job_id: str):
    p = _job_dir(job_id) / "cover.png"
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-store"})


def main() -> None:
    import uvicorn
    uvicorn.run("retrobox.web:app", host="127.0.0.1", port=int(os.environ.get("PORT", 8036)))
