"""zMiSter 2.0 - API + interfaz web. Envuelve el motor jd_update.py (no lo reemplaza)."""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import runner as rn
import sistema
import updates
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


# ---------------- ajustes (sin secretos) ----------------
SETTINGS = rn.CONFIG / "zmister.json"
cron_changed = threading.Event()


def settings():
    try:
        return json.loads(SETTINGS.read_text())
    except Exception:
        return {}


def cron_expr():
    """La de Ajustes gana; si nunca se guardo, la variable ZM_CRON del compose."""
    st = settings()
    return (st["cron"] if "cron" in st else os.environ.get("ZM_CRON", "")).strip()


def valid_cron(expr):
    from croniter import croniter
    return expr == "" or croniter.is_valid(expr)


def next_cron(expr, now=None):
    """Proxima hora (epoch) en la zona LOCAL del contenedor (TZ). Con un epoch suelto croniter calcula en UTC:
    '30 4 * * *' caia a las 22:30 de Monterrey."""
    if not expr:
        return None
    from datetime import datetime
    from croniter import croniter
    base = datetime.fromtimestamp(now if now is not None else time.time()).astimezone()
    return croniter(expr, base).get_next(float)


# ---------------- programacion (cron) ----------------
def cron_loop():
    """Una corrida 'all' por cada hora programada. Si se cambia en Ajustes se recalcula sin reiniciar.
    Nunca recupera horas perdidas (contenedor apagado = no corre al volver)."""
    while True:
        cron_changed.clear()
        expr = cron_expr()
        nxt = next_cron(expr) if expr and valid_cron(expr) else None
        while not cron_changed.is_set() and (nxt is None or time.time() < nxt):
            cron_changed.wait(30 if nxt is None else min(30, max(1, nxt - time.time())))
        if cron_changed.is_set():
            continue
        try:
            runner.start("all", "cron")
        except rn.Busy:
            print("[zmister] cron: hay una corrida activa, se omite", flush=True)


def system_loop():
    """Linux/MiSTer/menu tambien puede cambiar fuera de una corrida (marcar como hecho, archivo editado):
    se revisa cada 5 min y MQTT solo se entera si cambio."""
    while True:
        time.sleep(300)
        try:
            bridge.check_system()
        except Exception as e:  # noqa: BLE001
            print(f"[zmister] revisar sistema: {e}", flush=True)


@app.on_event("startup")
def startup():
    updates.install_script(HOME, rn.CONFIG)
    bridge.start()
    threading.Thread(target=cron_loop, daemon=True).start()
    threading.Thread(target=system_loop, daemon=True).start()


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
    return {"busy": runner.busy, "job": None if not j else {k: j[k] for k in ("id", "action", "source", "started", "rc")}
            | {"lines": len(j["lines"]), "stage": j.get("stage"), "cancelled": j.get("cancelled", False)},
            "last": last[0], "cron": cron_expr(), "next_cron": next_cron(cron_expr()) if valid_cron(cron_expr()) else None,
            "mqtt": bridge.enabled, "mqtt_ok": bridge.connected}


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
    return sistema.estado(rn.CONFIG)


# ---------------- numeros de Inicio ----------------
def disks_summary():
    try:
        items = json.loads((rn.CONFIG / "JD_Discos.json").read_text())
    except Exception:
        return None
    from collections import Counter
    st = Counter(i.get("status") for i in items)
    listos = st.get("OK", 0) + st.get("LOCAL", 0)
    return {"total": len(items), "listos": listos, "pendientes": len(items) - listos, "por_estado": dict(st)}


@app.get("/api/kpis")
def kpis():
    h = runner.history()
    real = [x for x in h if x.get("action") == "all" and x.get("estado") == "ok" and x.get("resumen")]
    last = real[-1] if real else None
    sm = (last or {}).get("resumen") or {}
    return {"ultima_real": {k: last[k] for k in ("id", "started", "duration", "source")} if last else None,
            "update": sm.get("update"), "check": sm.get("check"), "fetch": sm.get("fetch"), "mras": sm.get("mras"),
            "organizar": sm.get("organizar"), "discos": disks_summary(), "sistema": sistema.estado(rn.CONFIG)}


