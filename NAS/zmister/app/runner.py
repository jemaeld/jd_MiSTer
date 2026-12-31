"""Ejecuta el motor (jd_update.py) como subproceso. Un solo trabajo a la vez (candado unico para web, API, cron y MQTT)."""
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

CONFIG = Path(os.environ.get("JD_CONFIG", "/config"))
ROOT = os.environ.get("JD_ROOT", "/data")
ENGINE = os.environ.get("ZM_ENGINE", "/app/engine/jd_update.py")
HISTORY = CONFIG / "history.json"
LOCK = CONFIG / "run.lock"
SECRET_RE = re.compile(r"(?i)(pass(?:word)?|token|secret|cookie)(\s*[=:]\s*)\S+")
EVENT_PREFIX = "@@ZM "         # lineas de maquina del motor (--json-events): no van al log

# accion publica -> argumentos del motor
ACTIONS = {
    "all": ["all"],
    "dry-run": ["all", "--dry-run"],
    "update": ["update"],
    "fetch": ["fetch"],
    "organize": ["organize"],
    "check": ["check"],
    "verify-all": ["check", "--no-cache"],
    "disks": ["disks"],
    "fetch-disks": ["fetch", "--fetch-only", "disks"],   # discos pendientes, incluidos los POSIBLE elegidos
    "zip": ["manualzip"],          # requiere nombre
    "system-ok": ["sistema-ok"],
}


class Busy(Exception):
    pass


class Runner:
    def __init__(self, on_event=None):
        self.mutex = threading.Lock()
        self.job = None            # dict del trabajo activo
        self.proc = None
        self.on_event = on_event or (lambda kind, job: None)
        CONFIG.mkdir(parents=True, exist_ok=True)
        try:
            LOCK.unlink()          # un candado de una vida anterior nunca es valido
        except FileNotFoundError:
            pass

    @property
    def busy(self):
        return self.job is not None and self.job.get("rc") is None

    def start(self, action, source, zip_name=None):
        if action not in ACTIONS:
            raise ValueError("accion desconocida")
        args = list(ACTIONS[action])
        if action == "zip":
            if not zip_name or "/" in zip_name or not zip_name.lower().endswith(".zip"):
                raise ValueError("nombre de zip invalido")
            args += ["--zip", zip_name]
        with self.mutex:
            if self.busy:
                raise Busy()
            job = {"id": time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:4], "action": action, "source": source,
                   "started": time.time(), "rc": None, "lines": [], "stage": None, "summary": {}, "cancelled": False}
            self.job = job
            LOCK.write_text(json.dumps({"id": job["id"], "pid": os.getpid(), "since": job["started"]}))
        threading.Thread(target=self._run, args=(job, args), daemon=True).start()
        self.on_event("start", job)
        return job["id"]

    def _run(self, job, args):
        cmd = [sys.executable, "-u", ENGINE, "--root", ROOT, "--yes", "--json-events"] + args
        env = dict(os.environ, JD_CONFIG=str(CONFIG), PYTHONUNBUFFERED="1")
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True,
                                         errors="replace", start_new_session=True)
            for line in self.proc.stdout:
                line = line.rstrip("\n")
                if line.startswith(EVENT_PREFIX):
                    self._event(job, line[len(EVENT_PREFIX):])
                    continue
                job["lines"].append(SECRET_RE.sub(r"\1\2***", line))
                if len(job["lines"]) % 50 == 0:
                    self.on_event("progress", job)
            job["rc"] = self.proc.wait()
        except Exception as e:  # noqa: BLE001
            job["lines"].append(f"[zmister] error al lanzar el motor: {e}")
            job["rc"] = 127
        finally:
            job["ended"] = time.time()
            self._save_history(job)
            try:
                LOCK.unlink()
            except FileNotFoundError:
                pass
            self.on_event("end", job)

    def _event(self, job, raw):
        try:
            ev = json.loads(raw)
            kind = str(ev.pop("ev"))
        except Exception:  # noqa: BLE001 - un evento roto no tumba la corrida
            return
        if kind == "etapa":
            job["stage"] = ev
            self.on_event("stage", job)
        else:
            job["summary"][kind] = ev          # el ultimo gana (p. ej. la revision final tras bajar zips)

    @staticmethod
    def outcome(job):
        if job.get("cancelled"):
            return "cancelada"
        return "ok" if job.get("rc") == 0 else "error"

    def cancel(self):
        if self.busy and self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            self.job["cancelled"] = True
            self.job["lines"].append("[zmister] cancelado por el usuario")
            return True
        return False

    def _save_history(self, job):
        h = self.history()
        h.append({"id": job["id"], "action": job["action"], "source": job["source"], "started": job["started"],
                  "duration": round(job["ended"] - job["started"], 1), "rc": job["rc"], "lines": len(job["lines"]),
                  "estado": self.outcome(job), "resumen": job.get("summary") or {}})
        try:
            HISTORY.write_text(json.dumps(h[-100:]))
            logs = CONFIG / "zlogs"
            logs.mkdir(exist_ok=True)
            (logs / f"{job['id']}.log").write_text("\n".join(job["lines"]) + "\n")
            for old in sorted(logs.glob("*.log"))[:-100]:
                old.unlink()
        except Exception:
            pass

    @staticmethod
    def history():
        try:
            h = json.loads(HISTORY.read_text())
        except Exception:
            return []
        for x in h:                            # corridas de antes de 2.1.0: sin "estado"
            if "estado" not in x:
                x["estado"] = "ok" if x.get("rc") == 0 else "cancelada" if x.get("rc") == -signal.SIGTERM else "error"
        return h
