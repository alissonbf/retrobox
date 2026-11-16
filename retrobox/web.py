"""Webapp local: upload de ROM + imagem, analise, previa e gravacao no cartao."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from pathlib import Path, PurePath

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .analyze import Analysis, analyze
from .card import Card, sanitize_stem
from .cover import make_cover
from .systems import SYSTEMS

HERE = Path(__file__).parent
DATA = Path(os.environ.get("RETROBOX_DATA", Path.cwd() / "data")).resolve()
JOBS = DATA / "jobs"
BACKUPS = DATA / "backups"
CONFIG = DATA / "config.json"

app = FastAPI(title="RetroBox")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
templates = Jinja2Templates(directory=HERE / "templates")


# ------------------------------------------------------------------ configuracao
def load_config() -> dict:
    cfg = {"card": os.environ.get("RETROBOX_CARD", "")}
    if CONFIG.is_file():
        cfg.update({k: v for k, v in json.loads(CONFIG.read_text()).items() if v})
    return cfg


def save_config(cfg: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))


def current_card() -> Card | None:
    path = load_config().get("card")
    return Card(path) if path else None


def _job_dir(job_id: str) -> Path:
    try:
        uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(404)
    d = JOBS / job_id
    if not d.is_dir():
        raise HTTPException(404, "Envio nao encontrado; faca o upload de novo.")
    return d


# ------------------------------------------------------------------ paginas
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    card = current_card()
    problems = card.problems() if card else ["Informe a pasta do cartao SD."]
    return templates.TemplateResponse(request, "index.html", {
        "card": card,
        "problems": problems,
        "summary": card.summary() if card and not problems else {},
        "systems": SYSTEMS,
    })


@app.post("/settings")
def settings(card: str = Form(...)):
    cfg = load_config()
    cfg["card"] = card.strip()
    save_config(cfg)
    return RedirectResponse("/", status_code=303)


@app.post("/analyze", response_class=HTMLResponse)
async def analyze_upload(
    request: Request,
    rom: UploadFile = File(...),
    image: UploadFile | None = File(None),
    cover_mode: str = Form("crop"),
):
    card = current_card()
    if not card or card.problems():
        return _error(request, "Configure uma pasta de cartao valida antes de enviar.")
    if not rom.filename:
        return _error(request, "Escolha o arquivo da ROM.")

    job_id = str(uuid.uuid4())
    job = JOBS / job_id
    job.mkdir(parents=True)
    rom_name = PurePath(rom.filename).name
    rom_path = job / "rom.bin"
    with open(rom_path, "wb") as f:
        shutil.copyfileobj(rom.file, f, 1024 * 1024)

    result = analyze(rom_path, rom_name, card.known_arcade())

    cover_error = None
    if image is not None and image.filename:
        try:
            (job / "cover.png").write_bytes(make_cover(await image.read(), cover_mode))
        except Exception as e:  # imagem invalida
            cover_error = f"Nao consegui ler a imagem: {e}"

    (job / "job.json").write_text(json.dumps({
        "analysis": result.to_dict(), "rom_name": rom_name, "cover_mode": cover_mode,
    }, ensure_ascii=False))
    return _review(request, job_id, cover_error=cover_error)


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
    return templates.TemplateResponse(request, "_review.html", {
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
    """Recalcula a previa quando o usuario muda nome, nucleo ou opcoes."""
    return _review(request, job_id, form=_form(stem, display, core, update_allfiles, overwrite))


@app.post("/apply/{job_id}", response_class=HTMLResponse)
def apply(request: Request, job_id: str, stem: str = Form(...), display: str = Form(""),
          core: str = Form(""), update_allfiles: str | None = Form(None), overwrite: str | None = Form(None)):
    job = _job_dir(job_id)
    meta = json.loads((job / "job.json").read_text())
    a = Analysis.from_dict(meta["analysis"])
    card = current_card()
    if not card or card.problems():
        return _error(request, "Cartao nao encontrado. Ele foi desmontado?")
    form = _form(stem, display, core, update_allfiles, overwrite)
    cover = job / "cover.png"
    plan = card.plan(a, job / "rom.bin", cover.read_bytes() if cover.is_file() else None,
                     form["stem"], form["display"], form["core"], form["update_allfiles"], form["overwrite"])
    if not plan.ok:
        return _review(request, job_id, form=form, plan=plan)
    backup = card.apply(plan, BACKUPS)
    shutil.rmtree(job, ignore_errors=True)
    return templates.TemplateResponse(request, "_done.html", {
        "plan": plan, "backup": backup if backup.exists() else None, "card": card,
    })


@app.get("/jobs/{job_id}/cover.png")
def cover_preview(job_id: str):
    p = _job_dir(job_id) / "cover.png"
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-store"})


def _error(request: Request, msg: str) -> HTMLResponse:
    return templates.TemplateResponse(request, "_error.html", {"msg": msg}, status_code=400)


def main() -> None:
    import uvicorn
    uvicorn.run("retrobox.web:app", host="127.0.0.1", port=int(os.environ.get("PORT", 8036)))