# ---------------- biblioteca (discos CHD / HDD / IMG) ----------------
WANT_LIST, IGNORE_LIST = rn.CONFIG / "jd_disks_want.list", rn.CONFIG / "jd_disks_ignore.list"
HOLD_DIR = Path(rn.ROOT) / "ManualRomDownloded" / "CHD"      # donde el motor deja los POSIBLE elegidos


def _list_names(path):
    """Nombres (minusculas) escritos tal cual en una lista de discos; ignora comentarios y core:."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return set()
    return {l.split("#", 1)[0].strip().lower() for l in lines if l.split("#", 1)[0].strip() and not l.strip().lower().startswith("core:")}


def _list_set(path, name, present):
    """Agrega o quita UNA linea con el nombre exacto; conserva comentarios y todo lo demas."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    keep = [l for l in lines if l.split("#", 1)[0].strip().lower() != name.lower()]
    if present:
        keep.append(name)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(keep) + "\n", encoding="utf-8")
    tmp.replace(path)


def _held(name):
    d = HOLD_DIR / name
    try:
        return sorted(p.name for p in d.iterdir() if p.is_file() and p.suffix.lower() == ".chd")
    except OSError:
        return []


@app.get("/api/library")
def library():
    try:
        items = json.loads((rn.CONFIG / "JD_Discos.json").read_text())
    except Exception:
        return {"items": [], "resumen": None, "actualizado": None, "marcados": 0}
    want, ign = _list_names(WANT_LIST), _list_names(IGNORE_LIST)
    out = []
    for i in items:
        n = (i.get("name") or "").lower()
        out.append({"nombre": i.get("name"), "tipo": i.get("kind"), "estado": i.get("status"), "destino": i.get("dest"),
                    "grupo": i.get("group"), "cores": i.get("rbfs") or [], "mras": i.get("mras") or [], "tam": i.get("size"),
                    "chd": i.get("chd_name"), "torrent": (i.get("torrent") or {}).get("file"),
                    "marca": "bajar" if n in want else "ignorar" if n in ign else None,
                    "en_espera": _held(i.get("name") or "") if i.get("kind") == "POSIBLE" else []})
    mt = (rn.CONFIG / "JD_Discos.json").stat().st_mtime
    pend = sum(1 for x in out if x["marca"] == "bajar" and len(x["en_espera"]) < len([c for c in (x["chd"] or "").split(",") if c.strip()]))
    return {"items": out, "resumen": disks_summary(), "actualizado": mt, "marcados": pend, "espera": str(HOLD_DIR).replace(rn.ROOT, "", 1).lstrip("/")}


@app.post("/api/library/mark")
def library_mark(body: dict = Body(...)):
    """{"nombre": set, "marca": "bajar" | "ignorar" | null}. Solo discos POSIBLE (los demas los decide el motor)."""
    if runner.busy:
        raise HTTPException(409, "hay una corrida activa: espera a que termine")
    name, marca = str(body.get("nombre") or ""), body.get("marca")
    if marca not in ("bajar", "ignorar", None):
        raise HTTPException(400, "marca invalida")
    try:
        items = json.loads((rn.CONFIG / "JD_Discos.json").read_text())
    except Exception:
        raise HTTPException(404, "aun no hay revision de discos")
    it = next((i for i in items if (i.get("name") or "") == name), None)
    if not it or it.get("kind") != "POSIBLE" or not re.fullmatch(r"[\w.\-]+", name):
        raise HTTPException(404, "solo se pueden marcar discos POSIBLE de la ultima revision")
    _list_set(WANT_LIST, name, marca == "bajar")
    _list_set(IGNORE_LIST, name, marca == "ignorar")
    return {"ok": True, "nombre": name, "marca": marca}


