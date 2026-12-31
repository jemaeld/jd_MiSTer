"""Actualizar zMiSter desde la interfaz (boton "Actualizar").

zMiSter NO tiene acceso a Docker. Solo:
  - consulta en GitHub la version publicada (VERSION y CHANGELOG de main) y si su imagen ya esta en ghcr.io;
  - deja /config/update.request para el contenedor zmister-updater, que hace `docker compose pull + up -d zmister`;
  - lee /config/updater.alive (latido) y /config/update.status / update.log para mostrar el resultado.
"""
import json
import os
import re
import shutil
import time
import urllib.request
from pathlib import Path

RAW = os.environ.get("ZM_UPDATE_RAW", "https://raw.githubusercontent.com/jemaeld/jd_MiSTer/main/NAS/zmister")
IMAGE = os.environ.get("ZM_IMAGE", "jemaeld/zmister")
ALIVE_SECS = 30
_cache = {"t": 0, "data": None}


def _get(url, timeout=10, headers=None):
    req = urllib.request.Request(url, headers={"User-Agent": "zMiSter", "Cache-Control": "no-cache", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def vtuple(v):
    try:
        return tuple(int(x) for x in v.strip().split("."))
    except ValueError:
        return (0,)


def image_published(version):
    """La imagen de esa version ya esta en ghcr.io (GitHub Actions termino de construirla)."""
    try:
        tok = json.loads(_get(f"https://ghcr.io/token?scope=repository:{IMAGE}:pull"))["token"]
        req = urllib.request.Request(f"https://ghcr.io/v2/{IMAGE}/manifests/{version}", method="HEAD", headers={
            "Authorization": f"Bearer {tok}",
            "Accept": "application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.list.v2+json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def changelog_since(text, current):
    out = []
    for m in re.finditer(r"^## (\d+\.\d+\.\d+) \((\d{4}-\d{2}-\d{2})\)\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S):
        if vtuple(m.group(1)) > vtuple(current):
            out.append({"version": m.group(1), "date": m.group(2),
                        "notes": [l[2:].strip() for l in m.group(3).splitlines() if l.startswith("- ")]})
    return out


def latest(current, force=False):
    if not force and _cache["data"] and time.time() - _cache["t"] < 600:
        return _cache["data"]
    try:
        ver = _get(f"{RAW}/VERSION").strip()
        notes = changelog_since(_get(f"{RAW}/CHANGELOG.md"), current)
        data = {"disponible": ver, "hay_nueva": vtuple(ver) > vtuple(current), "notas": notes,
                "imagen_lista": image_published(ver) if vtuple(ver) > vtuple(current) else True, "error": None}
    except Exception as e:  # noqa: BLE001
        data = {"disponible": None, "hay_nueva": False, "notas": [], "imagen_lista": False,
                "error": f"no se pudo consultar GitHub: {type(e).__name__}"}
    _cache.update(t=time.time(), data=data)
    return data


def updater_state(config):
    config = Path(config)
    try:
        alive = time.time() - float((config / "updater.alive").read_text().strip()) < ALIVE_SECS
    except Exception:  # noqa: BLE001
        alive = False
    try:
        st = json.loads((config / "update.status").read_text())
    except Exception:  # noqa: BLE001
        st = None
    # Recien actualizado: el ayudante viejo no late mientras descarga; tras terminar vuelve en segundos.
    if not alive and st and st.get("fin") and time.time() - float(st["fin"]) < 120:
        alive = True
    try:
        log = (config / "update.log").read_text(errors="replace")[-3000:]
    except Exception:  # noqa: BLE001
        log = ""
    return {"ayudante_activo": alive, "pedida": (config / "update.request").exists(), "ultimo": st, "log": log}


def request(config):
    p = Path(config) / "update.request"
    p.write_text(json.dumps({"ts": int(time.time())}))
    return p


def install_script(home, config):
    """Deja la version del script del ayudante que trae esta imagen en /config/updater.sh."""
    src, dst = Path(home) / "updater" / "updater.sh", Path(config) / "updater.sh"
    try:
        if src.is_file() and (not dst.is_file() or dst.read_bytes() != src.read_bytes()):
            shutil.copy(src, dst)
            dst.chmod(0o755)
    except OSError:
        pass
