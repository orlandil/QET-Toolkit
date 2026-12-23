"""python3 -m unittest discover test   (nessuna libreria da installare)"""
import csv
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import controlla_qet as q
import genera_plc as g


class Prove(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        q.PERSONALE = Path(self.tmp.name)
        q.carica_regole()

    def tearDown(self):
        self.tmp.cleanup()

    def test_schema_di_prova(self):
        c = q.Controllo(BASE / "esempi/nastro_di_prova.qet")
        c.esegui()
        gruppi = {e[1] for e in c.esiti}
        self.assertIn("Indirizzi PLC", gruppi)
        self.assertIn("Ortografia", gruppi)

    def test_controllo_spento(self):
        v = q.tabella("controlli")
        next(x for x in v if x["Controllo"] == "ortografia")["Attivo"] = "no"
        q.salva_tabella("controlli", v)
        c = q.Controllo(BASE / "esempi/nastro_di_prova.qet")
        c.esegui()
        self.assertNotIn("Ortografia", {e[1] for e in c.esiti})

    def test_valore_sbagliato_non_salvato(self):
        v = q.tabella("fusibili")
        v[0]["Fusibile A"] = "dieci"
        with self.assertRaises(ValueError):
            q.salva_tabella("fusibili", v)
        self.assertFalse((q.PERSONALE / "fusibili.csv").exists())

    def test_moduli_plc(self):
        for m in g.dati("moduli_plc"):
            p = "0.00" if m["Codice"].startswith("C") else ("I" if m["Tipo"] == "DI" else "Q") + ("001" if m["Codice"].startswith("NX") else "0.0")
            r = dict(Modulo="A1", Codice=m["Codice"].replace("*", "XX"), Tipo=m["Tipo"], Partenza=p, Canale="0", Descrizione="PROVA", Campo="K1", Morsettiera="X1", Comune="")
            for nativo in (True, False):
                ET.fromstring(g.genera(g.prepara([r], g.dati("moduli_plc")), nativo).xml())


if __name__ == "__main__":
    unittest.main()
