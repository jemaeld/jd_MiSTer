"""2.1.0: eventos del motor, resumen e historial, canceladas, sistema/avisos, ajustes (cron), biblioteca y KPIs."""
import io, json, os, sys, tempfile, time, unittest, importlib.util, contextlib
from pathlib import Path
HOME = Path(__file__).resolve().parent.parent
tmp = tempfile.mkdtemp()
os.environ.update(JD_CONFIG=tmp, JD_ROOT=tmp, ZM_ENGINE=str(HOME / "tests" / "fake_engine.py"))
sys.path.insert(0, str(HOME / "app"))
from fastapi.testclient import TestClient
import main, sistema
CFG = Path(main.rn.CONFIG)


def wait(c):
    for _ in range(60):
        if not c.get("/api/status").json()["busy"]: return
        time.sleep(0.2)
    raise AssertionError("no termino")


class V21(unittest.TestCase):
    def setUp(self):
        self.c = TestClient(main.app); wait(self.c)

    def test_eventos_resumen_y_log_limpio(self):
        self.c.post("/api/run/all")
        time.sleep(0.8)
        st = self.c.get("/api/status").json()["job"]["stage"]
        self.assertEqual(st["total"], 3)
        wait(self.c)
        last = self.c.get("/api/history").json()[0]
        self.assertEqual(last["estado"], "ok")
        self.assertEqual(last["resumen"]["update"]["descargados"], 7)
        log = self.c.get(f"/api/history/{last['id']}/log").text
        self.assertNotIn("@@ZM", log); self.assertIn("--json-events", log)
        k = self.c.get("/api/kpis").json()
        self.assertEqual(k["update"]["descargados"], 7); self.assertEqual(k["ultima_real"]["id"], last["id"])

    def test_cancelada_no_es_error(self):
        self.c.post("/api/run/dry-run"); time.sleep(0.3)
        self.assertTrue(self.c.post("/api/cancel").json()["ok"])
        wait(self.c)
        self.assertEqual(self.c.get("/api/history").json()[0]["estado"], "cancelada")

    def test_historial_viejo_sin_estado(self):
        h = json.loads((CFG / "history.json").read_text()) if (CFG / "history.json").exists() else []
        h.append({"id": "20260101_000000_aaaa", "action": "dry-run", "source": "mqtt", "started": 1, "duration": 3, "rc": -15, "lines": 1})
        (CFG / "history.json").write_text(json.dumps(h))
        self.assertEqual(self.c.get("/api/history").json()[0]["estado"], "cancelada")

    def test_cron_desde_ajustes(self):
        self.assertEqual(self.c.put("/api/settings", json={"cron": "no es cron"}).status_code, 400)
        r = self.c.put("/api/settings", json={"cron": "30 4 * * *"}).json()
        self.assertEqual(r["cron"], "30 4 * * *"); self.assertEqual(r["cron_origen"], "ajustes"); self.assertTrue(r["next_cron"])
        self.assertEqual(self.c.get("/api/status").json()["cron"], "30 4 * * *")
        self.assertEqual(self.c.put("/api/settings", json={"cron": ""}).json()["next_cron"], None)

    def test_cron_en_hora_local(self):
        from datetime import datetime
        nx = datetime.fromtimestamp(main.next_cron("30 4 * * *"))
        self.assertEqual((nx.hour, nx.minute), (4, 30))
        base = datetime(2026, 12, 30, 21, 0).timestamp()          # 9 pm local -> manana 4:30 local
        self.assertEqual(datetime.fromtimestamp(main.next_cron("30 4 * * *", base)), datetime(2026, 12, 31, 4, 30))

    def test_ajustes_sin_secretos(self):
        (CFG / "jd_deluge.ini").write_text("[deluge]\nurl = https://caja.example/deluge\npassword = SUPERSECRETO\n[ftp]\nhost = caja.example\nuser = yo\npassword = OTROSECRETO\n")
        txt = self.c.get("/api/settings").text
        self.assertNotIn("SUPERSECRETO", txt); self.assertNotIn("OTROSECRETO", txt); self.assertNotIn('"yo"', txt)
        a = self.c.get("/api/settings").json()
        self.assertEqual(a["deluge"], "caja.example"); self.assertTrue(a["deluge_listo"] and a["ftp_listo"])
        self.assertEqual(self.c.post("/api/test/mqtt").json()["ok"], False)
        self.assertEqual(self.c.post("/api/test/otra").status_code, 404)

    def test_biblioteca(self):
        (CFG / "JD_Discos.json").write_text(json.dumps([
            {"kind": "FIJO", "name": "a.chd", "status": "OK", "dest": "games/x/a.chd", "rbfs": ["X"], "mras": ["_Arcade/A.mra"], "size": 10},
            {"kind": "POSIBLE", "name": "b", "status": "POSIBLE", "dest": None, "rbfs": ["Y"], "mras": [], "size": 20,
             "torrent": {"file": "MAME.torrent"}}]))
        L = self.c.get("/api/library").json()
        self.assertEqual(L["resumen"], {"total": 2, "listos": 1, "pendientes": 1, "por_estado": {"OK": 1, "POSIBLE": 1}})
        self.assertEqual(L["items"][1]["torrent"], "MAME.torrent")


