"""python3 -m unittest discover test   (nessuna libreria da installare)"""
import ast
import base64
import csv
import html.parser
import json
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
import uuid
import io
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
import controlla_qet as q
import genera_plc as g
import blocco
import confronto
import lingua
import nuovo_progetto
import tabella_excel


class Prove(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        q.PERSONALE = Path(self.tmp.name)
        lingua.SCELTA, lingua._attuale = Path(self.tmp.name) / "lingua.txt", "it"
        q.carica_regole()

    def tearDown(self):
        self.tmp.cleanup()

    def test_confronto(self):
        """Tra due revisioni trova quello che è cambiato, e niente se cambiano solo gli identificativi interni."""
        t = (BASE / "esempi/nastro_di_prova.qet").read_text(encoding="utf-8")

        def controllo(x):
            f = Path(self.tmp.name) / "r.qet"
            f.write_text(x, encoding="utf-8")
            c = q.Controllo(f)
            c.esegui()
            return c

        def diverso(a, b):
            return confronto.confronta(controllo(a), controllo(b), lambda z: bool(q.TITOLO_MORSETTIERE.search(z)), q.testo_html)
        self.assertEqual(diverso(t, t), [])
        nuovi = {}
        self.assertEqual(diverso(t, re.sub(r"\{[0-9a-f-]{36}\}", lambda m: nuovi.setdefault(m[0], "{%s}" % uuid.uuid4()), t)), [])
        r = ET.fromstring(t)
        for m in r.iter("terminals"):       # QET 0.200.1 riscrive i morsetti in un altro ordine: non è una differenza
            m[:] = reversed(list(m))
        self.assertEqual(diverso(t, ET.tostring(r, encoding="unicode")), [])
        r = ET.fromstring(t)
        fili = max((d.find("conductors") for d in r.findall("diagram")), key=len)
        v = list(fili)
        fili.remove(v[0])
        v[1].set("num", "999")
        e = next(e for e in r.iter("element") if any(i.get("name") == "label" and i.text == "QM1" for i in e.iter("elementInformation")))
        ET.SubElement(e.find("elementInformations"), "elementInformation", name="designation", show="1").text = "LC1D09"
        d = diverso(t, ET.tostring(r, encoding="unicode"))
        self.assertEqual([(x["g"], x["t"]) for x in d], [("Componenti", "cambiato"), ("Collegamenti", "tolto"), ("Collegamenti", "cambiato")])
        self.assertIn(("", "LC1D09"), [(x["prima"], x["dopo"]) for x in d])
        self.assertEqual({x["t"] for x in diverso(ET.tostring(r, encoding="unicode"), t)}, {"nuovo", "cambiato"})
        self.assertEqual([x[0] for x in confronto.fogli(d)], ["Componenti", "Collegamenti"])

    def test_confronto_e_chiudi_dalla_pagina(self):
        f = Path(self.tmp.name) / "a.qet"
        shutil.copyfile(str(BASE / "esempi/nastro_di_prova.qet"), str(f))
        c = q.Controllo(f)
        c.esegui()
        url, aperti = queue.Queue(), []
        vero, q.apri_qet = q.apri_qet, aperti.append
        try:
            s = threading.Thread(target=q.servi, args=(c, f, url.put), daemon=True)
            s.start()
            u = url.get(timeout=10)
            manda = lambda p, d: json.loads(urllib.request.urlopen(urllib.request.Request(u + p, json.dumps(d).encode())).read())
            r = manda("confronta", {"nome": "b.qet", "dati": base64.b64encode(f.read_bytes()).decode()})
            self.assertEqual((r["ok"], r["righe"], r["da"], r["a"]), (True, [], "b.qet", "a.qet"))
            self.assertIn("non riesco a leggere", manda("confronta", {"nome": "b.qet", "dati": "AAAA"})["errore"])
            self.assertTrue(manda("chiudi_qet", {})["ok"])
            s.join(10)
            self.assertFalse(s.is_alive())
            self.assertEqual(aperti, [f])
        finally:
            q.apri_qet = vero

    def test_aiuto(self):
        for a, codice in ((["--help"], 0), (["-h"], 0), (["--sbagliata"], 1)):
            r = subprocess.run([sys.executable, str(BASE / "controlla_qet.py")] + a, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30)
            self.assertEqual(r.returncode, codice)
            self.assertIn(b"python3 controlla_qet.py", r.stdout)

    def test_lingua_completa(self):
        """Ogni frase che il programma può mostrare ha la sua traduzione in lingue/en.csv."""
        lingua._attuale = "en"
        manca = []

        def prova(s, dove):
            """%s può essere un nome, un pezzo facoltativo o il finale di una parola: basta che uno dei casi sia tradotto."""
            s = re.sub(r"%[.\d]*[dgf]", "7", s).replace("%%", "%")
            casi = [s.replace("%s", x) for x in ("XX", "", " (XX)", "i", "x.csv", "a destra", "passa da XX")]
            casi += [x[:1].upper() + x[1:] for x in casi]
            if " " in s.strip() and len(re.findall(r"[^\W\d_]{3,}", s)) > 1 and all(lingua.t(x) == x for x in casi):
                manca.append("%s: %s" % (dove, s[:100]))
        for f in ("controlla_qet.py", "blocco.py", "tabella_excel.py", "nuovo_progetto.py", "catalogo.py", "confronto.py", "stile.py"):
            for n in ast.walk(ast.parse((BASE / f).read_text(encoding="utf-8"))):
                if not isinstance(n, ast.Call):
                    continue
                nome = getattr(n.func, "attr", getattr(n.func, "id", ""))
                if nome not in ("segna", "proponi", "ValueError", "T", "errore", "esito", "testata"):
                    continue
                for a in n.args:
                    a = a.left if isinstance(a, ast.BinOp) and isinstance(a.op, ast.Mod) else a
                    if isinstance(a, ast.Constant) and isinstance(a.value, str) and not a.value.startswith("<"):
                        prova(a.value, "%s:%d" % (f, n.lineno))

        class Testi(html.parser.HTMLParser):
            def handle_data(self, d):
                d = " ".join(d.split())
                if len(re.findall(r"[^\W\d_]{3,}", d)) > 1:
                    prova(d, "pagina")

            def handle_starttag(self, tag, attributi):
                for k, v in attributi:
                    if k in ("title", "placeholder", "aria-label"):
                        prova(v or "", "pagina")
        for nome in dir(q):
            if nome.startswith("HTML_"):
                Testi().feed(getattr(q, nome))
        for n in q.SCHEMI:
            s = q.spiegazioni(n)
            for x in [q.SCHEMI[n][0]] + s["testo"] + list(s["colonne"].values()):
                prova(x, "dati/" + n)
        self.assertEqual("\n".join(manca), "")

    def test_lingua_inglese(self):
        """In inglese: nome delle pagine create, tabella Excel che si rilegge, valori scritti in inglese."""
        lingua._attuale = "en"
        self.assertEqual(lingua.t("Applica: 2 correzioni, 1 campo di distinta"), "Apply: 2 corrections, 1 bill of materials field")
        self.assertEqual(lingua.t("Riga 3: la pagina 9 non c'è"), "Row 3: there is no page 9")
        self.assertEqual(lingua.t("KM1"), "KM1")
        f = Path(self.tmp.name) / "a.qet"
        shutil.copyfile(str(BASE / "esempi/nastro_di_prova.qet"), str(f))
        c = q.Controllo(f)
        c.esegui()
        m = [x for x in c.morsettiere_iniziali() if x["nome"] == "X1"]
        dati, _ = c.aggiungi_pagine(c.dati, m)
        self.assertIn('title="TERMINAL STRIP X1 - GENERATED"', dati.decode())
        f.write_bytes(dati)
        d = q.Controllo(f)
        d.esegui()
        d.morsettiere_iniziali()
        lingua._attuale = "it"          # cambiando lingua la pagina di prima viene sostituita, non raddoppiata
        due = d.aggiungi_pagine(d.dati, m)[0].decode()
        self.assertEqual((due.count("GENERATED"), due.count("GENERATA")), (0, 1))
        for scritta_in, letta_in in (("en", "it"), ("it", "en")):
            lingua._attuale = scritta_in
            x, base = tabella_excel.scrivi_xlsx(c, "s"), tabella_excel.valori(c)
            lingua._attuale = letta_in
            mod, righe, avvisi = tabella_excel.modifiche(c, tabella_excel.leggi_xlsx(x)[1], base)
            self.assertEqual((mod, avvisi), ({}, []))
        lingua._attuale = "en"
        self.assertEqual([blocco._valore("color", "red"), blocco._valore("displaytext", "yes"), blocco._valore("date", "empty")], ["#ff0000", "1", "null"])
        self.assertEqual([blocco._valore("color", "rosso"), blocco._valore("displaytext", "sì")], ["#ff0000", "1"])
        self.assertIn(b'title="COVER"', nuovo_progetto.xml_progetto(nuovo_progetto.valori_iniziali()))
        for v in (tabella_excel.TITOLI, tabella_excel.FOGLI):       # due titoli uguali non si potrebbero più distinguere
            self.assertEqual(len(set(v)), len({lingua.t(x) for x in v}))
        lingua.scegli("en")
        lingua._attuale = None
        self.assertEqual(lingua.lingua(), "en")
        self.assertRaises(ValueError, lingua.scegli, "xx")

    def test_schema_di_prova(self):
        c = q.Controllo(BASE / "esempi/nastro_di_prova.qet")
        c.esegui()
        gruppi = {e[1] for e in c.esiti}
        self.assertIn("Indirizzi PLC", gruppi)
        self.assertIn("Ortografia", gruppi)

    def test_numero_pagina_automatico(self):
        """Con %id e %id/%total di QET le segnalazioni sono le stesse dei numeri scritti a mano."""
        t = (BASE / "esempi/nastro_di_prova.qet").read_text(encoding="utf-8")
        f, visti = Path(self.tmp.name) / "n.qet", []
        for numero in (None, "%id", "%id/%total", "%id di %total", ""):
            f.write_text(t if numero is None else re.sub(r'folio="\d+"', 'folio="%s"' % numero, t), encoding="utf-8")
            c = q.Controllo(f)
            c.esegui()
            visti.append([e[:4] for e in c.esiti])
        self.assertTrue(any("4-D1" in str(e) for e in visti[0]))
        for v in visti[1:]:
            self.assertEqual(v, visti[0])
        self.assertEqual(q.Pagina(2, ET.fromstring('<diagram folio="Q%autonum" auto_page_num="07"/>'), 9).folio, "Q07")

    def test_lampada_non_collegata(self):
        """La lampada di un pulsante luminoso (stato Other) non è un errore; un contatto senza bobina sì; collegata non dice niente."""
        def esito(stato, morsetti=2, collegata=False):
            c = q.Controllo(BASE / "esempi/nastro_di_prova.qet")
            s = next(x for x in c.simboli.values() if x.tipo == "slave" and x.link and not x.e_plc and len(x.term) == 2)
            s.stato, s.term = stato, s.term * (morsetti // 2)
            if not collegata:
                s.link = []
            c.esiti = []
            c.rimandi()
            return [(e[0], e[3].split()[0]) for e in c.esiti if e[2] == s.pos and e[3].split()[0] in ("Lampada", "Contatto")]
        self.assertEqual(esito("Other"), [(q.INFO, "Lampada")])
        self.assertEqual(esito("NO"), [(q.ERR, "Contatto")])
        self.assertEqual(esito("Other", 4), [(q.ERR, "Contatto")])      # lampada + contatto: il contatto va collegato
        self.assertEqual(esito("Other", collegata=True), [])

    def test_controllo_spento(self):
        v = q.tabella("controlli")
        next(x for x in v if x["Controllo"] == "ortografia")["Attivo"] = "no"
        q.salva_tabella("controlli", v)
        c = q.Controllo(BASE / "esempi/nastro_di_prova.qet")
        c.esegui()
        self.assertNotIn("Ortografia", {e[1] for e in c.esiti})

    def test_spiegazioni_dati(self):
        """Le righe # dei file dati: descrivono ogni colonna, si saltano leggendo (anche se riscritte da Excel) e restano salvando."""
        for n, (_, col, *_r) in q.SCHEMI.items():
            s = q.spiegazioni(n)
            self.assertTrue(s["testo"], n)
            self.assertEqual(set(col.split(";")), set(s["colonne"]), n)
        prima = q.tabella("fusibili")
        q.salva_tabella("fusibili", prima)
        f = Path(self.tmp.name) / "fusibili.csv"
        t = f.read_text(encoding="utf-8-sig")
        self.assertTrue(t.startswith("# A cosa serve"))
        self.assertEqual(q.tabella("fusibili"), prima)
        f.write_text("\n".join('"%s";;;' % x.replace('"', '""') if x.startswith("#") else x for x in t.splitlines()), encoding="utf-8-sig")
        self.assertEqual(q.leggi_tabella(f, "fusibili"), prima)

    def test_posizione_quadro(self):
        q.salva_tabella("impostazioni", [dict(x, Valore="7") for x in q.tabella("impostazioni") if x["Voce"] == "contatti_ausiliari_max"])
        q.posizione_quadro("+Q5")
        self.assertEqual(q.REGOLE["posizioni_quadro"], "Q5")
        self.assertEqual({x["Voce"]: x["Valore"] for x in q.leggi_tabella(Path(self.tmp.name) / "impostazioni.csv", "impostazioni")},
                         {"contatti_ausiliari_max": "7", "posizioni_quadro": "Q5"})
        for p in ("", "+", "Q *", "Q;1"):
            with self.assertRaises(ValueError):
                q.posizione_quadro(p)

    def test_catalogo_esempio(self):
        """Senza un catalogo proprio la scheda Distinta e la pagina del catalogo mostrano quello di esempio; il controllo non lo usa."""
        prima = q.archivio.FILE
        q.archivio.FILE = Path(self.tmp.name) / "catalogo.csv"
        try:
            col, righe, data = q.archivio.leggi()
            self.assertIsNone(data)
            self.assertEqual(q.cerca_catalogo("")[1], len(righe))
            self.assertGreater(len(righe), 5)
            self.assertFalse(any(x[col.index("Fornitore")] for x in righe))
            self.assertEqual(q.catalogo(), [])
            q.aggiungi_catalogo([{"designation": "ABC1"}])
            self.assertEqual([v["designation"] for v in q.catalogo(True)], ["ABC1"])
            self.assertEqual(len(q.archivio.leggi()[1]), 1)
        finally:
            q.archivio.FILE = prima

    def test_pagina_di_avvio(self):
        """Senza schema: pagina con i tre pulsanti; scelto il file, la stessa pagina riceve l'indirizzo dello schema."""
        f = Path(self.tmp.name) / "s.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        aperti, scelte = queue.Queue(), ["", str(Path(self.tmp.name) / "manca.qet"), str(f)]
        vere = q.webbrowser.open, q.scegli, q.in_uso
        q.webbrowser.open, q.scegli = aperti.put, lambda: scelte.pop(0)
        fine = threading.Event()
        q.in_uso = lambda u: not fine.is_set()
        t = threading.Thread(target=q.avvio, daemon=True)
        try:
            t.start()
            url = aperti.get(timeout=10)
            leggi = lambda u, d=None: urllib.request.urlopen(u, d, timeout=30).read().decode("utf-8")
            self.assertIn("Nuovo progetto", leggi(url))
            self.assertIn("Crea il progetto", leggi(url + "nuovo"))
            self.assertIn("Archivio materiali", leggi(url + "catalogo"))
            self.assertEqual(json.loads(leggi(url + "scegli", b"")), {})
            self.assertIn("errore", json.loads(leggi(url + "scegli", b"")))
            schema = json.loads(leggi(url + "scegli", b""))["url"]
            self.assertIn("Morsettiere", leggi(schema))
            self.assertIn("Archivio materiali", leggi(schema + "catalogo"))
            self.assertIn("errore", json.loads(leggi(url + "scegli", b"")))
        finally:
            fine.set()
            t.join(10)
            q.webbrowser.open, q.scegli, q.in_uso = vere
            q.ALTRE.clear()

    def test_cartiglio_nuovo_progetto(self):
        """Cartiglio scelto e proprietà del progetto compilati dai campi della copertina."""
        np, d = q.nuovo_progetto, Path(self.tmp.name)
        (d / "x.titleblock").write_text('<?xml version="1.0"?><titleblocktemplate name="Prova"><logos/><grid rows="25;" cols="r50%;r50%;"><field row="0" col="0" name="a"><value>'
                                        '<translation lang="en">%{nom-client}</translation></value><label><translation lang="en">Customer</translation></label></field></grid></titleblocktemplate>', encoding="utf-8")
        (d / "rotto.titleblock").write_text("<titleblocktemplate", encoding="utf-8")
        vere = np.cartelle_cartigli
        np.cartelle_cartigli = lambda: [("I tuoi", d), ("Altri", d / "manca")]
        try:
            self.assertEqual(list(np.cartigli()), ["Prova"])
            v = {"cliente": "Rossi & <Figli>", "commessa": "C1", "impianto": "Nastro\nlinea 2", "quadro": "Q1", "autore": "Tizio", "data": "24/12/2026", "cart_file": "{commessa} - {quadro}", "cart_autore": ""}
            r = ET.fromstring(np.xml_progetto(dict(v, cartiglio="Prova")))
            self.assertEqual(r.get("title"), "Nastro linea 2")
            for e in (r.find("newdiagrams/inset"), r.find("diagram")):
                self.assertEqual([e.get(k) for k in ("plant", "locmach", "filename", "author", "date", "titleblocktemplate", "titleblocktemplateCollection")],
                                 ["Nastro linea 2", "Q1", "C1 - Q1", "", "20261224", "Prova", "embedded"])
            p = {x.get("name"): x.text for x in r.iter("property")}
            self.assertEqual((p["cliente"], p["nom-client"], p["commessa"]), ("Rossi & <Figli>", "Rossi & <Figli>", "C1"))
            self.assertEqual(r.find("titleblocktemplates/titleblocktemplate").get("name"), "Prova")
            self.assertIsNone(ET.fromstring(np.xml_progetto(v)).find("titleblocktemplates"))
            with self.assertRaises(ValueError):
                np.xml_progetto(dict(v, cartiglio="Manca"))
            self.assertEqual(np.data_qet("domani"), "null")
            testi = [e.get("text") for e in r.iter("input")]        # QET legge i testi come HTML: a capo = <br/>
            self.assertIn("Anno di costruzione:<br/>Manufacture year:", testi)
            self.assertIn("Rossi &amp; &lt;Figli&gt;", testi)
        finally:
            np.cartelle_cartigli = vere

    def test_catalogo_excel(self):
        """Catalogo in Excel: righe ordinate, cambiate, aggiunte e tolte; quello che cambia intanto nella pagina resta."""
        a, prima = q.archivio, q.archivio.FILE
        a.FILE = Path(self.tmp.name) / "catalogo.csv"
        try:
            col = ["Codice", "Descrizione", "Produttore"]
            R = [["A1", "uno", "X"], ["A2", "due", "X"], ["A3", "tre", "Y"], ["0044", "quattro", "Y"]]
            segno = a.excel_esporta(col, R, mostra=False)["segno"]
            fx = a.file_excel()[0]

            def riscrivi(righe):
                voci = {}
                for n, x in enumerate(righe):
                    voci[x[0] or " " * (n + 1)] = (x[1:], "", "", None, ())
                fx.write_bytes(tabella_excel.scrivi_xlsx([("Catalogo", [(c, c) for c in col], voci)], segno))
            niente = a.excel_importa(col, R, [1, 2, 3, 4], segno)
            self.assertEqual((niente["nuove"], niente["cambiate"], niente["tolte"]), (0, 0, []))
            riscrivi([["4", "0044", "quattro", "Y"], ["3", "A3", "tre bis", "Y"], ["1", "A1", "uno", "X"], ["", "3044076", "nuovo", "Z"]])
            self.assertIn("chiedi", a.excel_esporta(col, R, mostra=False))
            pagina = [["A1", "uno a video", "X"], ["A2", "due", "X"], ["A3", "tre", "Y"], ["0044", "quattro", "Y"], ["B9", "aggiunto a video", "X"]]
            atteso = [["3044076", "nuovo", "Z"], ["A1", "uno a video", "X"], ["A3", "tre bis", "Y"], ["0044", "quattro", "Y"], ["B9", "aggiunto a video", "X"]]
            for ids, s in (([1, 2, 3, 4, None], segno), ([None] * 5, None)):       # stessa pagina, oppure ricaricata
                r = a.excel_importa(col, pagina, ids, s)
                self.assertEqual([x["v"] for x in r["righe"]], atteso)
                self.assertEqual((r["nuove"], r["cambiate"], r["tolte"]), (1, 1, ["A2"]))
            for ids, s in (([x["x"] for x in r["righe"]], segno), ([None] * 5, None)):   # importare due volte non raddoppia
                due = a.excel_importa(col, atteso, ids, s)
                self.assertEqual(([x["v"] for x in due["righe"]], due["nuove"], due["cambiate"], due["tolte"]), (atteso, 0, 0, []))
            riscrivi([["1", "A2", "uno", "X"], ["2", "A3", "due", "X"], ["3", "A1", "tre", "Y"], ["4", "0044", "quattro", "Y"]])
            with self.assertRaisesRegex(ValueError, "ordinata da sola"):
                a.excel_importa(col, R, [1, 2, 3, 4], segno)
        finally:
            a.FILE = prima

    def test_valore_sbagliato_non_salvato(self):
        v = q.tabella("fusibili")
        v[0]["Fusibile A"] = "dieci"
        with self.assertRaises(ValueError):
            q.salva_tabella("fusibili", v)
        self.assertFalse((q.PERSONALE / "fusibili.csv").exists())

    def test_moduli_plc_proposti(self):
        """Ogni codice della tabella si aggiunge dalla scheda PLC, uno dopo l'altro, senza indirizzi doppi."""
        mod, M = g.dati("moduli_plc"), []
        for i, c in enumerate(dict.fromkeys(m["Codice"] for m in mod)):
            if not c.startswith("CP"):      # le CPU compatte non stanno insieme: indirizzi di partenza fissi
                M.append(g.nuovo(M, "A%d" % i, c, mod, g.impostazioni()))
        ad = [c["ad"] for m in M for q in m["gruppi"] if q["tipo"] not in g.COL_NOME for c in q["canali"]]     # names of ports and signals may repeat
        self.assertEqual(len(ad), len(set(ad)))
        md = [q["partenza"] for m in M if m["codice"] == "CJ2M-MD212" for q in m["gruppi"]]
        self.assertEqual(md, ["2960.00", "2961.00"])
        self.assertTrue(g.trova({("CP1E-N30DR*", "DI"): {"x": 1}}, "CP1EN30DR-D", "DI"))

    def test_cpu_e_moduli_senza_canali(self):
        """CPU, bus adapter, power supplies and empty modules: ports, supply terminals, table, Excel and pages."""
        f, M = Path(self.tmp.name) / "vuoto.qet", []
        f.write_text('<project title="x" version="0.100.0"><diagram order="1" title="A" cols="17" colsize="60" rows="8" rowsize="80" height="640"><elements/><conductors/></diagram><collection/></project>', encoding="utf-8")
        for c in ("6ES7510-1DJ01-0AB0", "6ES7193-6AR00-0AA0", "6ES7193-6AF00-0AA0", "6ES7515-2AN03-0AB0", "6ES7131-6BH01-0BA0", "CJ1W-PA202", "NX-SL3300"):
            M.append(q.plc("plc_nuovo", {"m": M, "codice": c}, f)["modulo"])
        self.assertEqual([x["ad"] for x in M[0]["gruppi"][0]["canali"]], ["X1.P3"])
        self.assertEqual((M[2]["gruppi"][0]["canali"][1]["ad"], M[2]["gruppi"][0]["canali"][1]["pin"]), ("X1.P1R.RD", "2"))
        self.assertEqual(M[5]["gruppi"][0]["canali"], [])
        M[0]["gruppi"][0]["canali"][0]["des"] = "PANNELLO"
        self.assertEqual(q.plc("plc_controlla", {"m": M}, f)["errori"], [])
        self.assertEqual(M, q.plc_leggi(q.plc_testo(M)))
        for stabile in (True, False):
            out, _ = self._inserisci(f, M, stabile)
            r = ET.fromstring(out.read_bytes())
            pag = r.findall("diagram")
            testi = lambda d: [t.text for t in d.iter("text") if t.text]
            cpu = next(d for d in pag if d.get("title").startswith("A1 "))
            for t in ("X1.P3", "RJ45", "X80.1", "1L+", "X80.4", "2L+"):
                self.assertIn(t, testi(cpu))
            self.assertIn("A1-X1.P3", [c.get("num") for c in cpu.iter("conductor")])
            self.assertTrue(any("L2/N" in testi(d) for d in pag))
            self.assertFalse([d for d in pag if d.get("title").startswith("A7 ")])        # nothing to wire: only in the summary
            self.assertEqual(len(r.findall(".//plcMasterData")), 0 if stabile else 1)     # only the module with inputs
            c = q.Controllo(out)
            c.esegui()
            self.assertEqual([e for e in c.esiti if e[0] == q.ERR and "Freccia di rimando" not in e[3]], [])
            self.assertFalse([e for e in c.esiti if "Bobina" in e[3] or "EtherCAT" in e[3]])
        q.plc("plc_excel", {"m": M, "apri": False}, f)
        self.assertEqual(q.plc("plc_excel_leggi", {"m": M}, f)["quanti"], 0)

    def test_contatore_encoder(self):
        """TM Count: inputs, outputs and encoder signals in one module; the signals have names, not addresses."""
        f = Path(self.tmp.name) / "vuoto.qet"
        f.write_text('<project title="x" version="0.100.0"><diagram order="1" title="A" cols="17" colsize="60" rows="8" rowsize="80" height="640"><elements/><conductors/></diagram><collection/></project>', encoding="utf-8")
        M = []
        for k in "01":          # two modules: same signal names, different addresses
            M.append(q.plc("plc_nuovo", {"m": M, "codice": "6ES7138-6AA0%s-0BA0" % k}, f)["modulo"])
        self.assertEqual([g["tipo"] for g in M[0]["gruppi"]], ["DI", "DO", "ENC"])
        enc = M[0]["gruppi"][2]["canali"]
        self.assertEqual([(c["ad"], c["pin"]) for c in enc], [("A", "1"), ("B", "3"), ("N", "5"), ("24VDC", "15"), ("M", "16")])
        enc[0]["des"] = "ENCODER NASTRO"
        self.assertEqual(q.plc("plc_controlla", {"m": M}, f)["errori"], [])
        self.assertEqual(M, q.plc_leggi(q.plc_testo(M)))
        for stabile in (True, False):
            out, _ = self._inserisci(f, M, stabile)
            pag = next(d for d in ET.fromstring(out.read_bytes()).findall("diagram") if "SEGNALI ENCODER" in d.get("title"))
            self.assertIn("ENCODER NASTRO", [t.get("text") for t in pag.iter("input")])
            self.assertIn("A1-A", [c.get("num") for c in pag.iter("conductor")])
        q.plc("plc_excel", {"m": M, "apri": False}, f)
        self.assertEqual(q.plc("plc_excel_leggi", {"m": M}, f)["quanti"], 0)

    def test_moduli_plc(self):
        for m in g.dati("moduli_plc"):
            p = "0.00" if m["Codice"].startswith("C") else ("I" if m["Tipo"] == "DI" else "Q") + ("001" if m["Codice"].startswith("NX") else "0.0")
            r = dict(Modulo="A1", Codice=m["Codice"].replace("*", "XX"), Tipo=m["Tipo"], Partenza=p, Canale="0", Descrizione="PROVA", Campo="K1", Morsettiera="X1", Comune="")
            for nativo in (True, False):
                ET.fromstring(g.genera(g.prepara([r], g.dati("moduli_plc")), nativo).xml())

    def _esempio(self):
        return q.plc_leggi((BASE / "esempi/esempio_io.csv").read_bytes())

    def test_riserve_e_indirizzi_omron(self):
        for stabile in (True, False):
            f = Path(self.tmp.name) / "prova.qet"
            f.write_text(g.genera(g.prepara(g.righe(self._esempio()), q.tabella("moduli_plc"), q.REGOLE), not stabile).xml(), encoding="utf-8")
            c = q.Controllo(f)
            c.esegui()
            self.assertFalse([e for e in c.esiti if "nessun filo collegato" in e[3]])
            self.assertTrue([e for e in c.esiti if "canali di riserva" in e[3]])
            visti = {t for s in c.simboli.values() for t in s.indirizzi}
            self.assertLessEqual({"I0.0", "I001", "5.00", "100.00"}, visti)
        # indirizzo Omron doppio
        f.write_text(f.read_text(encoding="utf-8").replace("<text>5.01</text>", "<text>5.00</text>"), encoding="utf-8")
        c = q.Controllo(f)
        c.esegui()
        self.assertTrue([e for e in c.esiti if e[1] == "Indirizzi PLC" and "5.00" in e[3]])

    def test_scheda_plc(self):
        f, M = Path(self.tmp.name) / "schema.qet", self._esempio()
        self.assertEqual(M, q.plc_leggi(q.plc_testo(M)))
        self.assertEqual(q.plc("plc_controlla", {"m": M}, f)["errori"], [])
        for codice, primi in (("NX-ID5442", ["I017"]), ("6ES7223-1PH32-0XB0", ["I12.0", "Q1.0"]), ("CJ1W-ID211", None), ("CP1W-20EDR1", None)):
            n = q.plc("plc_nuovo", {"m": M, "codice": codice}, f)["modulo"]
            self.assertEqual(n["sigla"], "A6")
            if primi:
                self.assertEqual([x["partenza"] for x in n["gruppi"]], primi)
            self.assertEqual(q.plc("plc_controlla", {"m": M + [n]}, f)["errori"], [])
        with self.assertRaises(ValueError):
            q.plc("plc_crea", {"m": M + [M[0]]}, f)
        with self.assertRaises(g.Errore):
            q.plc("plc_nuovo", {"m": M, "codice": "INESISTENTE"}, f)
        for _ in range(2):
            q.plc("plc_crea", {"m": M, "stabile": True}, f)
        self.assertTrue((Path(self.tmp.name) / "schema_plc.bak").exists())      # stesso file, quello di prima resta come .bak
        self.assertFalse((Path(self.tmp.name) / "schema_plc_2.qet").exists())
        self.assertEqual(q.plc_pagina(f)["moduli"], M)

    def _inserisci(self, f, M, stabile=True):
        orig = q.coppia(f)[0]
        prima = orig.read_bytes()
        c = q.Controllo(q.attivo(f))
        c.esegui()
        r = q.plc("plc_inserisci", {"m": M, "stabile": stabile}, f, c)
        self.assertEqual(orig.read_bytes(), prima)
        return f.parent / re.search(r"copia (\S+\.qet)", r["messaggio"]).group(1), r

    def test_inserisci_pagine_plc(self):
        f, M = Path(self.tmp.name) / "schema.qet", self._esempio()
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        fuori = lambda x: [ET.tostring(d).strip() for d in ET.parse(x).getroot().findall("diagram")]
        for stabile in (True, False):
            q.ripristina(f, "riparti")
            a, r = self._inserisci(f, M, stabile)
            self.assertIn("A1 (pag. 4)", r["avvisi"][0])        # già disegnato a mano: non si ripete
            self.assertEqual(fuori(a)[:5], fuori(f))
            titoli = [d.get("title") for d in ET.parse(a).getroot().findall("diagram")][5:]
            self.assertTrue(titoli and not any(x.startswith("A1 ") for x in titoli))
            # rifatte da capo: stesse pagine, non doppie, e una sola categoria di simboli
            b, r = self._inserisci(a, M, stabile)
            self.assertEqual(a, b)
            self.assertIn("Sostituite %d pagine" % len(titoli), r["messaggio"])
            self.assertEqual([d.get("title") for d in ET.parse(b).getroot().findall("diagram")][5:], titoli)
            self.assertEqual(sum(x.get("name", "").startswith("plc") for x in ET.parse(b).getroot().iter("category")), 1)
        self.assertEqual(q.plc_pagina(q.coppia(b)[0])["moduli"], M)
        # una pagina ritoccata a mano resta com'è e il suo modulo non si ripete
        t = ET.parse(a)
        d = next(d for d in t.getroot().findall("diagram") if d.get("title").startswith("A5 "))
        ET.SubElement(ET.SubElement(d, "shapes"), "shape", type="Line")
        t.write(a, encoding="utf-8")
        n, r = self._inserisci(a, M, False)
        self.assertIn("A5 (pag.", r["avvisi"][0])
        # della pagina ritoccata cambiano solo i collegamenti delle frecce, che ora vanno alle pagine rifatte
        nudo = lambda x: re.sub(rb"<link_uuid [^>]*/>|<links_uuids ?/>|</?links_uuids>|<dynamic_elmt_text [^>]*8ec41ce2-36d6.*?</dynamic_elmt_text>", b"", x)
        self.assertIn(nudo(ET.tostring(d).strip()), [nudo(x) for x in fuori(n)])
        c = q.Controllo(n)
        c.esegui()
        self.assertFalse([e for e in c.esiti if "non esiste più" in e[3]])

    def test_frecce_alimentazione(self):
        """Alimentazioni con le frecce di QET, in catena tra le pagine e collegate a quelle dello schema."""
        r = [dict(Modulo=s, Codice=c, Tipo=t, Partenza=p, Canale="0", Descrizione="PROVA", Campo="K1", Morsettiera="X1", Comune="")
             for s, c, t, p in (("A1", "CP2E-N40DR-D", "DI", "0.00"), ("A1", "CP2E-N40DR-D", "DO", "100.00"), ("A2", "CP1W-8ED", "DI", "2.00"))]
        M = g.moduli(r, g.dati("moduli_plc"), q.REGOLE)
        f = Path(self.tmp.name) / "schema.qet"
        # uno schema con una pagina sola che porta +1: la freccia in partenza e' libera
        P = g.Prog(False)
        P.freccia(g.ARRIVA), P.freccia(g.PARTE)
        P.defi("scatola", "Scatola", "simple", [], (-10, -10, 20, 20), [(0, 0, "e", "1")], "", [])
        p = P.pagina("ALIMENTAZIONE")
        pos = q.REGOLE["plc_positivo"]
        P.filo(p, P.metti(p, "scatola", 100, 100), 0, P.metti(p, g.PARTE, 500, 100), 0, pos)
        f.write_text(P.xml().replace("import/plc/", "import/mio/").replace('name="plc"', 'name="mio"'), encoding="utf-8")
        for giro in range(2):       # la seconda volta le pagine si rifanno e il collegamento resta
            f, r = self._inserisci(f, M)
            self.assertIn("collegate a quelle dello schema: 1", r["messaggio"])
            c = q.Controllo(f)
            c.esegui()
            self.assertFalse([s for s in c.simboli.values() if "potenziale" in s.tipo_file])
            fr = [s for s in c.simboli.values() if s.tipo in q.RIMANDI]
            for s in fr:
                self.assertTrue(all(s.uuid in c.simboli[u].link for u in s.link))
            catena = lambda t: [s.pag.i for s in fr if s.tipo == t and s.link and any(q.num(x[1]) == pos for x in c.fili_di[(s.uuid, 0)])]
            self.assertEqual(catena("next_report")[0], 0)
            self.assertEqual(len(catena("next_report")), len(catena("previous_report")))
            self.assertFalse([s for s in fr if not s.link and any(q.num(x[1]) == pos for x in c.fili_di[(s.uuid, 0)])])
            self.assertEqual(len(c.pagine), 9)          # la mia, due riepiloghi, tre di ingressi e due di uscite della CPU, una dell'espansione

    def test_excel_plc(self):
        """Tabella I/O in Excel: andata e ritorno, righe riordinate, modifiche a video che non si perdono."""
        f, M = Path(self.tmp.name) / "schema.qet", self._esempio()
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        M.append(g.nuovo(M, "A99", next(m["Codice"] for m in g.dati("moduli_plc") if m["Tipo"] == "AI"), g.dati("moduli_plc"), q.REGOLE, ["AI"]))
        fai = lambda cosa, M, **x: q.plc(cosa, dict(x, m=json.loads(json.dumps(M)), apri=False), f)
        canale = lambda M, ad: next(c for m in M for z in m["gruppi"] for c in z["canali"] if c["ad"] == ad)
        fx, _ = q.file_excel_plc(f)

        def ritocca(ordina=False, **cambi):
            """cambi: indirizzo=(titolo, valore)"""
            segno, fogli = tabella_excel.leggi_xlsx(fx.read_bytes())
            (testa, righe), = fogli.values()
            righe = [r + [""] * (len(testa) - len(r)) for _, r in righe]
            for r in righe:
                if r[testa.index("Indirizzo")] in cambi:
                    titolo, v = cambi[r[testa.index("Indirizzo")]]
                    r[testa.index(titolo)] = v
            if ordina:
                righe.sort(key=lambda r: r[testa.index("Descrizione")], reverse=True)
            vero = tabella_excel.fogli_plc(M)[0]
            fx.write_bytes(tabella_excel.scrivi_xlsx([("PLC", vero[1], {r[0]: (r[1:], "", "", None, ()) for r in righe})], segno))
        fai("plc_excel", M)
        self.assertEqual(q.plc_pagina(f)["moduli"], M)          # esportando si salva anche la tabella della scheda
        r = fai("plc_excel_leggi", M)
        self.assertEqual((r["quanti"], r["moduli"], r["avvisi"]), (0, M, []))
        libero = [c["ad"] for c in M[0]["gruppi"][0]["canali"] if not c["des"]]
        a, b = libero[:2] if len(libero) > 1 else [c["ad"] for c in M[0]["gruppi"][0]["canali"]][:2]
        ritocca(ordina=True, **{a: ("Descrizione", "Pulsante  marcia"), b: ("Morsettiera", "=X9")})
        r = fai("plc_excel_leggi", M)
        self.assertEqual(r["quanti"], 2)
        self.assertEqual((canale(r["moduli"], a)["des"], canale(r["moduli"], b)["mors"]), ("Pulsante marcia", "=X9"))
        self.assertIn("chiedi", fai("plc_excel", M))            # modifiche non lette: prima di rifarla lo chiede
        # dopo la lettura una modifica a video vince sulla tabella, prima e dopo il salvataggio
        N = r["moduli"]
        canale(N, a)["des"] = "A VIDEO"
        self.assertEqual(fai("plc_excel_leggi", N, base=r["base"])["quanti"], 0)
        fai("plc_salva", N, base=r["base"])
        r = fai("plc_excel_leggi", N)
        self.assertEqual((r["quanti"], canale(r["moduli"], a)["des"]), (0, "A VIDEO"))
        # una colonna grigia mischiata ferma tutto; negli analogici si scrive solo la descrizione
        ritocca(**{a: ("Modulo", "ALTRO")})
        with self.assertRaisesRegex(ValueError, "Espandi selezione"):
            fai("plc_excel_leggi", N)
        an = next(c["ad"] for m in M for z in m["gruppi"] if z["tipo"][0] == "A" for c in z["canali"])
        fai("plc_excel", N, forza=True)
        ritocca(**{an: ("Morsettiera", "X1")})
        with self.assertRaisesRegex(ValueError, "Morsettiera: su questa riga"):
            fai("plc_excel_leggi", N)

    def test_riepilogo_plc(self):
        """QET 0.100: nessun rimando sopra il riepilogo, la colonna Pagina dice la pagina vera, il controllo lega i canali al modulo."""
        r = [dict(Modulo="A7", Codice="CP1W-8ED", Tipo="DI", Partenza="2.00", Canale="0", Descrizione="PROVA", Campo="S1", Morsettiera="", Comune="")]
        M = g.moduli(r, g.dati("moduli_plc"), q.REGOLE)
        f = Path(self.tmp.name) / "schema.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        for giro in range(2):
            a, _ = self._inserisci(f, M)
            c = q.Controllo(a)
            c.esegui()
            plc = [s for s in c.simboli.values() if s.sigla == "A7"]
            canali = [s for s in plc if s.tipo == "slave"]
            modulo, = [s for s in plc if s.tipo == "master"]
            self.assertEqual(len(canali), 8)
            self.assertFalse([s for s in plc if s.xml.findall("links_uuids/link_uuid")])
            testi = [q.testo_html(i.get("text")) for i in modulo.pag.xml.findall("inputs/input")]
            self.assertEqual(testi.count(canali[0].pag.folio), 8)
            self.assertFalse([e for e in c.esiti if "A7" in e[3] or "2.00" in e[3] and "usato" in e[3]])
            self.assertTrue(all("A7" in s.testi for s in canali))
            self.assertEqual(sum(e[0].tag == "text" and e[0].text == "A7" for e in c._cambia_sigla(modulo)("A8")), 9)      # il modulo e i suoi otto canali
            self.assertEqual({id(e[0]) for e in c._cambia_sigla(modulo)("A8")} & {id(i) for s in canali for i in s.xml.iter("elementInformation")},
                             {id(i) for s in canali for i in s.xml.iter("elementInformation") if i.get("name") == "label"})

    def test_alimentazioni_catalogo(self):
        """Nessuna CPU senza alimentazione e terra, nessun modulo digitale senza comuni, nessun morsetto usato due volte."""
        mod = g.dati("moduli_plc")
        self.assertEqual(len(mod), len({(m["Codice"], m["Tipo"]) for m in mod}))
        for m in mod:
            c, al = m["Codice"], [z.split(":") for z in m["Alimentazioni"].split()]
            with self.subTest(codice=c, tipo=m["Tipo"]):
                self.assertTrue(all(len(z) == 3 for z in al))
                if m["Descrizione"].startswith(("CPU", "SIPLUS CPU")) and m["Tipo"] == "DI":
                    pot = [z[2] for z in al]
                    self.assertIn("PE", pot)
                    self.assertTrue({"+", "-"} <= set(pot) or {"L1", "N"} <= set(pot))
                if m["Tipo"] in ("DI", "DO") and c.startswith(("CP", "CJ1W")):
                    self.assertTrue(al)
                nomi = [z[0] for z in al if z[0] != "COM"]
                self.assertFalse(set(nomi) & set(m["Pin"].split()))
        # il codice completo vince su quello generico, anche scritto senza trattini
        cat = {(m["Codice"], m["Tipo"]): m for m in mod}
        for codice, atteso in (("CP1EN30DRD-29894", "CP1E-N30DR-D*"), ("CP1E-N40DR-A", "CP1E-N40DR-A*"), ("CP1L-EM40DT1-D", "CP1L-EM40DT1-D"), ("CP2E-N40DR-A", "CP2E-N40DR-A")):
            self.assertEqual(g.trova(cat, codice, "DI")["Codice"], atteso)

    def test_inserisci_in_schemi_vuoti(self):
        for i, coda in enumerate(("", "<collection/>", "<collection></collection>", '<collection><category name="import"/></collection>')):
            f = Path(self.tmp.name) / ("v%d.qet" % i)
            f.write_text('<project title="x" version="0.100.0"><diagram title="UNA" order="1" folio="%%id"/>%s</project>' % coda, encoding="utf-8")
            a, r = self._inserisci(f, self._esempio())
            d = ET.parse(a).getroot().findall("diagram")
            self.assertGreater(len(d), 5)
            self.assertEqual({x.get("folio") for x in d}, {"%id"})
        # uno schema fatto solo di pagine PLC create dal programma
        f = Path(self.tmp.name) / "solo.qet"
        f.write_text(g.genera(g.prepara(g.righe(self._esempio()), q.tabella("moduli_plc"), q.REGOLE), False).xml(), encoding="utf-8")
        a, r = self._inserisci(f, self._esempio())
        self.assertEqual(*(len(ET.parse(x).getroot().findall("diagram")) for x in (f, a)))

    def test_testi_in_blocco(self):
        f = Path(self.tmp.name) / "schema.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        c = q.Controllo(f)
        prima, n = f.read_bytes(), blocco.riassunto(c)

        def scrivi(*regole):
            q.ripristina(f, "riparti")
            r = q.modifica_parametri(c, f, list(regole), True)
            self.assertEqual(f.read_bytes(), prima)
            return f.parent / re.search(r"copia (\S+\.qet)", r["messaggio"]).group(1), r
        # solo le sigle: cambiano quelle e nient'altro; simboli, morsetti e fili restano dove sono
        a, r = scrivi(dict(tipo="sigle", pt="+20%"))
        self.assertEqual(r["quanti"], sum(n["sigle"].values()))
        self.assertEqual({k: v for k, v in blocco.riassunto(q.Controllo(a)).items() if k != "sigle"}, {k: v for k, v in n.items() if k != "sigle"})
        x, y = ET.fromstring(prima), ET.parse(a).getroot()
        for e, g2 in zip(x.iter(), y.iter()):
            if e.tag != "dynamic_elmt_text":
                self.assertEqual((e.tag, e.attrib), (g2.tag, g2.attrib))
        # fili: anche quelli nuovi; pagine scelte: le altre restano uguali
        b, r = scrivi(dict(tipo="fili", pt="9"))
        self.assertEqual({e.get("numsize") for e in ET.parse(b).getroot().iter("conductor")}, {"9"})
        b, r = scrivi(dict(tipo="tutti", pt="+1", pagine="2-3"))
        for i, (d, e) in enumerate(zip(x.findall("diagram"), ET.parse(b).getroot().findall("diagram")), 1):
            (self.assertNotEqual if i in (2, 3) else self.assertEqual)(ET.tostring(d), ET.tostring(e))
        # filtro sulle sigle e righe in sequenza: la seconda parte dal risultato della prima
        q.ripristina(f, "riparti")
        r = q.modifica_parametri(c, f, [dict(tipo="sigle", sigle="KM", pt="12"), dict(tipo="sigle", ora="12", pt="+1")], False)
        self.assertTrue(r["righe"] and all("KM" in t["testo"] and "13 punti" in t["cosa"] for t in r["righe"]))
        # testi liberi con formato e carattere
        t = prima.replace(b'text="Commessa: ESEMPIO"', b'text="&lt;html&gt;&lt;body style=&quot;font-family:\'Arial\'; font-size:9pt;&quot;&gt;ESEMPIO&lt;/body&gt;&lt;/html&gt;"')
        self.assertNotEqual(t, prima)
        q.ripristina(f, "riparti")
        f.write_bytes(t)
        prima, c = t, q.Controllo(f)
        b, r = scrivi(dict(tipo="liberi", pt="7", font="Liberation Sans Narrow", dx="10"))
        h = next(e.get("text") for e in ET.parse(b).getroot().iter("input") if "ESEMPIO" in e.get("text"))
        self.assertIn("font-size:7pt", h)
        self.assertIn("'Liberation Sans Narrow'", h)
        for male in (dict(pt="20%"), dict(pt="abc"), dict(pt="-20"), dict(pt="9", pagine="99"), dict(font="a;b"), dict(dx="nan")):
            with self.assertRaises(ValueError):
                q.modifica_parametri(c, f, [dict(male, tipo="tutti")], True)
        with self.assertRaises(ValueError):
            q.modifica_parametri(c, f, [dict(tipo="sigle", pt="9", sigle="ZZZ")], True)

    def test_parametri(self):
        f = Path(self.tmp.name) / "schema.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())

        def fai(*regole):
            q.modifica_parametri(q.Controllo(q.attivo(f)), f, list(regole), True)
            return ET.parse(q.attivo(f)).getroot()
        x = fai(dict(tipo="fili", par="conductor_section", val="2,5", sigle="L*"), dict(tipo="fili", par="color", val="rosso", sigle="U1"),
                dict(tipo="componenti", par="manufacturer", val="Marca <&> X", sigle="KM", ora="vuoto"), dict(tipo="pagine", par="date", val="24/12/2026", pagine="2-3"))
        for e in x.iter("conductor"):
            self.assertEqual(e.get("conductor_section"), "2,5" if e.get("num").startswith("L") else None)
            self.assertEqual(e.get("color"), "#ff0000" if e.get("num") == "U1" else None)
        self.assertEqual([d.get("date") for d in x.findall("diagram")], [None, "20261224", "20261224", None, None])
        marche = {s.sigla for s in q.Controllo(q.attivo(f)).simboli.values() if s.info.get("manufacturer") == "Marca <&> X"}
        self.assertTrue(marche and all(m.startswith("KM") for m in marche))
        # seconda volta: si somma alla prima; "ora" sceglie dal valore attuale, "vuoto" cancella
        x = fai(dict(tipo="fili", par="conductor_section", val="4", ora="2,5"), dict(tipo="componenti", par="manufacturer", val="vuoto", ora="marca <&> x"))
        self.assertEqual({e.get("conductor_section") for e in x.iter("conductor")}, {"4", None})
        self.assertEqual({e.get("color") for e in x.iter("conductor")}, {"#ff0000", None})
        self.assertFalse(any(s.info.get("manufacturer") == "Marca <&> X" for s in q.Controllo(q.attivo(f)).simboli.values()))
        for male in (dict(tipo="fili", par="color", val="boh"), dict(tipo="pagine", par="date", val="31/2/2026"), dict(tipo="fili", par="condsize", val="nan"),
                     dict(tipo="pagine", par="pt", val="3"), dict(tipo="pagine", par="title", val="A", sigle="KM")):
            with self.assertRaises(ValueError):
                fai(male)

    def test_quadro_e_campo(self):
        f = Path(self.tmp.name) / "schema.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())

        def punti(*regole):
            q.ripristina(f, "riparti")
            if regole:
                q.modifica_parametri(q.Controllo(f), f, [dict(tipo="componenti", par="location", **x) for x in regole], True)
            return [p for p in q.Controllo(q.attivo(f)).punti_morsettiera().values() if p["m"] == "X1"]
        prima = punti()                                          # solo motori riconosciuti: già sotto
        self.assertTrue(all(p["b"][0].startswith("M") and not p["z"] and not p["av"] for p in prima))
        for p in punti(dict(val="+CAMPO", sigle="M"), dict(val="q1", sigle="KM")):
            self.assertIn(" +CAMPO (", p["b"][0])
            self.assertNotIn("+Q1", " ".join(p["a"]))
            self.assertEqual((p["z"], p["av"]), ("+CAMPO", ""))
        # il quadro ora è dall'altra parte: i lati si scambiano
        for p in punti(dict(val="+CAMPO", sigle="KM"), dict(val="+Q1", sigle="M")):
            self.assertTrue(p["a"][0].startswith("M") and p["b"][0].startswith("KM"))
        # la posizione della morsettiera vince sull'elenco: da +Q2, +Q1 è fuori
        for p in punti(dict(val="+Q1", sigle="KM"), dict(val="+Q2", sigle="M, X1")):
            self.assertTrue(p["b"][0].startswith("KM") and p["z"] == "+Q1")
        # la posizione scelta nella pagina vince su tutto, e il disegno la segue
        punti(dict(val="+Q1", sigle="KM, X1"), dict(val="+CAMPO", sigle="M"))
        c = q.Controllo(q.attivo(f))
        c.esegui()
        m = next(x for x in c.morsettiere_iniziali() if x["nome"] == "X1")
        self.assertEqual(m["sopra"], "")
        c.morsettiere_iniziali({"X1": dict(m, sopra="+CAMPO")})
        for p in (p for p in c.punti.values() if p["m"] == "X1"):
            self.assertTrue(p["a"][0].startswith("M") and p["b"][0].startswith("KM") and p["z"] == "+Q1")
        self.assertEqual({p["av"] for p in punti(dict(val="+CAMPO", sigle="M, KM"))}, {"due lati esterni"})
        self.assertEqual({p["av"] for p in punti(dict(val="+Q1", sigle="M, KM"))}, {"due lati interni"})

    def test_excel(self):
        f = Path(self.tmp.name) / "schema.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        adesso = lambda: q.Controllo(q.attivo(f))
        fx, _ = q.file_excel(f)

        def fai(cosa, **x):
            return q.excel(cosa, dict(x, apri=False), adesso(), f)

        def ritocca(*cambi):
            """cambi: (foglio, titolo della colonna, quale riga, nuovo valore), come farebbe una persona in Excel"""
            d = fx.read_bytes()
            segno, fogli = tabella_excel.leggi_xlsx(d)
            veri = tabella_excel.fogli
            finti = []
            for nome, col, voci in veri(adesso()):
                testa, righe = fogli[nome]
                righe = {r[0]: r + [""] * (len(testa) - len(r)) for _, r in righe}
                for g, titolo, quale, v in cambi:
                    if g == nome:
                        for r in righe.values():
                            if quale(r):
                                r[testa.index(titolo)] = v
                finti.append((nome, col, {k: (r[1:], "", "", None, ()) for k, r in righe.items()}))
            tabella_excel.fogli = lambda c: finti
            try:
                fx.write_bytes(tabella_excel.scrivi_xlsx(None, segno))
            finally:
                tabella_excel.fogli = veri
        fai("excel_esporta")
        self.assertEqual(fai("excel_leggi")["quanti"], 0)
        # ID e colonne grigie in sola lettura, senza proteggere il foglio: protetto non si potrebbe ordinare
        with zipfile.ZipFile(fx) as z:
            x = z.read("xl/worksheets/sheet1.xml").decode()
        self.assertNotIn("sheetProtection", x)
        self.assertRegex(x, r'sqref="A1:A\d+ B1:B\d+ C1:C\d+"')
        # righe ordinate per intero: nessuna modifica. Ordinate a pezzi: ci si ferma
        c = adesso()
        base, ferme = tabella_excel.valori(c), tabella_excel.grigie(c)
        testa, righe = tabella_excel.leggi_xlsx(fx.read_bytes())[1]["Componenti"]
        numeri, sig = [n for n, _ in righe], testa.index("Etichetta")
        celle = [r + [""] * (len(testa) - len(r)) for _, r in righe]
        intere = {"Componenti": (testa, list(zip(numeri, sorted(celle, key=lambda r: r[sig], reverse=True))))}
        tabella_excel.controlla_ordine(c, intere, base, ferme)
        self.assertFalse(tabella_excel.modifiche(c, intere, base)[1])
        senza_id = [[a[0]] + b[1:] for a, b in zip(celle, sorted(celle, key=lambda r: r[sig], reverse=True))]
        una = [a[:sig] + [b] + a[sig + 1:] for a, b in zip(celle, sorted((r[sig] for r in celle), reverse=True))]
        for storte in (senza_id, una):
            with self.assertRaisesRegex(ValueError, "Espandi selezione"):
                tabella_excel.controlla_ordine(c, {"Componenti": (testa, list(zip(numeri, storte)))}, base, ferme)
        # una tabella esportata con i titoli di prima si legge ancora
        veri, tutti = tabella_excel.fogli, tabella_excel.fogli(c)
        al_contrario = {f: {n: v for v, n in m.items() if "_" not in v} for f, m in tabella_excel.VECCHI.items()}
        tabella_excel.fogli = lambda c: [(f, [(al_contrario[f].get(t, t), p) for t, p in col], voci) for f, col, voci in tutti]
        try:
            vecchia = tabella_excel.scrivi_xlsx(None, "x")
        finally:
            tabella_excel.fogli = veri
        with zipfile.ZipFile(io.BytesIO(vecchia)) as z:
            self.assertIn("Impianto", z.read("xl/worksheets/sheet1.xml").decode())
        lette = tabella_excel.leggi_xlsx(vecchia)[1]
        self.assertEqual({f: t[1:] for f, (t, _) in lette.items()}, {f: [t for t, _ in col] for f, col, _ in tutti})
        self.assertEqual(tabella_excel.modifiche(c, lette, base), (tabella_excel.modifiche(c, lette, base)[0], [], []))
        # ogni riga il suo valore, anche con segni che Excel prenderebbe per formule
        ritocca(("Componenti", "Posizione (+)", lambda r: r[3] == "M1", "+CAMPO"), ("Componenti", "Posizione (+)", lambda r: r[3] == "KM1A", "+Q1"), ("Componenti", "Etichetta", lambda r: r[3] == "M2", "M20"),
                ("Fili", "Sezione del filo", lambda r: r[4] == "L1", "2,5"), ("Fili", "Sezione del filo", lambda r: r[4] == "L2", "4"), ("Pagine", "Data", lambda r: r[1] == "2", "24/12/2026"),
                ("Testi", "Testo", lambda r: r[4] == "Commessa: ESEMPIO", "Commessa: <1> & 2"), ("Testi", "Dimensione", lambda r: r[4] == "QM1", "12"))
        with self.assertRaises(ValueError):
            fai("excel_scrivi", letto="altro")
        r = fai("excel_leggi")
        fai("excel_scrivi", letto=r["letto"])
        x = {s.sigla: s for s in adesso().simboli.values()}
        self.assertEqual([x[k].info.get("location") for k in ("M1", "KM1A", "QM1")], ["+CAMPO", "+Q1", None])
        self.assertIn("M20", x)
        self.assertEqual({(e.get("num"), e.get("conductor_section")) for e in adesso().root.iter("conductor") if e.get("num") in ("L1", "L2", "L3")}, {("L1", "2,5"), ("L2", "4"), ("L3", None)})
        self.assertIn("Commessa: <1> & 2", [e.get("text") for e in adesso().root.iter("input")])
        self.assertEqual([d.get("date") for d in adesso().root.findall("diagram")][:2], [None, "20261224"])
        self.assertEqual(fai("excel_leggi")["quanti"], 0)
        # annulla: le stesse modifiche si possono riapplicare. Poi si torna indietro scrivendo il valore di prima
        q.ripristina(f, "annulla")
        self.assertEqual(fai("excel_leggi")["quanti"], r["quanti"])
        fai("excel_scrivi", letto=r["letto"])
        ritocca(("Componenti", "Posizione (+)", lambda r: r[3] == "M1", ""))
        self.assertEqual([y["cosa"] for y in fai("excel_leggi")["righe"]], ["Posizione (+): da +CAMPO a vuoto"])
        # una modifica fatta altrove dopo l'esportazione non viene riportata indietro dalla tabella vecchia
        q.modifica_parametri(adesso(), f, [dict(tipo="fili", par="function", val="comando")], True)
        r = fai("excel_leggi")
        self.assertEqual(r["quanti"], 1)
        self.assertTrue(any("dopo l'esportazione" in a for a in r["avvisi"]))
        self.assertIn("chiedi", fai("excel_esporta"))
        # valori sbagliati: si dice dove e non si scrive nulla
        prima = q.attivo(f).read_bytes()
        ritocca(("Fili", "Colore", lambda r: r[4] == "L1", "boh"), ("Testi", "Dimensione", lambda r: r[4] == "QM1", "abc"))
        with self.assertRaisesRegex(ValueError, r"(?s)Fili, riga \d+, Colore:.*Testi, riga \d+, Dimensione"):
            fai("excel_leggi")
        self.assertEqual(q.attivo(f).read_bytes(), prima)
        with self.assertRaises(ValueError):
            tabella_excel.leggi_xlsx(b"non excel")

    def test_copia_unica(self):
        d = Path(self.tmp.name)
        f, copia = d / "schema.qet", d / "schema_controllo.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        orig = f.read_bytes()

        def fai(par, val):
            c = q.Controllo(q.attivo(f))
            q.modifica_parametri(c, f, [dict(tipo="fili", par=par, val=val)], True)
            return c
        fai("conductor_section", "1,5")
        uno = copia.read_bytes()
        vecchio = fai("function", "comando")
        due = copia.read_bytes()
        self.assertIn(b'conductor_section="1,5"', due)
        self.assertEqual(q.coppia(copia), (f, copia))           # aprire la copia o l'originale è lo stesso
        q.ripristina(f, "annulla")
        self.assertEqual(copia.read_bytes(), uno)
        q.ripristina(f, "annulla")
        self.assertEqual(copia.read_bytes(), due)
        # ritocco fatto in QET dopo l'apertura della pagina: non si sovrascrive; ricaricando, resta e la modifica si aggiunge
        c = q.Controllo(copia)
        copia.write_bytes(due.replace(b"MOTORE ROTOCELLA", b"MOTORE A MANO"))
        for x in (c, vecchio, q.Controllo(f)):
            with self.assertRaises(ValueError):
                q.modifica_parametri(x, f, [dict(tipo="fili", par="cable", val="W1")], True)
        fai("cable", "W1")
        self.assertIn(b"MOTORE A MANO", copia.read_bytes())
        # morsettiera inserita due volte: una sola pagina
        for _ in range(2):
            c = q.Controllo(q.attivo(f))
            c.esegui()
            m = c.morsettiere_iniziali()
            t = q.applica(c, f, {"m": m, "disegna": ["X1"]})
        self.assertIn("pag. 6", t)
        # pagina e posizione tra parentesi, e solo se richieste
        testi = lambda rif: " ".join(z[5] for o in c.disegna_morsettiera(dict(next(x for x in m if x["nome"] == "X1"), rif=rif)) for z in o if z[0] == "t")
        self.assertRegex(testi(True), r"KM1A \(2-C\d+\)")
        self.assertNotIn("(", testi(False))
        self.assertIn("M1:1", testi(False))
        self.assertEqual(sum("GENERATA" in p.titolo for p in q.Controllo(copia).pagine), 1)
        q.ripristina(f, "riparti")
        self.assertFalse(copia.exists())
        self.assertEqual(f.read_bytes(), orig)
        self.assertEqual(sorted(p.name for p in d.glob("schema*")), ["schema.qet", "schema_controllo.bak"])


if __name__ == "__main__":
    unittest.main()