# ---------------- ajustes y probar conexion ----------------
def _ini_hosts():
    """Solo a donde apunta cada servicio (para mostrar); nunca usuarios ni contrasenas."""
    import configparser
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(rn.CONFIG / "jd_deluge.ini", encoding="utf-8")
    except Exception:
        pass
    url = cp.get("deluge", "url", fallback="").strip()
    return {"deluge": re.sub(r"^https?://([^/]+).*$", r"\1", url) or None,
            "ftp": cp.get("ftp", "host", fallback="").strip() or None,
            "deluge_listo": bool(url and cp.get("deluge", "password", fallback="")),
            "ftp_listo": bool(cp.get("ftp", "host", fallback="") and cp.get("ftp", "user", fallback="") and cp.get("ftp", "password", fallback=""))}


@app.get("/api/settings")
def get_settings():
    expr = cron_expr()
    return {"cron": expr, "cron_origen": "ajustes" if "cron" in settings() else "compose (ZM_CRON)",
            "next_cron": next_cron(expr) if valid_cron(expr) else None, "tz": os.environ.get("TZ", "UTC"),
            "mqtt": {"host": os.environ.get("MQTT_HOST") or None, "port": int(os.environ.get("MQTT_PORT", "1883")),
                     "usuario": bool(os.environ.get("MQTT_USER")), "prefijo": os.environ.get("MQTT_TOPIC", "zmister"),
                     "conectado": bridge.connected},
            **_ini_hosts()}


@app.put("/api/settings")
def put_settings(body: dict = Body(...)):
    st = settings()
    if "cron" in body:
        expr = str(body["cron"] or "").strip()
        if not valid_cron(expr):
            raise HTTPException(400, "expresion cron invalida (5 campos: min hora dia mes dia_semana)")
        st["cron"] = expr
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    tmp.replace(SETTINGS)
    cron_changed.set()
    return get_settings()


@app.post("/api/test/{target}")
def test_connection(target: str):
    if target == "mqtt":
        if not bridge.enabled:
            return {"ok": False, "msg": "MQTT apagado: falta MQTT_HOST en /config/secrets.env"}
        host = f"{os.environ['MQTT_HOST']}:{os.environ.get('MQTT_PORT', '1883')}"
        return {"ok": bridge.connected, "msg": f"Conectado a {host}" if bridge.connected else f"Sin conexion con {host} (reintentando)"}
    if target not in ("deluge", "ftp", "internet"):
        raise HTTPException(404, "prueba desconocida")
    try:
        r = subprocess.run([sys.executable, str(APP / "probe.py"), target], capture_output=True, text=True, timeout=45,
                           stdin=subprocess.DEVNULL, env=dict(os.environ, JD_CONFIG=str(rn.CONFIG)))
        return json.loads(r.stdout.strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {"ok": False, "msg": "sin respuesta en 45 s"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "msg": f"no se pudo probar: {type(e).__name__}"}


# ---------------- actualizar zMiSter (boton) ----------------
@app.get("/api/update")
def update_info(force: bool = False):
    return {"actual": VERSION, **updates.latest(VERSION, force), **updates.updater_state(rn.CONFIG)}


@app.post("/api/update")
def update_now():
    if runner.busy:
        raise HTTPException(409, "hay una corrida activa: espera a que termine")
    st = updates.updater_state(rn.CONFIG)
    if not st["ayudante_activo"]:
        raise HTTPException(503, "el contenedor zmister-updater no esta corriendo (ver docs/INSTALACION_NAS.md)")
    info = updates.latest(VERSION, force=True)
    if not info["hay_nueva"]:
        raise HTTPException(400, info["error"] or f"ya tienes la ultima version ({VERSION})")
    if not info["imagen_lista"]:
        raise HTTPException(409, f"la imagen {info['disponible']} aun se esta construyendo en GitHub; prueba en unos minutos")
    updates.request(rn.CONFIG)
    print(f"[zmister] actualizacion pedida: {VERSION} -> {info['disponible']}", flush=True)
    return {"ok": True, "de": VERSION, "a": info["disponible"]}


app.mount("/", StaticFiles(directory=str(WEB), html=True), name="web")