class Marcar(unittest.TestCase):
    def setUp(self):
        self.c = TestClient(main.app); wait(self.c)
        (CFG / "JD_Discos.json").write_text(json.dumps([
            {"kind": "POSIBLE", "name": "wargods", "status": "POSIBLE", "rbfs": ["W"], "mras": [], "size": 5, "chd_name": "a.chd, b.chd"},
            {"kind": "FIJO", "name": "x.chd", "status": "OK", "rbfs": ["X"], "mras": [], "size": 1}]))
        (CFG / "jd_disks_ignore.list").write_text("# mis ignorados\ncore:TaitoGNET\n")
        (CFG / "jd_disks_want.list").unlink(missing_ok=True)

    def marca(self, m):
        return self.c.post("/api/library/mark", json={"nombre": "wargods", "marca": m})

    def item(self):
        return next(i for i in self.c.get("/api/library").json()["items"] if i["nombre"] == "wargods")

    def test_bajar_ignorar_quitar(self):
        self.assertEqual(self.marca("bajar").status_code, 200)
        self.assertEqual(self.item()["marca"], "bajar"); self.assertIn("wargods", (CFG / "jd_disks_want.list").read_text())
        self.assertEqual(self.c.get("/api/library").json()["marcados"], 1)
        self.marca("ignorar")
        self.assertEqual(self.item()["marca"], "ignorar")
        self.assertNotIn("wargods", (CFG / "jd_disks_want.list").read_text())          # nunca en las dos listas
        ign = (CFG / "jd_disks_ignore.list").read_text()
        self.assertIn("core:TaitoGNET", ign); self.assertIn("# mis ignorados", ign)    # se conserva lo demas
        self.marca(None)
        self.assertIsNone(self.item()["marca"])
        self.assertNotIn("wargods", (CFG / "jd_disks_ignore.list").read_text())

    def test_solo_posibles_y_no_en_corrida(self):
        self.assertEqual(self.c.post("/api/library/mark", json={"nombre": "x.chd", "marca": "bajar"}).status_code, 404)
        self.assertEqual(self.c.post("/api/library/mark", json={"nombre": "../etc", "marca": "bajar"}).status_code, 404)
        self.assertEqual(self.marca("borrar").status_code, 400)
        main.runner.start("dry-run", "web")
        try:
            self.assertEqual(self.marca("bajar").status_code, 409)
        finally:
            wait(self.c)

    def test_en_espera(self):
        self.marca("bajar")
        d = main.HOLD_DIR / "wargods"; d.mkdir(parents=True, exist_ok=True)
        (d / "a.chd").write_bytes(b"x")
        it = self.item()
        self.assertEqual(it["en_espera"], ["a.chd"])
        self.assertEqual(self.c.get("/api/library").json()["marcados"], 1)            # falta b.chd
        (d / "b.chd").write_bytes(b"x")
        self.assertEqual(self.c.get("/api/library").json()["marcados"], 0)

    def test_accion_bajar_discos(self):
        self.assertIn("fetch-disks", main.rn.ACTIONS)
        self.assertEqual(main.rn.ACTIONS["fetch-disks"], ["fetch", "--fetch-only", "disks"])


