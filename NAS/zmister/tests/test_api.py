import os, sys, tempfile, time, unittest, json
from pathlib import Path
HOME = Path(__file__).resolve().parent.parent
tmp = tempfile.mkdtemp()
os.environ.update(JD_CONFIG=tmp, JD_ROOT=tmp, ZM_ENGINE=str(HOME / "tests" / "fake_engine.py"))
sys.path.insert(0, str(HOME / "app"))
from fastapi.testclient import TestClient
import main


class ApiTests(unittest.TestCase):
    def setUp(self): self.c = TestClient(main.app)

    def wait(self):
        for _ in range(60):
            if not self.c.get("/api/status").json()["busy"]: return
            time.sleep(0.2)
        self.fail("no termino")

    def test_version_y_logo(self):
        v = self.c.get("/api/version").json()
        self.assertEqual(v["title"], "zMiSter 2.0"); self.assertEqual(v["logo"], "assets/logo-v2.svg")
        self.assertTrue(v["changelog"])
        self.assertEqual(self.c.get("/assets/logo-v2.svg").status_code, 200)

    def test_candado_unico_y_log_sin_secretos(self):
        r = self.c.post("/api/run/all"); self.assertEqual(r.status_code, 200)
        self.assertEqual(self.c.post("/api/run/all").status_code, 409)       # web
        ok, why = main.bridge.handle(json.dumps({"action": "all", "id": "t-1", "ts": time.time()}), False)
        self.assertFalse(ok); self.assertEqual(why, "ocupado")                # MQTT
        self.wait()
        jid = self.c.get("/api/history").json()[0]["id"]
        log = self.c.get(f"/api/history/{jid}/log").text
        self.assertIn("paso 2", log); self.assertNotIn("secreto", log)

    def test_mqtt_inicia_una_sola_vez(self):
        self.wait(); main.bridge.guard.last_start.clear()
        p = json.dumps({"action": "dry-run", "id": "m-1", "ts": time.time()})
        self.assertTrue(main.bridge.handle(p, False)[0])
        self.assertEqual(main.bridge.handle(p, False)[1], "id_repetido")
        self.wait()
        self.assertEqual(sum(1 for h in self.c.get("/api/history").json() if h["source"] == "mqtt"), 1)

    def test_zip_valida_nombre(self):
        self.wait()
        self.assertEqual(self.c.post("/api/run/zip", json={"zip": "../x"}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
