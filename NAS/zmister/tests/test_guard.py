import json, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
from guard import CommandGuard


class Clock:
    def __init__(self): self.t = 1_800_000_000.0
    def __call__(self): return self.t


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.clk = Clock()
        self.g = CommandGuard(Path(self.d) / "ids.json", now=self.clk)

    def msg(self, **kw):
        base = {"action": "all", "id": "a1", "ts": self.clk.t}
        base.update(kw)
        return json.dumps({k: v for k, v in base.items() if v is not None})

    def test_a_mismo_id_dos_veces_una_corrida(self):
        self.assertTrue(self.g.check(self.msg(), False, False)[0])
        self.assertEqual(self.g.check(self.msg(), False, False)[1], "id_repetido")

    def test_b_cinco_ordenes_sin_id_una_corrida(self):
        res = [self.g.check("PRESS", False, False)[0] for _ in range(5)]
        self.assertEqual(res, [True, False, False, False, False])

    def test_c_retenida_ignorada(self):
        self.assertEqual(self.g.check(self.msg(), True, False)[1], "retenido")

    def test_d_reinicio_con_broker_reenviando(self):
        self.assertTrue(self.g.check(self.msg(id="x9"), False, False)[0])
        g2 = CommandGuard(Path(self.d) / "ids.json", now=self.clk)   # contenedor reiniciado
        self.assertEqual(g2.check(self.msg(id="x9"), False, False)[1], "id_repetido")

    def test_e_durante_corrida_ocupado(self):
        self.assertEqual(self.g.check(self.msg(id="n1"), False, True)[1], "ocupado")

    def test_f_ts_viejo(self):
        self.assertEqual(self.g.check(self.msg(id="o1", ts=self.clk.t - 61), False, False)[1], "ts_viejo")

    def test_accion_fuera_de_lista(self):
        self.assertEqual(self.g.check(self.msg(action="rm -rf"), False, False)[1], "accion_no_permitida")
        self.assertEqual(self.g.check("hola", False, False)[1], "accion_no_permitida")

    def test_enfriamiento_termina(self):
        self.assertTrue(self.g.check("PRESS", False, False)[0])
        self.clk.t += 121
        self.assertTrue(self.g.check("PRESS", False, False)[0])

    def test_cancel_solo_si_hay_corrida(self):
        self.assertEqual(self.g.check(self.msg(action="cancel", id="c1"), False, False)[1], "nada_que_cancelar")
        self.assertTrue(self.g.check(self.msg(action="cancel", id="c2"), False, True)[0])

    def test_logo_existe_para_la_version_mayor(self):
        home = Path(__file__).resolve().parent.parent
        major = (home / "VERSION").read_text().strip().split(".")[0]
        self.assertTrue((home / "web" / "assets" / f"logo-v{major}.svg").is_file(),
                        f"falta web/assets/logo-v{major}.svg: una version mayor nueva exige su logo (ver docs/VERSIONES_Y_LOGO.md)")


if __name__ == "__main__":
    unittest.main()
