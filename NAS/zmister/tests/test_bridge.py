"""Puente MQTT sin red: retenidos ignorados y borrados del broker, vacios sin efecto, suscripcion retain-as-published."""
import os, sys, tempfile, time, json, unittest
from pathlib import Path
HOME = Path(__file__).resolve().parent.parent
os.environ.setdefault("JD_CONFIG", tempfile.mkdtemp())
sys.path.insert(0, str(HOME / "app"))
import mqtt_bridge


class FakeRunner:
    def __init__(self): self.busy, self.started = False, []
    def start(self, action, source, zip_name=None): self.started.append((action, source))
    def cancel(self): return False


class FakeClient:
    def __init__(self): self.pubs, self.subs = [], []
    def publish(self, topic, payload, qos=0, retain=False): self.pubs.append((topic, payload, retain))
    def subscribe(self, topic, qos=0, options=None): self.subs.append((topic, options))


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.r = FakeRunner()
        self.b = mqtt_bridge.Bridge(self.r, log=lambda m: None)
        self.b.guard.ids.clear(); self.b.guard.last_start.clear()
        self.b.client = FakeClient()

    def test_retenido_se_ignora_y_se_borra_del_broker(self):
        self.b.on_command(b'{"action":"all"}', True)
        self.assertEqual(self.r.started, [])
        self.assertIn(("zmister/cmd", "", True), self.b.client.pubs)
        ack = [json.loads(p) for t, p, _ in self.b.client.pubs if t == "zmister/ack"][0]
        self.assertEqual(ack["motivo"], "retenido")

    def test_vacio_no_es_orden(self):
        self.assertIsNone(self.b.on_command(b"", True))
        self.assertIsNone(self.b.on_command(b"  ", False))
        self.assertEqual(self.b.client.pubs, []); self.assertEqual(self.r.started, [])

    def test_orden_en_vivo_inicia_y_no_borra(self):
        self.b.on_command(json.dumps({"action": "dry-run", "id": "x1", "ts": time.time()}).encode(), False)
        self.assertEqual(self.r.started, [("dry-run", "mqtt")])
        self.assertNotIn(("zmister/cmd", "", True), self.b.client.pubs)

    def test_suscripcion_retain_as_published(self):
        self.b._on_connect(self.b.client, None, None, 0)
        topic, opts = self.b.client.subs[0]
        self.assertEqual(topic, "zmister/cmd")
        self.assertTrue(opts.retainAsPublished); self.assertEqual(opts.QoS, 1)

    def test_descubrimiento_usa_el_prefijo(self):
        self.b._discovery()
        topics = [t for t, _, r in self.b.client.pubs if t.startswith("homeassistant/") and r]
        self.assertEqual(len(topics), 3)
        self.assertTrue(all(f"/{mqtt_bridge.PREFIX}/" in t for t in topics))
        for t, p, _ in self.b.client.pubs:
            if t.startswith("homeassistant/"):
                self.assertTrue(json.loads(p)["unique_id"].startswith(mqtt_bridge.PREFIX + "_"))


if __name__ == "__main__":
    unittest.main()
