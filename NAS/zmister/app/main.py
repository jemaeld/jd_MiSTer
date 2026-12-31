"""zMiSter 2.0 - API + interfaz web. Envuelve el motor jd_update.py (no lo reemplaza)."""
import asyncio
import json
import os
import re
import shutil
import threading
import time
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import runner as rn
from mqtt_bridge import Bridge

APP = Path(__file__).resolve().parent
HOME = APP.parent
WEB = HOME / "web"
VERSION = (HOME / "VERSION").read_text().strip() if (HOME / "VERSION").is_file() else "0.0.0"
MAJOR = VERSION.split(".")[0]
NAME = "zMiSter"
BUILD = os.environ.get("ZM_BUILD", "local")


def engine_version():
    try:
        m = re.search(r'^VERSION = "([^"]+)"', Path(rn.ENGINE).read_text(errors="replace"), re.M)
        return m.group(1) if m else "?"
    except Exception:
        return "?"


bridge = None


def fan_out(kind, job):
    if bridge:
        bridge.on_runner_event(kind, job)


runner = rn.Runner(on_event=fan_out)
bridge = Bridge(runner, log=lambda m: print(f"[zmister] {m}", flush=True))
app = FastAPI(title=f"{NAME} {MAJOR}.0", version=VERSION)


# ---------------- programacion (cron) ----------------
def cron_loop():
    expr = os.environ.get("ZM_CRON", "").strip()
    if not expr:
        return
    from croniter import croniter
    it = croniter(expr, time.time())
    while True:
        nxt = it.get_next(float)
        while time.time() < nxt:
            time.sleep(min(30, max(1, nxt - time.time())))
        try:
            runner.start("all", "cron")
        except rn.Busy:
            print("[zmister] cron: hay una corrida activa, se omite", flush=True)


@app.on_event("startup")
def startup():
    bridge.start()
    threading.Thread(target=cron_loop, daemon=True).start()


# ---------------- version ----------------
def changelog():
    p = HOME / "CHANGELOG.md"
    out = []
    if p.is_file():
        for m in re.finditer(r"^## (\d+\.\d+\.\d+) \((\d{4}-\d{2}-\d{2})\)\s*\n(.*?)(?=^## |\Z)", p.read_text(), re.M | re.S):
            out.append({"version": m.group(1), "date": m.group(2), "notes": [l[2:].strip() for l in m.group(3).splitlines() if l.startswith("- ")]})
    return out


@app.get("/api/version")
def version():
    return {"name": NAME, "version": VERSION, "major": MAJOR, "title": f"{NAME} {MAJOR}.0", "engine": engine_version(), "build": BUILD,
            "logo": f"assets/logo-v{MAJOR}.svg", "logo_major": int(MAJOR), "changelog": changelog()}


# ---------------- estado y ejecucion ----------------
@app.get("/api/status")
def status():
    j = runner.job
    last = runner.history()[-1:] or [None]
    return {"busy": runner.busy, "job": None if not j else {k: j[k] for k in ("id", "action", "source", "started", "rc")} | {"lines": len(j["lines"])},
            "last": last[0], "cron": os.environ.get("ZM_CRON", ""), "mqtt": bridge.enabled}


@app.post("/api/run/{action}")
def run(action: str, body: dict = Body(default={})):
    if action not in rn.ACTIONS:
        raise HTTPException(404, "accion desconocida")
    try:
        src = "cli" if body.get("source") == "cli" else "web"     # zm marca sus corridas como cli
        return {"id": runner.start(action, src, body.get("zip"))}
    except rn.Busy:
        raise HTTPException(409, "ocupado")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/cancel")
def cancel():
    return {"ok": runner.cancel()}


@app.get("/api/logs/current/stream")
async def stream(since: int = 0):
    async def gen():
        i = since
        job = runner.job
        while job is not None:
            while i < len(job["lines"]):
                yield f"data: {json.dumps(job['lines'][i])}\n\n"
                i += 1
            if job.get("rc") is not None:
                yield f"event: end\ndata: {job['rc']}\n\n"
                return
            await asyncio.sleep(0.4)
        yield "event: end\ndata: -\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/api/history")
def history():
    return list(reversed(runner.history()))


@app.get("/api/history/{jid}/log", response_class=PlainTextResponse)
def history_log(jid: str):
    if not re.fullmatch(r"[0-9_a-f]+", jid):
        raise HTTPException(400)
    p = rn.CONFIG / "zlogs" / f"{jid}.log"
    if not p.is_file():
        raise HTTPException(404)
    return p.read_text(errors="replace")


# ---------------- fuentes (jd_update.list) ----------------
LIST = rn.CONFIG / "jd_update.list"


@app.get("/api/sources", response_class=PlainTextResponse)
def get_sources():
    if not LIST.is_file():
        seed = HOME / "engine" / "jd_update.list"
        if seed.is_file():
            shutil.copy(seed, LIST)
    return LIST.read_text(errors="replace") if LIST.is_file() else ""


@app.put("/api/sources")
def put_sources(text: str = Body(..., media_type="text/plain")):
    if runner.busy:
        raise HTTPException(409, "ocupado")
    if LIST.is_file():
        shutil.copy(LIST, LIST.with_suffix(".list.bak"))
    LIST.write_text(text, encoding="utf-8")
    return {"ok": True}


# ---------------- avisos del sistema (Linux / MiSTer / menu) ----------------
@app.get("/api/system")
def system():
    p = rn.CONFIG / "JD_System_state.json"
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


app.mount("/", StaticFiles(directory=str(WEB), html=True), name="web")
