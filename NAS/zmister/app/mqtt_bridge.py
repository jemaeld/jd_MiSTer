"""Puente MQTT: publica estado/resumen/aviso y recibe ordenes en <prefijo>/cmd (con CommandGuard)."""
import json
import os
import time

try:
    import paho.mqtt.client as mqtt
    from paho.mqtt.subscribeoptions import SubscribeOptions
except ImportError:  # pragma: no cover
    mqtt = None

from guard import CommandGuard
from sistema import Avisador
from runner import Busy, CONFIG, Runner

PREFIX = os.environ.get("MQTT_TOPIC", "zmister")


class Bridge:
    def __init__(self, runner, log=print):
        self.runner = runner
        self.log = log
        self.guard = CommandGuard(CONFIG / "mqtt_ids.json")
        self.client = None
        self.connected = False
        self.avisador = Avisador(CONFIG)
        self.enabled = bool(os.environ.get("MQTT_HOST")) and mqtt is not None

    # ---- logica de ordenes (sin red, probable) ----
    def handle(self, payload, retain):
        ok, why, action, oid = self.guard.check(payload, retain, self.runner.busy)
        if ok:
            if action == "cancel":
                self.runner.cancel()
            else:
                try:
                    self.runner.start(action, "mqtt")
                except Busy:
                    ok, why = False, "ocupado"
        self.log(f"mqtt: orden {action} id={oid} {'aceptada' if ok else 'rechazada ' + why}")
        self.publish("ack", {"id": oid, "action": action, "ok": ok, "motivo": why, "ts": int(time.time())})
        return ok, why

    # ---- red ----
    def start(self):
        if not self.enabled:
            self.log("mqtt: desactivado (sin MQTT_HOST)")
            return
        # MQTT 5: con MQTT 3.1.1 el broker entrega un retenido publicado en vivo con retain=0 y el guard no lo distingue.
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{PREFIX}-{os.uname().nodename}", protocol=mqtt.MQTTv5)
        if os.environ.get("MQTT_USER"):
            c.username_pw_set(os.environ["MQTT_USER"], os.environ.get("MQTT_PASS", ""))
        c.will_set(f"{PREFIX}/disponible", "offline", qos=1, retain=True)
        c.on_connect = self._on_connect
        c.on_message = self._on_message
        c.on_disconnect = self._on_disconnect
        c.reconnect_delay_set(2, 60)
        c.connect_async(os.environ["MQTT_HOST"], int(os.environ.get("MQTT_PORT", "1883")), keepalive=30, clean_start=True)
        c.loop_start()
        self.client = c

    def _on_connect(self, c, userdata, flags, rc, props=None):
        # Reconectar NUNCA inicia nada: solo se anuncia y se vuelve a suscribir.
        # retainAsPublished: el broker conserva la marca retain tambien en vivo, asi el guard siempre la ve.
        c.subscribe(f"{PREFIX}/cmd", options=SubscribeOptions(qos=1, retainAsPublished=True))
        c.publish(f"{PREFIX}/disponible", "online", qos=1, retain=True)
        self.publish("estado", "running" if self.runner.busy else "idle", retain=True)
        self._discovery()
        self.connected = True
        self.check_system(force=True)
        self.log("mqtt: conectado")

    def _on_disconnect(self, c, userdata, flags, rc, props=None):
        self.connected = False

    def check_system(self, force=False):
        """Estado de Linux/MiSTer/menu (retenido) y aviso unico por version nueva. Solo con el broker conectado,
        asi un aviso nunca se da por enviado sin haberse publicado."""
        if self.client is None or not self.connected:
            return None
        return self.avisador.revisar(self.publish, self.notice, force)

    def _on_message(self, c, userdata, msg):
        self.on_command(msg.payload, bool(msg.retain))

    def on_command(self, payload, retain):
        if not (payload or b"").strip():
            return None                      # mensaje vacio = alguien borra un retenido: no es una orden
        res = self.handle(payload, retain)
        if retain:                           # una orden nunca debe quedar retenida en el broker: se borra
            self.publish("cmd", "", retain=True)
        return res

    def publish(self, sub, data, retain=False):
        if not self.client:
            return
        payload = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        self.client.publish(f"{PREFIX}/{sub}", payload, qos=1, retain=retain)

    def on_runner_event(self, kind, job):
        if kind == "start":
            self.publish("estado", "running", retain=True)
        elif kind in ("progress", "stage"):
            st = job.get("stage") or {}
            self.publish("progreso", {"id": job["id"], "lineas": len(job["lines"]), "etapa": st.get("n"), "etapas": st.get("total"),
                                      "nombre_etapa": st.get("nombre"), "ultima": job["lines"][-1][:200] if job["lines"] else ""})
        elif kind == "end":
            estado = Runner.outcome(job)
            sm = job.get("summary") or {}
            self.publish("estado", estado, retain=True)
            self.publish("resumen", {"id": job["id"], "accion": job["action"], "origen": job["source"], "rc": job["rc"], "estado": estado,
                                     "duracion_s": round(job["ended"] - job["started"], 1), "lineas": len(job["lines"]),
                                     "descargados": (sm.get("update") or {}).get("descargados"),
                                     "zips_traidos": (sm.get("fetch") or {}).get("traidos"),
                                     "no_cargan": (sm.get("check") or {}).get("no_cargan")}, retain=True)
            self.check_system()

    def notice(self, kind, message):
        self.publish("aviso", {"tipo": kind, "mensaje": message})

    def _discovery(self):
        # Todo cuelga del prefijo: otra instancia (p. ej. MQTT_TOPIC=zmtest) no pisa el dispositivo de la principal.
        dev = {"identifiers": [PREFIX], "name": "zMiSter 2.0" if PREFIX == "zmister" else f"zMiSter 2.0 ({PREFIX})",
               "manufacturer": "Jemael"}
        base, avail = f"homeassistant/%s/{PREFIX}", f"{PREFIX}/disponible"
        cfg = {
            f"{base % 'button'}/run_all/config": {"name": "Ejecutar todo", "unique_id": f"{PREFIX}_run_all", "command_topic": f"{PREFIX}/cmd",
                                                   "payload_press": "PRESS", "availability_topic": avail, "device": dev},
            f"{base % 'sensor'}/estado/config": {"name": "Estado", "unique_id": f"{PREFIX}_estado", "state_topic": f"{PREFIX}/estado",
                                                 "availability_topic": avail, "device": dev},
            f"{base % 'sensor'}/resumen/config": {"name": "Ultima corrida (s)", "unique_id": f"{PREFIX}_resumen", "state_topic": f"{PREFIX}/resumen",
                                                  "value_template": "{{ value_json.duracion_s }}", "unit_of_measurement": "s",
                                                  "json_attributes_topic": f"{PREFIX}/resumen", "availability_topic": avail, "device": dev},
            f"{base % 'binary_sensor'}/sistema/config": {"name": "Linux/MiSTer por actualizar", "unique_id": f"{PREFIX}_sistema",
                                                         "state_topic": f"{PREFIX}/sistema", "device_class": "update",
                                                         "value_template": "{{ 'ON' if value_json.pendiente else 'OFF' }}",
                                                         "json_attributes_topic": f"{PREFIX}/sistema", "availability_topic": avail, "device": dev},
        }
        for t, p in cfg.items():
            self.client.publish(t, json.dumps(p), qos=1, retain=True)
