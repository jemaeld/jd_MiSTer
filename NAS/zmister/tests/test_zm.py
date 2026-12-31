"""zm pasa por la API: mismo candado e historial que el boton y MQTT; nunca corre el motor por fuera."""
import os, socket, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
HOME = Path(__file__).resolve().parent.parent
tmp = tempfile.mkdtemp()
os.environ.update(JD_CONFIG=tmp, JD_ROOT=tmp, ZM_ENGINE=str(HOME / "tests" / "fake_engine.py"))
sys.path.insert(0, str(HOME / "app"))
import uvicorn
import main

ZM = str(HOME / "zm")


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class ZmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.srv = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=cls.port, log_level="error"))
        threading.Thread(target=cls.srv.run, daemon=True).start()
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", cls.port), 0.2).close(); break
            except OSError:
                time.sleep(0.1)
        cls.env = dict(os.environ, ZM_API=f"http://127.0.0.1:{cls.port}")

    @classmethod
    def tearDownClass(cls):
        cls.srv.should_exit = True

    def wait(self):
        for _ in range(60):
            if not main.runner.busy: return
            time.sleep(0.2)

    def test_zm_all_usa_la_api_y_muestra_log(self):
        self.wait()
        r = subprocess.run([sys.executable, ZM, "all"], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("paso 2", r.stdout); self.assertNotIn("secreto", r.stdout)
        self.assertEqual(main.runner.history()[-1]["source"], "cli")

    def test_zm_ocupado_no_corre_otra(self):
        self.wait()
        main.runner.start("all", "web")
        n = len(main.runner.history())
        r = subprocess.run([sys.executable, ZM, "dry-run"], env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 3); self.assertIn("ocupado", r.stderr)
        self.wait()
        self.assertEqual(len(main.runner.history()), n + 1)          # solo la corrida web

    def test_zm_sin_api_no_corre_el_motor(self):
        env = dict(self.env, ZM_API=f"http://127.0.0.1:{free_port()}")
        r = subprocess.run([sys.executable, ZM, "all"], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 2); self.assertNotIn("fake engine", r.stdout)


if __name__ == "__main__":
    unittest.main()
