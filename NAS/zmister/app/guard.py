"""Guardia de ordenes MQTT: decide si una orden recibida puede iniciar una corrida.

Funcion pura (sin red): se prueba sin broker. Reglas (ver docs/ESTANDAR_DISENO_Y_PROCESO.md, seccion 4.3):
 retenidos ignorados, ids repetidos descartados (persisten en disco), ts viejo rechazado,
 sin id -> enfriamiento, ocupado -> rechazo, accion fuera de la lista blanca -> rechazo.
"""
import json
import time
from pathlib import Path

ALLOWED = {"all", "dry-run", "cancel"}
PLAIN_ALIASES = {"press": "all", "all": "all", "dry-run": "dry-run", "cancel": "cancel"}  # carga fija de un boton de Home Assistant


class CommandGuard:
    def __init__(self, ids_path, now=time.time, max_age=60, cooldown=120, keep=200):
        self.ids_path = Path(ids_path)
        self.now = now
        self.max_age = max_age
        self.cooldown = cooldown
        self.keep = keep
        self.last_start = {}      # accion -> instante del ultimo inicio aceptado
        self.ids = self._load()

    def _load(self):
        try:
            return list(json.loads(self.ids_path.read_text()))[-self.keep:]
        except Exception:
            return []

    def _save(self):
        try:
            self.ids_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.ids_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.ids[-self.keep:]))
            tmp.replace(self.ids_path)
        except Exception:
            pass

    def check(self, payload, retain, busy):
        """-> (ok, motivo, accion, id). Si ok, el llamador DEBE iniciar la corrida (y ya queda anotada)."""
        if retain:
            return False, "retenido", None, None
        if isinstance(payload, bytes):
            payload = payload.decode("utf-8", "replace")
        payload = (payload or "").strip()
        oid = None
        ts = None
        try:
            data = json.loads(payload)
            if not isinstance(data, dict):
                raise ValueError
            action = str(data.get("action", "")).strip().lower()
            oid = data.get("id")
            ts = data.get("ts")
        except ValueError:
            action = PLAIN_ALIASES.get(payload.lower(), "")
        if action not in ALLOWED:
            return False, "accion_no_permitida", None, oid
        if ts is not None:
            try:
                if abs(self.now() - float(ts)) > self.max_age:
                    return False, "ts_viejo", action, oid
            except (TypeError, ValueError):
                return False, "ts_invalido", action, oid
        if oid is not None:
            oid = str(oid)
            if oid in self.ids:
                return False, "id_repetido", action, oid
            self.ids.append(oid)
            self._save()
        if action == "cancel":
            return (True, "ok", action, oid) if busy else (False, "nada_que_cancelar", action, oid)
        if busy:
            return False, "ocupado", action, oid
        if oid is None:
            last = self.last_start.get(action)
            if last is not None and self.now() - last < self.cooldown:
                return False, "enfriamiento", action, oid
        self.last_start[action] = self.now()
        return True, "ok", action, oid
