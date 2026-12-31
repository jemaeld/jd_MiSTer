"""Boton Actualizar: zMiSter solo deja la solicitud; el ayudante zmister-updater hace pull + up -d."""
import json, os, sys, tempfile, time, unittest, subprocess
from pathlib import Path
HOME = Path(__file__).resolve().parent.parent
os.environ.setdefault("JD_CONFIG", tempfile.mkdtemp())
os.environ.setdefault("ZM_ENGINE", str(HOME / "tests" / "fake_engine.py"))
sys.path.insert(0, str(HOME / "app"))
from fastapi.testclient import TestClient
import main, updates
CFG = Path(main.rn.CONFIG)
CL = "# x\n\n## 2.2.0 (2027-01-02)\n- dos\n\n## 2.1.0 (2027-01-01)\n- uno\n- otro\n\n## 2.0.1 (2026-12-30)\n- viejo\n"


class Update(unittest.TestCase):
    def setUp(self):
        self.c = TestClient(main.app)
        for f in ("update.request", "updater.alive", "update.status"):
            (CFG / f).unlink(missing_ok=True)
        self.orig = updates.latest

    def tearDown(self):
        updates.latest = self.orig

    def fake(self, **kw):
        base = {"disponible": "9.9.9", "hay_nueva": True, "notas": [], "imagen_lista": True, "error": None}
        updates.latest = lambda cur, force=False: {**base, **kw}

    def alive(self):
        (CFG / "updater.alive").write_text(str(time.time()))

    def test_changelog_y_versiones(self):
        n = updates.changelog_since(CL, "2.0.1")
        self.assertEqual([x["version"] for x in n], ["2.2.0", "2.1.0"]); self.assertEqual(n[1]["notes"], ["uno", "otro"])
        self.assertGreater(updates.vtuple("2.10.0"), updates.vtuple("2.9.9"))

    def test_sin_ayudante_no_pide(self):
        self.fake()
        r = self.c.post("/api/update"); self.assertEqual(r.status_code, 503)
        self.assertFalse((CFG / "update.request").exists())

    def test_latido_viejo_cuenta_como_apagado(self):
        (CFG / "updater.alive").write_text(str(time.time() - 120))
        self.assertFalse(updates.updater_state(CFG)["ayudante_activo"])

    def test_recien_actualizado_no_parece_apagado(self):
        (CFG / "updater.alive").write_text(str(time.time() - 90))                 # no latio mientras descargaba
        (CFG / "update.status").write_text(json.dumps({"estado": "ok", "rc": 0, "fin": time.time() - 10}))
        self.assertTrue(updates.updater_state(CFG)["ayudante_activo"])
        (CFG / "update.status").write_text(json.dumps({"estado": "ok", "rc": 0, "fin": time.time() - 600}))
        self.assertFalse(updates.updater_state(CFG)["ayudante_activo"])

    def test_ya_al_dia(self):
        self.alive(); self.fake(hay_nueva=False, disponible=main.VERSION)
        self.assertEqual(self.c.post("/api/update").status_code, 400)

    def test_imagen_aun_no_publicada(self):
        self.alive(); self.fake(imagen_lista=False)
        self.assertEqual(self.c.post("/api/update").status_code, 409)
        self.assertFalse((CFG / "update.request").exists())

    def test_no_durante_una_corrida(self):
        self.alive(); self.fake()
        main.runner.start("all", "web")
        try:
            self.assertEqual(self.c.post("/api/update").status_code, 409)
        finally:
            for _ in range(60):
                if not main.runner.busy: break
                time.sleep(0.2)
        self.assertFalse((CFG / "update.request").exists())

    def test_pide_actualizacion(self):
        self.alive(); self.fake()
        r = self.c.post("/api/update").json()
        self.assertEqual(r["a"], "9.9.9"); self.assertTrue((CFG / "update.request").exists())
        info = self.c.get("/api/update").json()
        self.assertTrue(info["pedida"] and info["ayudante_activo"]); self.assertEqual(info["actual"], main.VERSION)

    def test_script_del_ayudante(self):
        d = Path(tempfile.mkdtemp())
        updates.install_script(HOME, d)
        sh = (d / "updater.sh").read_text()
        self.assertIn("pull --quiet zmister", sh); self.assertIn("up -d zmister", sh); self.assertNotIn("rm -rf", sh)
        self.assertEqual(subprocess.run(["sh", "-n", str(d / "updater.sh")]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
