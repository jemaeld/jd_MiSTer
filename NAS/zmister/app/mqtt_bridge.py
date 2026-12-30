"""Puente MQTT: publica estado/resumen/aviso y recibe ordenes en <prefijo>/cmd (con CommandGuard)."""
import json
import os
import time

try:
    import paho.mqtt.client as mqtt
except ImportError:  # pragma: no cover
    mqtt = None

from guard import CommandGuard
from runner import Busy, CONFIG

PREFIX = os.environ.get("MQTT_TOPIC", "zmister")


class Bridge:
    def __init__(self, runner, log=print):
        self.runner = runner
        self.log = log
        self.guard = CommandGuard(CONFIG / "mqtt_ids.json")
        self.client = None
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
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"{PREFIX}-{os.uname().nodename}", clean_session=True)
        if os.environ.get("MQTT_USER"):
            c.username_pw_set(os.environ["MQTT_USER"], os.environ.get("MQTT_PASS", ""))
        c.will_set(f"{PREFIX}/disponible", "offline", qos=1, retain=True)
        c.on_connect = self._on_connect
        c.on_message = self._on_message
        c.reconnect_delay_set(2, 60)
        c.connect_async(os.environ["MQTT_HOST"], int(os.environ.get("MQTT_PORT", "1883")), keepalive=30)
        c.loop_start()
        self.client = c

    def _on_connect(self, c, userdata, flags, rc, props=None):
        # Reconectar NUNCA inicia nada: solo se anuncia y se vuelve a suscribir.
        c.subscribe(f"{PREFIX}/cmd", qos=1)
        c.publish(f"{PREFIX}/disponible", "online", qos=1, retain=True)
        self.publish("estado", "running" if self.runner.busy else "idle", retain=True)
        self._discovery()
        self.log("mqtt: conectado")

    def _on_message(self, c, userdata, msg):
        self.handle(msg.payload, bool(msg.retain))

    def publish(self, sub, data, retain=False):
        if not self.client:
            return
        payload = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        self.client.publish(f"{PREFIX}/{sub}", payload, qos=1, retain=retain)

    def on_runner_event(self, kind, job):
        if kind == "start":
            self.publish("estado", "running", retain=True)
        elif kind == "progress":
            self.publish("progreso", {"id": job["id"], "lineas": len(job["lines"]), "ultima": job["lines"][-1][:200] if job["lines"] else ""})
        elif kind == "end":
            ok = job["rc"] == 0
            self.publish("estado", "ok" if ok else "error", retain=True)
            self.publish("resumen", {"id": job["id"], "accion": job["action"], "origen": job["source"], "rc": job["rc"],
                                     "duracion_s": round(job["ended"] - job["started"], 1), "lineas": len(job["lines"])}, retain=True)

    def notice(self, kind, message):
        self.publish("aviso", {"tipo": kind, "mensaje": message})

    def _discovery(self):
        dev = {"identifiers": ["zmister"], "name": "zMiSter 2.0", "manufacturer": "Jemael"}
        base = "homeassistant"
        cfg = {
            f"{base}/button/zmister/run_all/config": {"name": "Ejecutar todo", "unique_id": "zmister_run_all", "command_topic": f"{PREFIX}/cmd",
                                                        "payload_press": "PRESS", "availability_topic": f"{PREFIX}/disponible", "device": dev},
            f"{base}/sensor/zmister/estado/config": {"name": "Estado", "unique_id": "zmister_estado", "state_topic": f"{PREFIX}/estado",
                                                       "availability_topic": f"{PREFIX}/disponible", "device": dev},
            f"{base}/sensor/zmister/resumen/config": {"name": "Ultima corrida (s)", "unique_id": "zmister_resumen", "state_topic": f"{PREFIX}/resumen",
                                                        "value_template": "{{ value_json.duracion_s }}", "unit_of_measurement": "s",
                                                        "json_attributes_topic": f"{PREFIX}/resumen", "availability_topic": f"{PREFIX}/disponible", "device": dev},
        }
        for t, p in cfg.items():
            self.client.publish(t, json.dumps(p), qos=1, retain=True)
