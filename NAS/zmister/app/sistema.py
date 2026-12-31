"""Linux / MiSTer / menu.rbf: que trae la DB oficial ("seen") contra lo marcado como puesto en la SD ("applied").

Lo escribe el motor en JD_System_state.json. zMiSter solo lo lee, avisa por MQTT una vez por version nueva y
deja marcar como hecho (accion system-ok -> motor sistema-ok).
"""
import hashlib
import json
from pathlib import Path


def estado(config):
    try:
        st = json.loads((Path(config) / "JD_System_state.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        st = {}
    seen, applied = st.get("seen") or {}, st.get("applied") or {}
    cambios = [{"nombre": k, "oficial": v, "en_sd": applied.get(k)} for k, v in seen.items() if applied.get(k) != v]
    firma = hashlib.sha1(json.dumps(sorted((c["nombre"], c["oficial"]) for c in cambios)).encode()).hexdigest()[:12]
    return {"pendiente": bool(cambios), "cambios": cambios, "aplicado": st.get("applied_date"),
            "visto": seen, "firma": firma if cambios else None}


def mensaje(est):
    if not est["pendiente"]:
        return "Linux / MiSTer / menu al dia"
    partes = [f"{c['nombre']} {c['oficial']} (en la SD: {c['en_sd'] or 'sin referencia'})" for c in est["cambios"]]
    return "Hay que actualizar la SD de la MiSTer: " + "; ".join(partes) + ". Corre update_all en la MiSTer y marca como hecho."


class Avisador:
    """Publica <prefijo>/sistema (retenido) siempre, y <prefijo>/aviso solo la primera vez que aparece cada version."""

    def __init__(self, config, path=None):
        self.config = Path(config)
        self.path = Path(path) if path else self.config / "zm_avisos.json"
        self.ultimo = None                      # lo ultimo publicado en <prefijo>/sistema

    def _avisadas(self):
        try:
            return set(json.loads(self.path.read_text()))
        except Exception:  # noqa: BLE001
            return set()

    def revisar(self, publish, notice, force=False):
        """force=True al (re)conectar; si no, solo publica cuando el estado cambio (se llama cada pocos minutos)."""
        est = estado(self.config)
        payload = {k: est[k] for k in ("pendiente", "cambios", "aplicado")}
        if force or payload != self.ultimo:
            publish("sistema", payload, retain=True)
            self.ultimo = payload
        if est["pendiente"]:
            hechas = self._avisadas()
            if est["firma"] not in hechas:
                notice("sistema", mensaje(est))
                hechas.add(est["firma"])
                try:
                    self.path.write_text(json.dumps(sorted(hechas)[-50:]))
                except OSError:
                    pass
        return est