class Sistema(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def put(self, seen, applied):
        (self.d / "JD_System_state.json").write_text(json.dumps({"seen": seen, "applied": applied, "applied_date": "2026-12-25"}))

    def test_al_dia(self):
        self.put({"Linux": "1"}, {"Linux": "1"})
        e = sistema.estado(self.d); self.assertFalse(e["pendiente"]); self.assertEqual(e["cambios"], [])

    def test_aviso_una_sola_vez_por_version(self):
        pubs, avisos = [], []
        av = sistema.Avisador(self.d)
        self.put({"Linux": "2", "menu.rbf": "a"}, {"Linux": "1", "menu.rbf": "a"})
        for _ in range(3):
            av.revisar(lambda *a, **k: pubs.append(a), lambda t, m: avisos.append(m))
        self.assertEqual(len(avisos), 1); self.assertIn("Linux 2", avisos[0]); self.assertEqual(len(pubs), 1)
        self.put({"Linux": "3", "menu.rbf": "a"}, {"Linux": "1", "menu.rbf": "a"})           # otra version -> otro aviso
        av.revisar(lambda *a, **k: None, lambda t, m: avisos.append(m))
        self.assertEqual(len(avisos), 2)
        self.put({"Linux": "3", "menu.rbf": "a"}, {"Linux": "3", "menu.rbf": "a"})           # marcado como hecho
        self.assertFalse(av.revisar(lambda *a, **k: None, lambda t, m: avisos.append(m))["pendiente"])
        self.assertEqual(len(avisos), 2)

    def test_sistema_solo_se_publica_si_cambia(self):
        pubs = []
        av = sistema.Avisador(self.d)
        self.put({"Linux": "2"}, {"Linux": "1"})
        av.revisar(lambda *a, **k: pubs.append(a[1]), lambda t, m: None)
        av.revisar(lambda *a, **k: pubs.append(a[1]), lambda t, m: None)          # igual: no publica
        self.assertEqual(len(pubs), 1)
        self.put({"Linux": "2"}, {"Linux": "2"})                                   # marcado a mano fuera de una corrida
        av.revisar(lambda *a, **k: pubs.append(a[1]), lambda t, m: None)
        self.assertEqual(len(pubs), 2); self.assertFalse(pubs[-1]["pendiente"])
        av.revisar(lambda *a, **k: pubs.append(a[1]), lambda t, m: None, force=True)   # reconexion: siempre
        self.assertEqual(len(pubs), 3)

    def test_sin_broker_no_se_da_por_avisado(self):
        os.environ.setdefault("MQTT_TOPIC", "zmister")
        import mqtt_bridge
        b = mqtt_bridge.Bridge(type("R", (), {"busy": False})(), log=lambda m: None)
        b.avisador = sistema.Avisador(self.d)
        self.put({"Linux": "9"}, {"Linux": "1"})
        self.assertIsNone(b.check_system())                 # sin conexion: no publica ni marca
        self.assertFalse((self.d / "zm_avisos.json").exists())


class Motor(unittest.TestCase):
    def test_json_events_solo_con_la_opcion(self):
        spec = importlib.util.spec_from_file_location("jd_update_t", HOME / "engine" / "jd_update.py")
        eng = importlib.util.module_from_spec(spec); spec.loader.exec_module(eng)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            eng.zm_event("update", descargados=1)
        self.assertEqual(out.getvalue(), "")
        eng.JSON_EVENTS = True
        with contextlib.redirect_stdout(out):
            eng.zm_event("update", descargados=1)
        line = out.getvalue().strip()
        self.assertTrue(line.startswith("@@ZM "))
        self.assertEqual(json.loads(line[5:]), {"ev": "update", "descargados": 1})
        self.assertEqual(eng.VERSION, "1.9.0")


if __name__ == "__main__":
    unittest.main()
