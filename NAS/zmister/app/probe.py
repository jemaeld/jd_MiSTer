"""Probar conexion (pantalla Ajustes). Se corre como subproceso: python probe.py <deluge|ftp|internet>.

Reutiliza los clientes del motor (no los copia). Imprime una sola linea JSON {"ok": bool, "msg": str}.
Nunca imprime secretos: solo el resultado y el host al que se intento conectar.
"""
import importlib.util
import json
import os
import re
import sys
import urllib.request
from types import SimpleNamespace

SECRET_RE = re.compile(r"(?i)(pass(?:word)?|token|secret|cookie)(\s*[=:]\s*)\S+")


def engine():
    spec = importlib.util.spec_from_file_location("jd_update", os.environ.get("ZM_ENGINE", "/app/engine/jd_update.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.log = lambda *a, **k: None          # sin ruido del motor en la salida
    return mod


def deluge():
    eng = engine()
    cli = eng.load_deluge(SimpleNamespace(dry_run=True))
    if cli is None:
        return False, "Falta configurar [deluge] (url y password) en /config/jd_deluge.ini"
    cli.timeout = 20
    cli.login()
    ver = ""
    try:
        ver = cli.call("daemon.info", timeout=10) or ""
    except Exception:  # noqa: BLE001 - la version es solo informativa
        pass
    host = re.sub(r"^https?://([^/]+).*$", r"\1", cli.url)
    return True, f"Deluge responde en {host}" + (f" (daemon {ver})" if ver else "") + "; login correcto"


def ftp():
    eng = engine()
    cfg = eng.load_ftp(SimpleNamespace(dry_run=True))
    if cfg is None:
        return False, "Falta configurar [ftp] (host, user, password) en /config/jd_deluge.ini"
    f = eng.FtpFetch(cfg)
    f.connect()
    tls = type(f.ftp).__name__ == "FTP_TLS"
    try:
        f.ftp.quit()
    except Exception:  # noqa: BLE001
        pass
    return True, f"FTP {cfg['host']}:{cfg.get('port') or 21} acepta el usuario" + (" (TLS)" if tls else " (sin TLS)")


def internet():
    url = "https://raw.githubusercontent.com/MiSTer-devel/Distribution_MiSTer/main/README.md"
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "zMiSter"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return True, f"GitHub responde (HTTP {r.status})"


def main(target):
    fn = {"deluge": deluge, "ftp": ftp, "internet": internet}.get(target)
    if not fn:
        return {"ok": False, "msg": "prueba desconocida"}
    try:
        ok, msg = fn()
    except Exception as e:  # noqa: BLE001
        ok, msg = False, f"{type(e).__name__}: {e}"
    return {"ok": ok, "msg": SECRET_RE.sub(r"\1\2***", msg)[:300]}


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1] if len(sys.argv) > 1 else "")), flush=True)
