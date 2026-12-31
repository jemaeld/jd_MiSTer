"""Motor 1.9.0: de los discos POSIBLE solo se bajan los de jd_disks_want.list, a ManualRomDownloded/CHD/<set>/."""
import importlib.util, json, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
HOME = Path(__file__).resolve().parent.parent


def engine(cfg):
    os.environ["JD_CONFIG"] = str(cfg)
    spec = importlib.util.spec_from_file_location("jd_update_dw", HOME / "engine" / "jd_update.py")
    eng = importlib.util.module_from_spec(spec); spec.loader.exec_module(eng)
    eng.STATE_DIR = Path(cfg)
    return eng


class DisksWant(unittest.TestCase):
    def setUp(self):
        self.cfg, self.root = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        old = os.environ.get("JD_CONFIG")
        self.eng = engine(self.cfg)
        if old: os.environ["JD_CONFIG"] = old
        T = "MAME CHDs.torrent"
        self.tmap = {T: {"file": T, "infohash": "abc", "files": [
            {"index": 1, "path": "CHDs/wargods/wargods_a.chd", "size": 100},
            {"index": 2, "path": "CHDs/wargods/wargods_b.chd", "size": 200},
            {"index": 3, "path": "CHDs/dlair/dlair.chd", "size": 999}]}}
        items = [
            {"kind": "POSIBLE", "name": "wargods", "status": "POSIBLE", "rbfs": ["blahm1d_wargods"], "mras": [], "chd_name": "wargods_a.chd, wargods_b.chd",
             "dest": None, "torrent": {"file": T, "path": "CHDs/wargods/wargods_a.chd", "paths": ["CHDs/wargods/wargods_a.chd", "CHDs/wargods/wargods_b.chd"]}},
            {"kind": "POSIBLE", "name": "dlair", "status": "POSIBLE", "rbfs": ["LaserdiscGames"], "mras": [], "chd_name": "dlair.chd",
             "dest": None, "torrent": {"file": T, "path": "CHDs/dlair/dlair.chd", "paths": ["CHDs/dlair/dlair.chd"]}}]
        (self.cfg / "JD_Discos.json").write_text(json.dumps(items))

    def jobs(self):
        dl, _local, notes = self.eng.disk_jobs(self.root, SimpleNamespace(dry_run=True), self.tmap)
        return sorted(o["dest"] for j in dl.values() for o in j["outs"]), notes

    def test_sin_lista_no_baja_ningun_posible(self):
        self.assertEqual(self.jobs()[0], [])

    def test_solo_los_elegidos(self):
        (self.cfg / "jd_disks_want.list").write_text("# elegidos\nWarGods\n")
        dests, notes = self.jobs()
        self.assertEqual(dests, ["ManualRomDownloded/CHD/wargods/wargods_a.chd", "ManualRomDownloded/CHD/wargods/wargods_b.chd"])
        self.assertTrue(any("wargods" in n for n in notes))

    def test_ya_bajado_completo_se_salta(self):
        (self.cfg / "jd_disks_want.list").write_text("wargods\n")
        d = self.root / "ManualRomDownloded/CHD/wargods"; d.mkdir(parents=True)
        (d / "wargods_a.chd").write_bytes(b"x" * 100)                  # completo
        (d / "wargods_b.chd").write_bytes(b"x" * 10)                   # incompleto: se vuelve a bajar
        self.assertEqual(self.jobs()[0], ["ManualRomDownloded/CHD/wargods/wargods_b.chd"])


if __name__ == "__main__":
    unittest.main()
