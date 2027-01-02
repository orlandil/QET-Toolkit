"""python3 -m unittest discover test   (nessuna libreria da installare)"""
import collections
import ast
import base64
import csv
import html.parser
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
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
        for f in ("controlla_qet.py", "blocco.py", "tabella_excel.py", "nuovo_progetto.py", "catalogo.py", "confronto.py", "stile.py", "numeri_fili.py", "cartella_lavoro.py", "aggiornamenti.py"):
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
        if q.aggiornamenti:
            Testi().feed(q.aggiornamenti.HTML_PAGINA)
        for n in q.SCHEMI:
            s = q.spiegazioni(n)
            for x in [q.SCHEMI[n][0]] + s["testo"] + list(s["colonne"].values()):
                prova(x, "dati/" + n)
        for n in q.SPECIALI:
            for x in [q.SPECIALI[n][0]] + q.SPIEGA_SPECIALI[n]:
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

    def test_catalogo_formato_qet(self):
        """The catalogue has the layout of the materials list of QElectroTech. An older one is converted when it is saved, and nothing is lost."""
        a, vere = q.archivio, (q.archivio.FILE, q.archivio.PERSONALE, q.archivio.BACKUP)
        a.PERSONALE = Path(self.tmp.name)
        a.FILE, a.BACKUP = a.PERSONALE / "catalogo.csv", a.PERSONALE / "b"

        def intestazione(noti):
            """The rule of MaterialList::isMachineHeaderLine: every name of the second line is known, or equal to the one above."""
            sopra, sotto = [x.split(";") for x in a.FILE.read_text(encoding="utf-8-sig").split("\n")[:2]]
            self.assertEqual(len(sopra), len(sotto))
            self.assertEqual([y for x, y in zip(sopra, sotto) if y and y not in noti and x != y], [])
            return sotto
        # what the materials list knew in version 0.200.1 of December 2026: no EAN
        noti = ["designation", "description", "manufacturer", "supplier", "manufacturer_reference", "machine_manufacturer_reference", "voltage_rating", "current_rating", "width", "height", "depth"]
        try:
            vecchio = "Codice;Descrizione;Produttore;Famiglia;EAN\r\nA1;uno;X;F1;123\r\nA2;due;Y;;\r\n".encode()
            a.FILE.write_bytes(vecchio)
            col, righe, data = a.leggi()
            self.assertEqual(col, ["Codice", "Descrizione", "Produttore", "Famiglia", "EAN"] + a.COLONNE_NUOVE)
            self.assertEqual(a.FILE.read_bytes(), vecchio)          # it changes only when it is saved
            righe[0][10:] = ["600x2000x400", "", "", "Carpenteria", "", "", ""]
            righe[1][10:] = ["", "17,5", "", "Piastra/guida DIN", "40", "3RV2*, 3RT2*", "sì"]
            a.scrivi(col, righe, data)
            sotto = intestazione(noti)
            self.assertEqual(sotto, ["designation", "description", "manufacturer", "Famiglia", "ean", "manufacturer_reference", "voltage_rating", "current_rating", "coil_voltage", "power_rating", "width", "height", "depth", "mounting", "rail_axis", "main_article", "mandatory"])
            self.assertIn('A2;due;Y;;;;;;;;;17.5;;rail;40;3RV2*, 3RT2*;1', a.FILE.read_text(encoding="utf-8-sig"))
            col2, r2, data = a.leggi()
            self.assertEqual((col2, r2[0][10:], r2[1][10:]), (col, ["600", "2000", "400", "Carpenteria", "", "", ""], ["", "17.5", "", "Piastra/guida DIN", "40", "3RV2*, 3RT2*", "sì"]))
            self.assertEqual([v["designation"] for v in q.catalogo()], ["A1", "A2"])
            # rewritten by QElectroTech in another language, with an article and a column of its own: everything is quoted
            righe = [["Artikelnummer", "quantity"] + sotto[1:], ["designation", "quantity"] + sotto[1:]] + [[x[0], ""] + x[1:] for x in list(csv.reader(a.FILE.read_text(encoding="utf-8-sig").split("\n")[2:-1], delimiter=";"))] + [["B1", "2", "tre\nrighe"] + [""] * 15]
            a.FILE.write_bytes(("\n".join(";".join('"%s"' % x for x in r) for r in righe) + "\n").encode("utf-8-sig"))
            col3, r3, data = a.leggi()
            self.assertEqual((col3[:3], len(r3), r3[1][-3]), (["Codice", "quantity", "Descrizione"], 3, "40"))
            q.aggiungi_catalogo([{"designation": "C1", "description": "quattro"}])
            intestazione(noti + ["quantity"])
            self.assertEqual([x[:2] for x in a.leggi()[1]], [["A1", ""], ["A2", ""], ["B1", "2"], ["C1", ""]])
        finally:
            a.FILE, a.PERSONALE, a.BACKUP = vere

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

    def test_dati_novita_del_programma(self):
        """Personal PLC modules: what is new in the program arrives, what the user changed, added or removed stays."""
        K = ("Codice", "Tipo")
        x = lambda c, d: dict(Codice=c, Tipo="DI", Descrizione=d)
        prima = [x("A", "a"), x("B", "b"), x("C", "c"), x("D", "d")]
        ora = [x("A", "a2"), x("N", "nuovo"), x("B", "b2"), x("C", "c"), x("D", "d")]
        mie = [x("A", "a"), x("B", "mio"), x("MIO", "m"), x("D", "d")]          # B changed, MIO added, C removed
        self.assertEqual(q.unisci(mie, prima, prima, K), mie)
        self.assertEqual(q.unisci(mie, prima, [], K), mie)          # rows the program no longer has stay too
        self.assertEqual([(r["Codice"], r["Descrizione"]) for r in q.unisci(mie, prima, ora, K)], [("A", "a"), ("N", "nuovo"), ("B", "mio"), ("MIO", "m"), ("D", "d")])     # only new rows
        v = q.tabella("moduli_plc")
        tutte = len(v)
        v = v[1:] + [dict(v[0], Codice="MIO-CODICE")]
        q.salva_tabella("moduli_plc", v)
        self.assertEqual(q.tabella("moduli_plc"), v)
        p = q.PARTENZA() / "moduli_plc.csv"         # as if the program of that day did not have its last module yet
        r = p.read_text(encoding="utf-8-sig").splitlines(True)
        p.write_text("\ufeff" + "".join(r[:-1]), encoding="utf-8")
        f = q.PERSONALE / "moduli_plc.csv"
        t = [z for z in f.read_text(encoding="utf-8-sig").splitlines(True) if z.split(";")[:4] != r[-1].split(";")[:4]]
        f.write_text("\ufeff" + "".join(t), encoding="utf-8")
        dopo = q.tabella("moduli_plc")
        self.assertEqual(len(dopo), tutte)
        self.assertEqual({tuple(z.items()) for z in dopo}, {tuple(z.items()) for z in v})

    def test_dati_righe_nuove_nelle_altre_tabelle(self):
        """Fuses, overload relays and the other tables: a new row of the program is added, values already there never change, rows removed by the user do not come back."""
        for n in q.AGGIORNATE:
            k = [tuple(x[c].upper().replace(",", ".") for c in q.CHIAVI[n]) for x in q.tabella(n, True)]
            self.assertEqual(len(k), len(set(k)), n)
        dati, vera = Path(self.tmp.name) / "dati", q.DATI
        shutil.copytree(str(vera), str(dati))
        try:
            q.DATI = dati
            v = q.tabella("fusibili")
            tolta, v = v[1], v[:1] + v[2:]
            v[0]["Fusibile A"] = "99"
            q.salva_tabella("fusibili", v)
            shutil.rmtree(str(q.PARTENZA()))            # as saved by an earlier version
            self.assertEqual(q.tabella("fusibili"), v)
            q.segna_partenza()
            self.assertEqual(q.tabella("fusibili"), v)
            f = dati / "fusibili.csv"                   # the next version of the program: a new row and another value in an old one
            r = f.read_text(encoding="utf-8-sig").splitlines()
            c = r[-1].split(";")
            nuova = ";".join(["apparecchio nuovo"] + c[1:])
            c[4] = "77"
            f.write_text("\n".join(r[:-1] + [";".join(c), nuova]) + "\n", encoding="utf-8")
            dopo = q.tabella("fusibili")
            self.assertEqual(dopo[:-1], v)
            self.assertEqual(dopo[-1]["Apparecchio"], "apparecchio nuovo")
            self.assertNotIn(tolta, dopo)
            q.salva_tabella("fusibili", dopo[:-1])      # removed by the user: it does not come back
            q.segna_partenza()
            self.assertEqual(q.tabella("fusibili"), v)
        finally:
            q.DATI = vera
            q.ripristina_tabella("fusibili")

    def test_dati_senza_colonna_comuni(self):
        """A personal PLC table saved before the column Comuni existed is read: the commons are taken from the supplies."""
        v = q.tabella("moduli_plc")
        col = [c for c in v[0] if c != "Comuni"]
        f = q.PERSONALE / "moduli_plc.csv"
        with open(str(f), "w", encoding="utf-8-sig", newline="") as h:
            w = csv.writer(h, delimiter=";")
            w.writerow(col)
            w.writerow([dict(v[0], Alimentazioni="1:L+:+ 2:M:- 3:1M:-")[c] for c in col])
        r = q.tabella("moduli_plc")
        self.assertEqual((len(r), r[0]["Alimentazioni"], r[0]["Comuni"]), (1, "1:L+:+ 2:M:-", "3:1M:-"))

    def test_dati_controllo_delle_caselle(self):
        v = [dict(x) for x in q.tabella("moduli_plc")[:3]]
        self.assertEqual(q.errori_righe("moduli_plc", v), [])
        v[0]["Canali"] = "99"
        v[1]["Alimentazioni"] = "1:L+"
        v[2].update(Codice=v[1]["Codice"].lower(), Tipo=v[1]["Tipo"])
        e = q.errori_righe("moduli_plc", v, 1)
        self.assertEqual([z[:2] for z in e], [(0, "Pin"), (1, "Alimentazioni"), (2, "Codice")])
        self.assertIn("riga 1:", e[0][2])
        with self.assertRaises(ValueError):
            q.salva_tabella("moduli_plc", v)

    def test_dati_confronto_con_csv(self):
        """The CSV is only read: columns by title in any order, Windows encoding, wrong files refused, the table in use untouched."""
        prima = q.tabella("fusibili")
        r = q.csv_da_confrontare("fusibili", "Unita,Valore,Apparecchio,Tensione V,Extra,Fusibile A\nkW,\"7,5\",inverter,,x,25\nA,3,perché,,,6\n".encode("cp1252"))
        self.assertEqual(r["colonne"], ["Apparecchio", "Tensione V", "Valore", "Unita", "Fusibile A"])
        self.assertEqual([(x["Apparecchio"], x["Valore"], x["Fusibile A"]) for x in r["righe"]], [("inverter", "7,5", "25"), ("perché", "3", "6")])
        self.assertEqual(r["ignorate"], ["Extra"])
        for n, d in (("fusibili", b"Apparecchio;Valore\ninverter;3\n"), ("fusibili", b""), ("altro", b"a;b\n")):
            with self.assertRaises(ValueError):
                q.csv_da_confrontare(n, d)
        self.assertEqual([x["Parola"] for x in q.csv_da_confrontare("parole_personali", b"uno\ndue\nuno\n")["righe"]], ["uno", "due"])
        self.assertEqual(q.csv_da_confrontare("copertina", b"Campo;Valore\ncliente;X\n")["righe"], [{"Campo": "cliente", "Valore": "X"}])
        self.assertEqual(q.tabella("fusibili"), prima)

    def test_dati_versioni(self):
        """Every save keeps the previous file, the last 20; a copy can be read again; nothing else can be opened from there."""
        for n in range(23):
            v = q.tabella("fusibili")
            v[0]["Nota"] = "nota %d" % n
            q.salva_tabella("fusibili", v)
        r = q.versioni("fusibili")
        self.assertEqual(len(r), 20)
        self.assertEqual([q.versione_dati("fusibili", x["file"])[0]["Nota"] for x in (r[0], r[-1])], ["nota 21", "nota 2"])
        for brutto in ("../fusibili.csv", "fusibili.csv", ""):
            with self.assertRaises(ValueError):
                q.versione_dati("fusibili", brutto)
        q.ripristina_tabella("fusibili")
        self.assertEqual(q.versione_dati("fusibili", q.versioni("fusibili")[0]["file"])[0]["Nota"], "nota 22")

    def test_dati_copertina_e_parole(self):
        q.salva_tabella("parole_personali", [dict(Parola=x) for x in ("uno", "due", "", "uno")])
        self.assertEqual((q.PERSONALE / "parole_personali.txt").read_text(encoding="utf-8"), "uno\ndue\n")
        with self.assertRaises(ValueError):
            q.salva_tabella("parole_personali", [dict(Parola="due parole")])
        self.assertEqual([x["Parola"] for x in q.righe_speciali("parole_personali")], ["uno", "due"])
        base = q.righe_speciali("copertina")
        v = [dict(x) for x in base]
        v[1]["Valore"] = 'Valore; con "segni"'
        q.salva_tabella("copertina", v)
        self.assertEqual(q.righe_speciali("copertina"), v)
        self.assertEqual(len((q.PERSONALE / "copertina.csv").read_text(encoding="utf-8-sig").splitlines()), 2)       # only what differs
        q.ripristina_tabella("copertina")
        self.assertEqual(q.righe_speciali("copertina"), base)
        self.assertEqual(len(q.versioni("copertina")), 1)

    def test_pagina_gestione_dati(self):
        """The Data page has every table, the tab of a diagram only those used by the check. A change there is noticed by the other pages."""
        dentro, fuori = q.dati_pagina(False), q.dati_pagina()
        self.assertEqual(set(fuori) - set(dentro), {"moduli_plc", "indirizzi_plc", "copertina"})
        self.assertEqual(set(fuori), set(q.SCHEMI) | set(q.SPECIALI))
        url, _ = q.avvia_dati()

        def chiedi(cosa, x=None):
            with urllib.request.urlopen(url + cosa, json.dumps(x).encode() if x is not None else None) as r:
                return r.read().decode()
        h = chiedi("")
        self.assertNotRegex(h, "__[A-Z_]+__")
        self.assertIn("Copertina", h)
        prima = json.loads(chiedi("vivo", {}))["giro"]
        v = q.tabella("fusibili")
        v[0]["Fusibile A"] = "dieci"
        self.assertFalse(json.loads(chiedi("salva_dati", {"nome": "fusibili", "righe": v}))["ok"])
        self.assertEqual(json.loads(chiedi("vivo", {}))["giro"], prima)
        v[0]["Fusibile A"] = "99"
        self.assertTrue(json.loads(chiedi("salva_dati", {"nome": "fusibili", "righe": v}))["ok"])
        self.assertEqual(json.loads(chiedi("vivo", {}))["giro"], prima + 1)
        self.assertEqual(q.tabella("fusibili")[0]["Fusibile A"], "99")
        self.assertFalse(json.loads(chiedi("applica", {}))["ok"])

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

    def test_basette_et200sp(self):
        """The BaseUnit is an accessory of the module: one component, supply terminals only on the light one, counted in the bill of materials."""
        f = Path(self.tmp.name) / "vuoto.qet"
        f.write_text('<project title="x" version="0.100.0"><diagram order="1" title="A" cols="17" colsize="60" rows="8" rowsize="80" height="640"><elements/><conductors/></diagram><collection/></project>', encoding="utf-8")
        M = []
        for k in ("6ES7131-6BH01-0BA0", "6ES7131-6BH01-0BA0", "6ES7135-6HD00-0BA1", "6ES7510-1DJ01-0AB0"):
            M.append(q.plc("plc_nuovo", {"m": M, "codice": k}, f)["modulo"])
        self.assertEqual([m["bas"] for m in M], [g.CHIARA, g.SCURA, g.SCURA, ""])
        self.assertEqual(M, q.plc_leggi(q.plc_testo(M)))
        vecchia = q.plc_testo(M).replace(";Basetta", "").replace(";" + g.CHIARA, "").replace(";" + g.SCURA, "")
        self.assertEqual({m["bas"] for m in q.plc_leggi(vecchia)}, {""})
        for stabile in (True, False):
            out, _ = self._inserisci(f, M, stabile)
            pag = ET.fromstring(out.read_bytes()).findall("diagram")
            morsetti = lambda s: [t.text for d in pag if d.get("title").startswith(s + " ") for t in d.iter("text") if t.text in ("L+", "M")]
            self.assertEqual(sorted(set(morsetti("A1"))), ["L+", "M"])
            self.assertEqual(morsetti("A2") + morsetti("A3"), [])
            c = q.Controllo(out)
            c.esegui()
            v = {x["sigla"]: x for x in c.componenti()}
            self.assertEqual([[a["designation"] for a in v[s]["acc"]] for s in ("A1", "A2", "A3", "A4")], [[g.CHIARA], [g.SCURA], [g.SCURA], []])
            self.assertEqual(v["A1"]["campi"]["designation"], "6ES7131-6BH01-0BA0")
        M[1]["bas"] = "6ES7193-XXXX"
        self.assertIn("non riconosciuta", q.plc("plc_controlla", {"m": M}, f)["errori"][0])

    def test_morsetti_sensori_et200sp(self):
        """The terminals for sensors and loads start without tick; when ticked they have a potential of their own module, that a channel can use."""
        f = Path(self.tmp.name) / "vuoto.qet"
        f.write_text('<project title="x" version="0.100.0"><diagram order="1" title="A" cols="17" colsize="60" rows="8" rowsize="80" height="640"><elements/><conductors/></diagram><collection/></project>', encoding="utf-8")
        M = []
        for k in ("6ES7131-6BF01-0BA0", "6ES7131-6BF01-0BA0", "6ES7136-6BA00-0CA0", "6ES7132-6BF01-0BA0", "6ES7138-6AA01-0BA0"):
            M.append(q.plc("plc_nuovo", {"m": M, "codice": k}, f)["modulo"])
        for m in M:
            self.assertEqual({a["dis"] for a in m["alim"] if a["comune"]}, {"no"})
        self.assertNotIn("9=", q.plc_testo(M))
        self.assertEqual([a["pot"] for a in M[1]["alim"] if a["pin"] in ("9", "10", "11")], ["+24V-A2.1", "+24V-A2.2", "+24V-A2.1"])
        prima = self._inserisci(f, M, True)[0].read_bytes()
        self.assertFalse([w for w in (b"+24V-A", b"+VS0-A3") if w in prima])
        for m in M:
            for a in m["alim"]:
                if a["pin"] in ("9", "10", "12"):
                    a["dis"] = ""
        M[1]["gruppi"][0]["canali"][0].update(des="SENSORE", campo="B1", com="+24V-A2.1")
        self.assertEqual(M, q.plc_leggi(q.plc_testo(M)))
        for stabile in (True, False):
            out, _ = self._inserisci(f, M, stabile)
            n = [x.get("num") for x in ET.fromstring(out.read_bytes()).iter("conductor")]
            for w in ("+24V-A1.1", "+24V-A1.2", "+24V-A2.1", "+24V-A2.2", "+VS0-A3", "+VS1-A3"):
                self.assertIn(w, n)
            self.assertGreater(n.count("+24V-A2.1"), n.count("+24V-A1.1"))
            self.assertFalse([w for w in n if "%" in w])
            c = q.Controllo(out)
            c.esegui()
            self.assertEqual([e for e in c.esiti if e[0] == q.ERR and "Freccia di rimando" not in e[3]], [])
        for m in M:         # with every tick the lines stay on the page, between the title and the first terminals
            for x in m["alim"]:
                x["dis"] = ""
        P = g.genera(g.prepara(g.righe(M), q.tabella("moduli_plc"), q.REGOLE), False)
        for p in P.pag:
            y = [e["y"] for e in p["e"] if e["n"] in (g.ARRIVA, g.PARTE)]
            self.assertTrue(all(60 <= v <= 210 if p.get("su") else 390 < v <= 620 for v in y), (p["t"], y))

    def test_elenco_codici_plc(self):
        """The list has every module with its BaseUnit, goes on to a second page, and is made again without copies."""
        f = Path(self.tmp.name) / "vuoto.qet"
        f.write_text('<project title="x" version="0.100.0"><diagram order="1" title="A" cols="17" colsize="60" rows="8" rowsize="80" height="640"><elements/><conductors/></diagram><collection/></project>', encoding="utf-8")
        M = []
        for k in ["6ES7510-1DJ01-0AB0"] + ["6ES7131-6BH01-0BA0"] * 14:
            M.append(q.plc("plc_nuovo", {"m": M, "codice": k}, f)["modulo"])
        atteso = [("A1", "6ES7510-1DJ01-0AB0"), ("A2", "6ES7131-6BH01-0BA0"), ("", g.CHIARA)]
        for n in range(3, 16):
            atteso += [("A%d" % n, "6ES7131-6BH01-0BA0"), ("", g.SCURA)]
        for giro in range(2):
            out, r = self._inserisci(f, M, True)
            righe = []
            pag = [d for d in ET.fromstring(out.read_bytes()).findall("diagram") if d.get("title").startswith("ELENCO CODICI PLC")]
            self.assertEqual([d.get("title")[-1] for d in pag], ["1", "2"])
            for d in pag:
                t = [i.get("text") for i in d.findall("inputs/input")]
                self.assertEqual(t[:3], ["Sigla", "Codice", "Descrizione"])
                v = collections.defaultdict(list)
                for i in d.findall("inputs/input")[3:]:
                    v[int(i.get("y"))].append(i)
                v = [v[y] for y in sorted(v)]
                self.assertEqual(len(v[0]), 3)          # a BaseUnit never starts a page
                self.assertGreater(int(v[-1][-2].get("x")), int(v[0][1].get("x")))      # and is indented
                righe += [(z[0].get("text") if len(z) == 3 else "", z[-2].get("text")) for z in v]
            self.assertEqual(righe, atteso)
            c = q.Controllo(out)
            c.esegui()
            self.assertEqual(len(c.componenti()), 15)          # the list is not a component of the bill of materials

    def test_preferiti(self):
        """One list of favourites for the catalogue, the bill of materials and the PLC tab; the catalogue file is not touched."""
        a, prima = q.archivio, q.archivio.FILE
        a.FILE = Path(self.tmp.name) / "catalogo.csv"
        try:
            dati = "Codice;Descrizione;Produttore\r\nABC1;rele;X\r\nABC2;rele;X\r\n6ES7510-1DK03-0AB0;CPU;Siemens\r\n".encode()
            a.FILE.write_bytes(dati)
            f = Path(self.tmp.name) / "x.qet"
            codici = lambda: [(v["c"], v["pref"]) for v in q.plc_pagina(f)["codici"]]
            self.assertEqual(a.preferiti(), set())
            self.assertEqual(codici()[0], ("6ES7510-1DK03-0AB0", False))        # without favourites, those in the catalogue come first
            a.segna_preferito("ABC2", True)
            self.assertEqual([(v["designation"], v["pref"]) for v in q.cerca_catalogo("rele")[0]], [("ABC2", True), ("ABC1", False)])
            r = q.plc("plc_preferito", {"codice": "NX-ID5442", "si": True}, f)        # also a module that is not in the catalogue
            self.assertEqual(r["preferiti"], ["NX-ID5442"])
            self.assertEqual(a.preferiti(), {"ABC2", "NX-ID5442"})
            a.segna_preferito("CP1E-N30DR-D", True)          # one of a series
            serie = [c for c, p in codici() if p and c.endswith("*")]
            if serie:
                q.plc("plc_preferito", {"codice": serie[0], "si": False}, f)
                self.assertNotIn("CP1E-N30DR-D", a.preferiti())
            a.segna_preferito("ABC2", False)
            self.assertNotIn("ABC2", a.preferiti())
            self.assertRaises(ValueError, a.segna_preferito, " ", True)
            self.assertEqual(a.FILE.read_bytes(), dati)
        finally:
            a.FILE = prima

    def test_titoli_pagine_plc(self):
        """The title says the kind of module, the same on all its pages."""
        v = {"6ES7510-1DJ01-0AB0": "CPU", "6ES7214-1AG40-0XB0": "CPU", "6ES7138-6AA01-0BA0": "TM COUNT", "6ES7193-6AR00-0AA0": "BUS ADAPTER", "6ES7131-6BH01-0BA0": "DIGITAL INPUT",
             "6ES7132-6BH01-0BA0": "DIGITAL OUTPUT", "6ES7223-1BH32-0XB0": "DIGITAL INPUT/OUTPUT", "6ES7135-6HD00-0BA1": "ANALOG OUTPUT", "NX-ID5442": "DIGITAL INPUT"}
        mod = g.dati("moduli_plc")
        for k, atteso in v.items():
            with self.subTest(codice=k):
                M = g.prepara(g.righe([g.nuovo([], "A1", k, mod, q.REGOLE)]), mod, q.REGOLE)
                t = [p["t"] for p in g.genera(M, False).pag if p["t"].startswith("A1 ")]
                self.assertTrue(t)
                self.assertEqual(len(t), len(set(t)))
                self.assertTrue(all(re.match(re.escape("A1 " + atteso) + r" (%?[IQ]?\d|A[IQ]\d|X\d|A, |ALIMENTAZIONE)", x) for x in t), t)

    def test_disegna_e_accorpa(self):
        """Channels and supply terminals without the tick are not drawn; the short groups of a module share the page."""
        mod = g.dati("moduli_plc")
        nuovo = lambda k, M=(): g.nuovo(list(M), "A%d" % (len(M) + 1), k, mod, q.REGOLE)
        pagine = lambda M, **k: [p for p in g.genera(g.prepara(g.righe(M), mod, q.REGOLE), False, **k).pag if re.match(r"A\d ", p["t"])]
        morsetti = lambda p: [e["val"][1] for e in p["e"] if e["n"].startswith("alimentazione")]
        tm = nuovo("6ES7138-6AA01-0BA0")
        self.assertEqual([p["t"] for p in pagine([tm])], ["A1 TM COUNT I0.0 - I0.2", "A1 TM COUNT Q0.0 - Q0.1", "A1 TM COUNT A, B, N, 24VDC, M"])
        for x in tm["gruppi"]:
            for c in x["canali"]:
                c["dis"] = "" if c["ad"] in ("A", "B", "24VDC", "M") else "no"
        p, = pagine([tm])
        self.assertEqual((p["t"], morsetti(p)), ("A1 TM COUNT A, B, 24VDC, M", ["L+", "M"]))
        self.assertEqual(sum(e["n"].startswith("canale_") for e in p["e"]), 4)
        self.assertEqual([tm], q.plc_leggi(q.plc_testo([tm])))
        # dark base: supply terminals listed without the tick; it can be put, and taken off the light one
        M = [tm, nuovo("6ES7131-6BH01-0BA0", [tm])]
        self.assertEqual([a["dis"] for a in M[1]["alim"]], ["no", "no"])
        self.assertEqual([morsetti(p) for p in pagine(M)][1:], [[], []])
        M[1]["alim"][0]["dis"], M[0]["alim"][1]["dis"] = "", "no"
        self.assertEqual(M, q.plc_leggi(q.plc_testo(M)))
        self.assertEqual([morsetti(p) for p in pagine(M)], [["L+"], ["L+"], []])
        self.assertIn("non riconosciuto", g.verifica([dict(M[0], alim=[dict(pin="L+=x y", dis="no")])], mod, q.REGOLE)[0])
        # nothing to draw: no page, but the module stays in the summary
        for x in M[1]["gruppi"][0]["canali"]:
            x["dis"] = "no"
        M[1]["alim"][0]["dis"] = "no"
        self.assertEqual(len(pagine(M)), 1)
        # the native table of QET 0.200 keeps the position of the channels drawn
        P = g.genera(g.prepara(g.righe([tm]), mod, q.REGOLE), True)
        self.assertEqual([p["t"] for p in P.pag if p["t"].startswith("A1 ")], ["A1 TM COUNT A, B, 24VDC, M"])
        # Excel: yes/no on channels and terminals
        tab = q.tabella_excel.fogli_plc(M)
        base = q.tabella_excel.valori(tab)["PLC"]
        self.assertEqual(sorted({v["dis"] for v in base.values()}), ["no", "sì"])
        k = next(k for k in base if k.startswith("A2|") and "|ALIM|" in k)
        titoli = [t for t, _ in tab[0][1]]
        righe = [(n, [i] + list(v[0])) for n, (i, v) in enumerate(tab[0][2].items(), 2)]
        for _, x in righe:
            if x[0] == k:
                x[-1] = "SI"
        cambi = q.tabella_excel.modifiche(tab, {"PLC": (["ID"] + titoli, righe)}, {"PLC": base})[0]
        self.assertEqual(list(cambi.items()), [((k, "plc", "dis"), "")])
        q.tabella_excel.canali_plc(M)[k][2]["dis"] = ""
        self.assertEqual(M[1]["alim"][0]["dis"], "")
        self.assertIn(b'type="list"', zipfile.ZipFile(io.BytesIO(q.tabella_excel.scrivi_xlsx(tab, "x"))).read("xl/worksheets/sheet1.xml"))

    def test_uscite_analogiche_aq(self):
        """Analogue outputs are AQ1, AQ2...; the tables saved with AO1 are read with the new name."""
        mod = g.dati("moduli_plc")
        a = g.nuovo([], "A1", "6ES7135-6HD00-0BA1", mod, q.REGOLE)
        b = g.nuovo([a], "A2", "6ES7135-6HD00-0BA1", mod, q.REGOLE)
        self.assertEqual([c["ad"] for m in (a, b) for x in m["gruppi"] for c in x["canali"]], ["AQ%d" % n for n in range(1, 9)])
        testo = q.plc_testo([a, b])
        self.assertEqual(q.plc_leggi(testo.replace("AQ", "AO")), [a, b])
        self.assertEqual(q.plc_leggi(testo.replace(";AO;", ";AQ;")), [a, b])

    def test_descrizioni_sopra(self):
        """Channel descriptions: under the inputs and above the outputs, centred on its wire, at most in the space of three lines, never on the title of the page."""
        mod = g.dati("moduli_plc")
        m = g.nuovo([], "A1", "6ES7131-6BH01-0BA0", mod, q.REGOLE)
        testi = ["START", "MODALITA' MANUALE AUTOMATICO", "READY INVERTER TRASPORTATORE PRODOTTO LATO SINISTRO", "PRESSOSTATO GENERALE " * 9, "X" * 60]
        for c, t in zip(m["gruppi"][0]["canali"], testi):
            c["des"] = t.strip()
        p = next(p for p in g.genera(g.prepara(g.righe([m]), mod, q.REGOLE), False).pag if p["t"].startswith("A1 "))
        blocchi = [e for e in p["e"] if e["n"] == "canale_di"]
        righe = [0] * 8
        for x, y, pt, t in p["i"][1:]:
            k = min(range(8), key=lambda k: abs(x + 4 + g.preciso(t, pt) / 2 - blocchi[k]["x"]))
            righe[k] += 1
            self.assertLessEqual(abs(x + 4 + g.preciso(t, pt) / 2 - blocchi[k]["x"]), 1, t)
            self.assertLessEqual(g.preciso(t, pt), 114)
            self.assertTrue(blocchi[k]["y"] + 54 <= y <= blocchi[k]["y"] + 96, (y, t))
        self.assertEqual((righe[:3], righe[5:]), ([1, 3, 4], [1, 1, 1]))
        self.assertLessEqual(max(righe), 4)

    def test_canali_a_morsetto(self):
        """Every digital channel, spares too, is wired to a terminal of the panel with its number; the analogue ones are not."""
        mod, M = g.dati("moduli_plc"), []
        for k in ("6ES7131-6BH01-0BA0", "6ES7132-6BH01-0BA0", "6ES7135-6HD00-0BA1", "6ES7138-6AA01-0BA0"):
            M.append(g.nuovo(M, "A%d" % (len(M) + 1), k, mod, q.REGOLE))
        can = M[0]["gruppi"][0]["canali"]
        can[1].update(des="START", campo="SB1")
        can[2].update(des="PRESSOSTATO", campo="SP1", mors="X7")
        can[3].update(des="INTERNO", campo="KA1", mors="")        # inside the panel: straight to the device
        can[4]["mors"] = ""
        can[5].update(des="CONSENSO", campo="KA7", mors="RIMANDO")      # arrow to the page of KA7
        M[1]["gruppi"][0]["canali"][6]["mors"] = "rimando"
        self.assertEqual(M, q.plc_leggi(q.plc_testo(M)))
        fili, y = collections.defaultdict(list), set()
        P = g.genera(g.prepara(g.righe(M), mod, q.REGOLE), False)
        for p in P.pag:
            di = {e["u"]: e for e in p["e"]}
            for a, ta, b, tb, num, _ in p["c"]:
                if di[b]["n"] == "borne_continuite" and di[a]["n"].startswith("canale_"):
                    self.assertEqual(tb, P.def_["borne_continuite"]["T"][di[a]["n"] == "canale_di"][0])      # the inputs come from above
                    fili[num].append(di[b]["info"]["label"])
                    y.add((di[a]["n"], di[b]["y"]))
        cerca = lambda t: [c["ad"] for m in M for x in m["gruppi"] if x["tipo"] == t for c in x["canali"]]
        xi, xq = q.REGOLE["plc_terminazione_ingressi"], q.REGOLE["plc_terminazione_uscite"]
        vuole = dict({k: [xi] for k in cerca("DI")}, **{k: [xq] for k in cerca("DO")})
        vuole[can[2]["ad"]] = ["X7"]
        rimandi = [can[5]["ad"], M[1]["gruppi"][0]["canali"][6]["ad"]]
        for k in [can[3]["ad"], can[4]["ad"]] + rimandi:
            del vuole[k]
        frecce = [(di[c[2]]["n"], c[4]) for p in P.pag for di in [{e["u"]: e for e in p["e"]}] for c in p["c"] if c[4] in rimandi]
        self.assertEqual(frecce, [(g.ARRIVA, rimandi[0]), (g.PARTE, rimandi[1])])
        self.assertFalse([e for p in P.pag for e in p["e"] if e["info"].get("label") == "KA7"])
        self.assertEqual((dict(fili), len(y)), (vuole, 2))
        # emptied: only the block, no wire
        numeri = [c[4] for p in P.pag for c in p["c"]]
        self.assertEqual((numeri.count(can[4]["ad"]), numeri.count(can[3]["ad"])), (0, 1))
        self.assertFalse([t for p in P.pag for t in p["i"] if t[3] == "?"])

    def test_uscita_a_rele(self):
        """RELAY: coil of an interface relay between output and negative; its contacts stay linked when the pages are made again."""
        mod, f = g.dati("moduli_plc"), Path(self.tmp.name) / "rele.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        M = [g.nuovo([], "A21", "6ES7132-6BH01-0BA0", mod, q.REGOLE)]
        M[0]["gruppi"][0]["partenza"] = "Q30.0"
        for i, c in enumerate(M[0]["gruppi"][0]["canali"]):
            c["ad"] = "Q%d.%d" % (30 + i // 8, i % 8)
        c = M[0]["gruppi"][0]["canali"][2]
        c.update(des="CONSENSO ROBOT", campo="KA30", mors="Relè")
        M[0]["gruppi"][0]["canali"][5]["mors"] = "RELAY"        # without label: KA + number of the output
        self.assertEqual(M, q.plc_leggi(q.plc_testo(M)))
        for stabile in (True, False):
            q.ripristina(f, "riparti")
            a, _ = self._inserisci(f, M, stabile)
            x = q.Controllo(a)
            bob, = [s for s in x.simboli.values() if s.sigla == "KA30"]
            fili = sorted(q.num(w[1]) for k in (0, 1) for w in x.fili_di[(bob.uuid, k)])
            self.assertEqual((bob.tipo, bob.sottotipo, fili), ("master", "coil", sorted([c["ad"], q.REGOLE["plc_comune_uscite"]])))
            self.assertEqual([s.tipo for s in x.simboli.values() if s.sigla == "KA30.5"], ["master"])
            # a contact of the diagram is linked to it by hand in QElectroTech
            t = ET.parse(a)
            el = {e.get("uuid"): e for e in t.getroot().iter("element") if e.get("uuid")}
            con = next(s for s in x.simboli.values() if s.tipo == "slave" and s.link and not s.e_plc)
            for u in con.link:
                for k in list(el[u].find("links_uuids")):
                    if k.get("uuid") == con.uuid:
                        el[u].find("links_uuids").remove(k)
            for uno, altro in ((con.uuid, bob.uuid), (bob.uuid, con.uuid)):
                lk = el[uno].find("links_uuids")
                for k in list(lk):
                    lk.remove(k)
                ET.SubElement(lk, "link_uuid", uuid=altro)
            t.write(a, encoding="utf-8")
            M[0]["gruppi"][0]["canali"][3]["des"] = "NUOVA %s" % stabile
            b, r = self._inserisci(a, M, stabile)
            self.assertFalse([v for v in r["avvisi"] if "Non inseriti" in v])
            x = q.Controllo(b)
            bob, = [s for s in x.simboli.values() if s.sigla == "KA30"]
            self.assertEqual((bob.link, x.simboli[con.uuid].link, len(x.fili_di[(bob.uuid, 0)])), ([con.uuid], [bob.uuid], 1))
            self.assertIn(("NUOVA %s" % stabile).encode(), b.read_bytes())
            # new label in the table: the coil takes it and the contacts stay linked
            N = json.loads(json.dumps(M))
            N[0]["gruppi"][0]["canali"][2]["campo"] = "KA31"
            b, r = self._inserisci(b, N, stabile)
            x = q.Controllo(b)
            bob, = [s for s in x.simboli.values() if s.sigla == "KA31"]
            self.assertEqual((bob.link, x.simboli[con.uuid].link), ([con.uuid], [bob.uuid]))
            # the relay is no longer in the table: its page stays as it is and the program says what to do
            N[0]["gruppi"][0]["canali"][2].update(campo="", mors="X")
            b, r = self._inserisci(b, N, stabile)
            self.assertIn("Q30.2 pag. ", r["avvisi"][0])
            self.assertIn("terminazione X", r["avvisi"][0])
            self.assertIn("KA31", {s.sigla for s in q.Controllo(b).simboli.values()})
        N[0] = g.nuovo([], "A1", "6ES7131-6BH01-0BA0", mod, q.REGOLE)
        N[0]["gruppi"][0]["canali"][0]["mors"] = "RELAY"
        self.assertIn("solo per le uscite", g.verifica(N, mod, q.REGOLE)[0])

    def test_indirizzi_a_regola(self):
        """Table indirizzi_plc: empty = usual addresses; with rows, channel and two digits, continuous, words, words after the digital ones."""
        mod = g.dati("moduli_plc")
        self.assertEqual(q.tabella("indirizzi_plc", True), [])
        col = q.SCHEMI["indirizzi_plc"][1].split(";")
        regole = [dict(zip(col, x.split(";"))) for x in (
            "CP1W-ADB21* CP1W-DAB21*;;AI;AI30;parola;10;", "CP1W-ADB21* CP1W-DAB21*;;AO;AQ35;parola;10;", "CP*;;DI;I000;canale;;", "CP*;;DO;Q2000;canale;;",
            "NX1P2*;;DI;I000;continuo;;", "NX-*;CP*;DI;I5000;canale;;", "NX-*;CP*;AI;DI+1;parola;;", "NX-*;;DI;I100;canale;;")]
        self.assertFalse(q.controlla_righe("indirizzi_plc", regole))
        self.assertTrue(q.controlla_righe("indirizzi_plc", [dict(regole[2], Primo="0.00")]))

        def prova(codici, r):
            """{part number: [(first, last)] of every group}, with the round trip of the table."""
            imp, M = dict(q.REGOLE, indirizzi_plc=r), []
            for k in codici:
                M.append(g.nuovo(M, "A%d" % (len(M) + 1), k, mod, imp))
            self.assertEqual(g.moduli(g.righe(M), mod, imp), M)
            return [(x["canali"][0]["ad"], x["canali"][-1]["ad"]) for m in M for x in m["gruppi"]]
        cp = ["CP2E-N30DT1-D", "CP1W-8ED", "CP1W-ADB21", "CP1W-DAB21V"]
        self.assertEqual(prova(cp, []), [("0.00", "1.05"), ("100.00", "101.03"), ("2.00", "2.07"), ("AI1", "AI2"), ("AQ1", "AQ2")])
        self.assertEqual(prova(cp, regole), [("I000", "I105"), ("Q2000", "Q2103"), ("I200", "I207"), ("AI30", "AI31"), ("AQ45", "AQ46")])
        nx = ["NX-ID5442", "NX-ID5442", "NX-AD4203"]
        self.assertEqual(prova(["NX1P2-1040DT1"] + nx[:2], regole)[0], ("I000", "I023"))
        self.assertEqual(prova(["NX1P2-1040DT1"] + nx[:2], regole)[2:], [("I100", "I115"), ("I200", "I215")])
        self.assertEqual(prova(cp[:1] + nx, regole)[2:], [("I5000", "I5015"), ("I5100", "I5115"), ("AI52", "AI59")])
        self.assertEqual(prova(["6ES7131-6BH01-0BA0"], regole), [("I0.0", "I1.7")])
        self.assertEqual(g.sigla_rele(dict(campo="", ad="Q2000")), "KA2000")

    def test_linee_fisse(self):
        """Digital pages always have the positive and the negative, every potential at the same height on every page, on the grid."""
        mod, M = g.dati("moduli_plc"), []
        for k in ("6ES7131-6BH01-0BA0", "6ES7131-6BH01-0BA0", "6ES7132-6BH01-0BA0", "6ES7135-6HD00-0BA1", "6ES7214-1AG40-0XB0"):
            M.append(g.nuovo(M, "A%d" % (len(M) + 1), k, mod, q.REGOLE))
        M[1]["gruppi"][0]["canali"][7]["com"] = "+2"
        P = g.genera(g.prepara(g.righe(M), mod, q.REGOLE), False)
        pos, neg = q.REGOLE["plc_positivo"], q.REGOLE["plc_negativo"]
        viste = {}
        for p in P.pag:
            di = {e["u"]: e for e in p["e"]}
            linee = {}
            for a, _, b, _, num, _ in p["c"]:
                for e in (di[a], di[b]):
                    if e["n"] in g.FRECCE and not e["giro"]:
                        linee.setdefault(num, set()).add(e["y"])
            for num, y in linee.items():
                viste.setdefault(num, set()).update(y)
            if "DIGITAL" in p["t"]:
                self.assertTrue({pos, neg} <= set(linee), p["t"])
                self.assertEqual("+2" in linee, p["t"] == "A2 DIGITAL INPUT I2.0 - I2.7", p["t"])
            if "ANALOG" in p["t"]:
                self.assertFalse(linee)
        self.assertEqual((viste[pos], viste[neg], viste["+2"]), ({100, 580}, {120, 600}, {80}))      # on top for the inputs, at the bottom for the outputs
        self.assertTrue(all(len(y) <= 2 and not any(k % 10 for k in y) for y in viste.values()), viste)
        self.assertEqual(len({min(y) for y in viste.values()}), len(viste))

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
            pag = next(d for d in ET.fromstring(out.read_bytes()).findall("diagram") if d.get("title").endswith("TM COUNT A, B, N, 24VDC, M"))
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
            self.assertTrue([e for e in c.esiti if "canali di riserva" in e[3]])        # wired to a free terminal
            self.assertFalse([e for e in c.esiti if "di riserva" in e[3] and "I0.0" in e[3]])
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
        self.assertTrue((Path(self.tmp.name) / "TOOLKIT_DATA/BACKUP/schema_plc.bak").exists())      # stesso file, quello di prima resta come .bak
        self.assertFalse((Path(self.tmp.name) / "schema_plc_2.qet").exists())
        self.assertEqual(q.plc_pagina(f)["moduli"], M)

    def _inserisci(self, f, M, stabile=True, doppi=False):
        orig = q.coppia(f)[0]
        prima = (orig if orig.exists() else q.attivo(f)).read_bytes()
        c = q.Controllo(q.attivo(f))
        c.esegui()
        r = q.plc("plc_inserisci", {"m": M, "stabile": stabile, "doppi": doppi}, f, c)
        self.assertEqual(orig.read_bytes(), prima)
        return f.parent / re.search(r"Aggiornato (.+?\.qet)", r["messaggio"]).group(1), r

    def test_moduli_gia_disegnati_a_mano(self):
        """The program asks before writing; then the modules are left out or inserted, and the pages made by hand stay the same."""
        f, M = Path(self.tmp.name) / "schema.qet", self._esempio()
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        prima = f.read_bytes()
        c = q.Controllo(f)
        c.esegui()
        for m, altri in ((M, True), ([x for x in M if x["sigla"] == "A1"], False)):
            self.assertEqual(q.plc("plc_inserisci", {"m": m, "stabile": True}, f, c), {"disegnati": ["A1 (pag. 4)"], "altri": altri})
        self.assertEqual(f.read_bytes(), prima)
        self.assertFalse((Path(self.tmp.name) / "TOOLKIT_DATA").exists())
        titoli = lambda x: [d.get("title") for d in ET.parse(x).getroot().findall("diagram")]
        fuori = lambda x: [ET.tostring(d).strip() for d in ET.parse(x).getroot().findall("diagram")][:5]
        a, r = self._inserisci(f, M, doppi=True)
        self.assertTrue(any(x.startswith("A1 ") for x in titoli(a)[5:]))
        self.assertEqual(fuori(a), fuori(q.coppia(f)[0]))
        self.assertIn("disegnati due volte", r["avvisi"][0])
        self.assertIn("A1 (pag. 4)", r["avvisi"][0])
        n = titoli(a)
        c = q.Controllo(q.attivo(f))        # the module now has its own pages: no more questions
        c.esegui()
        self.assertIn("messaggio", q.plc("plc_inserisci", {"m": M, "stabile": True}, f, c))
        self.assertEqual(titoli(a), n)

    def test_inserisci_pagine_plc(self):
        f, M = Path(self.tmp.name) / "schema.qet", self._esempio()
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        fuori = lambda x: [ET.tostring(d).strip() for d in ET.parse(x).getroot().findall("diagram")]
        for stabile in (True, False):
            q.ripristina(f, "riparti")
            a, r = self._inserisci(f, M, stabile)
            self.assertIn("A1 (pag. 4)", r["avvisi"][0])        # già disegnato a mano: non si ripete
            self.assertEqual(fuori(a)[:5], fuori(q.coppia(f)[0]))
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
        self.assertIn("A5 (pag.", r["messaggio"])
        # della pagina ritoccata cambiano solo i collegamenti delle frecce, che ora vanno alle pagine rifatte
        nudo = lambda x: re.sub(rb"<link_uuid [^>]*/>|<links_uuids ?/>|</?links_uuids>|<dynamic_elmt_text [^>]*8ec41ce2-36d6.*?</dynamic_elmt_text>", b"", x)
        self.assertIn(re.sub(rb' order="\d+"', b"", nudo(ET.tostring(d).strip())), [re.sub(rb' order="\d+"', b"", nudo(x)) for x in fuori(n)])
        self.assertEqual([d.get("title") for d in ET.parse(n).getroot().findall("diagram")][5:], titoli)      # stesso ordine
        c = q.Controllo(n)
        c.esegui()
        self.assertFalse([e for e in c.esiti if "non esiste più" in e[3]])

    def test_pagine_ritoccate(self):
        """A page touched by hand keeps its drawing and its place; texts, addresses and wire numbers follow the table."""
        mod, f = g.dati("moduli_plc"), Path(self.tmp.name) / "ritocchi.qet"
        titoli = lambda x: [d.get("title") for d in ET.parse(x).getroot().findall("diagram")]
        for stabile in (True, False):
            q.ripristina(f, "riparti")
            f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
            q.file_tabella_io(f).unlink(missing_ok=True)
            M = []
            for k in ("CP2E-N40DT1-D", "CP1W-8ED", "CJ1W-ID211", "CJ1W-OD212", "CJ1W-AD041-V1"):
                M.append(g.nuovo(M, "A%d" % (len(M) + 31), k, mod, q.REGOLE))
            can = lambda i, t: next(x for x in M[i]["gruppi"] if x["tipo"] == t)
            def indirizzi(i, t, primo):
                can(i, t)["partenza"] = primo
                M[:] = g.moduli(g.righe(M), mod, q.REGOLE)
            for i, t, primo in ((0, "DI", "20.00"), (0, "DO", "120.00"), (1, "DI", "30.00"), (2, "DI", "40.00"), (3, "DO", "50.00")):
                indirizzi(i, t, primo)
            can(2, "DI")["canali"][0].update(des="PULSANTE START", campo="SB41", mors="XA")
            can(2, "DI")["canali"][1].update(des="CONSENSO ROBOT", mors="RIMANDO")
            can(3, "DO")["canali"][0].update(des="POMPA", mors="RELAY")
            can(4, "AI")["canali"][0]["des"] = "SONDA"
            self.assertEqual(g.verifica(M, mod, q.REGOLE), [])
            a, _ = self._inserisci(f, M, stabile)
            ordine = titoli(a)
            # by hand: a symbol of the user with its wire on the first pages of A33 and A34, a text rewritten, and the page of A33 moved to the end
            t = ET.parse(a)
            root = t.getroot()
            pagine = {d.get("title").split()[0] + str(n): d for n, d in enumerate(root.findall("diagram")) if re.match("A3[34] DIG", d.get("title"))}
            mie = [next(d for k, d in pagine.items() if k.startswith(s)) for s in ("A33", "A34")]
            modello = next(e for e in root.iter("element") if "import/plc" not in (e.get("type") or "") and e.get("type") and len(e.findall("terminals/terminal")) == 2 and not e.findall("links_uuids/link_uuid"))
            mio = []
            for n, d in enumerate(mie):
                e = ET.fromstring(ET.tostring(modello))
                e.set("uuid", "{00000000-0000-4000-8000-00000000000%d}" % n)
                for k, x in enumerate(e.findall("terminals/terminal")):
                    x.set("id", str(90000 + n * 10 + k))
                d.find("elements").append(e)
                mio.append(e.get("uuid"))
            testo = next(i for i in mie[0].findall("inputs/input") if i.get("text") == "RISERVA")
            testo.set("text", "SCRITTO A MANO")
            root.remove(mie[0])
            root.insert(len(root.findall("diagram")) + list(root).index(root.find("diagram")), mie[0])
            for e in root.iter("elementInformation"):       # as QElectroTech saves it
                e.text = (e.text or "").strip()
            t.write(a, encoding="utf-8")
            forma = lambda c, u: sorted((s.tipo_file.split("/")[-1], s.x, s.y) for s in c.simboli.values() if s.pag is c.simboli[u].pag)
            prima = [forma(q.Controllo(a), u) for u in mio]
            # nothing changed in the table: only the order comes back
            a, r = self._inserisci(f, M, stabile)
            self.assertEqual(titoli(a), ordine)
            self.assertIn("A33 (pag. ", r["messaggio"])
            self.assertFalse([v for v in r["avvisi"] if "a mano nelle" in v])
            self.assertIn("SCRITTO A MANO", a.read_text(encoding="utf-8"))
            # new addresses, descriptions, terminal strip, component; the termination of 64.01 from arrow to terminal can only be drawn by hand
            indirizzi(2, "DI", "64.00")
            indirizzi(3, "DO", "164.00")
            can(2, "DI")["canali"][0].update(des="PULSANTE MARCIA NASTRO", campo="SB64", mors="XB")
            can(2, "DI")["canali"][1]["mors"] = "XB"
            can(2, "DI")["canali"][5].update(des="LIVELLO MINIMO")
            can(2, "DI")["canali"][6]["mors"] = "XC"
            a, r = self._inserisci(f, M, stabile)
            self.assertEqual([re.sub(r"A3[34] DIG.*", "", x) for x in titoli(a)], [re.sub(r"A3[34] DIG.*", "", x) for x in ordine])
            self.assertIn("A33 DIGITAL INPUT 64.00 - 64.07", titoli(a))
            c = q.Controllo(a)
            c.esegui()
            self.assertEqual([forma(c, u) for u in mio], prima)
            pag = c.simboli[mio[0]].pag
            fili = {q.num(x[1]) for x in c.fili if x[0] is pag}
            self.assertFalse([x for x in fili if x.startswith("40.")])
            self.assertTrue({"64.00", "64.01", "64.07"} <= fili)
            sigle = [s.sigla for s in c.simboli.values() if s.pag is pag]
            self.assertEqual((sigle.count("SB64"), sigle.count("SB41"), sigle.count("XB"), sigle.count("XA"), sigle.count("XC")), (1, 0, 2, 0, 1))
            testi = " ".join(q.testo_html(i.get("text")) for i in pag.xml.findall("inputs/input"))
            for x in ("PULSANTE MARCIA NASTRO", "LIVELLO MINIMO", "SCRITTO A MANO"):
                self.assertTrue(set(x.split()) <= set(testi.split()), (x, testi))
            self.assertNotIn("START", testi)
            self.assertIn("KA164.00", {s.sigla for s in c.simboli.values() if s.pag is c.simboli[mio[1]].pag})
            avviso = next(v for v in r["avvisi"] if "a mano nelle" in v)
            self.assertRegex(avviso, r"nelle pagine lasciate com'erano: 64\.01 pag\. \d+: terminazione XB\.$")
            # every channel once, in the summary with its real page; the supply lines are one chain, links always in both directions
            ind = [s.info.get("plc_address") or s.testi[0] for s in c.simboli.values() if q.pagine_plc.CANALE.search(s.tipo_file) and s.sigla in ("A31", "A32", "A33", "A34", "A35")]
            self.assertEqual(len(ind), len(set(ind)))
            self.assertEqual(sorted(ind), sorted(k["ad"] for m in M for b in m["gruppi"] for k in b["canali"]))
            for s in c.simboli.values():
                for u in s.link:
                    self.assertIn(s.uuid, c.simboli[u].link, (s.descr, s.pos))
            if stabile:
                rie = next(p for p in c.pagine if p.titolo.startswith("RIEPILOGO") and "A33" in p.titolo)
                riga = [i for i in rie.xml.findall("inputs/input") if i.get("text") == "64.03"]
                y = riga[0].get("y")
                self.assertIn(pag.folio, [i.get("text") for i in rie.xml.findall("inputs/input") if i.get("y") == y])
            else:
                m = next(s for s in c.simboli.values() if q.pagine_plc.MODULO.search(s.tipo_file) and s.sigla == "A33")
                self.assertEqual(len([u for u in m.link if c.simboli[u].pag.i in (pag.i, pag.i + 1)]), 16)
            pos = q.REGOLE["plc_positivo"]
            catena = [(s.pag.i, bool(s.link)) for s in c.simboli.values() if s.tipo == "next_report" and s.giri == 0 and any(q.num(x[1]) == pos for x in c.fili_di[(s.uuid, 0)])]
            self.assertGreaterEqual(sum(x[1] for x in catena), 7)
            self.assertLessEqual(sum(not x[1] for x in catena), 1)
            # done by hand once, or done again: nothing changes any more
            b, r = self._inserisci(f, M, stabile)
            self.assertEqual(titoli(b), [p.xml.get("title") for p in c.pagine])

    def test_disposizione_di_prima(self):
        """Pages drawn with the earlier layout are not drawn again: only their texts follow the table. Deleted by hand, they come back with the new one."""
        mod, f = g.dati("moduli_plc"), Path(self.tmp.name) / "prima.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        M = [g.nuovo([], "A31", "6ES7223-1PH32-0XB0", mod, q.REGOLE)]
        M[0]["gruppi"][0]["partenza"], M[0]["gruppi"][1]["partenza"] = "I20.0", "Q20.0"
        M = g.moduli(g.righe(M), mod, q.REGOLE)
        M[0]["gruppi"][0]["canali"][0].update(des="PULSANTE START", campo="SB31", mors="X")
        a, _ = self._inserisci(f, M)
        a.write_text(re.sub(r'(name="plc_disegno"[^>]*>)2\.', r"\1", a.read_text(encoding="utf-8")), encoding="utf-8")     # as the earlier versions wrote it
        disegno = lambda x: {d.get("title"): sorted((e.get("uuid"), e.get("x"), e.get("y")) for e in d.iter("element")) for d in ET.parse(x).getroot().findall("diagram") if d.get("title").startswith("A31 ")}
        prima = disegno(a)
        self.assertEqual(len(prima), 3)           # supply, inputs, outputs
        M[0]["gruppi"][0]["canali"][0].update(des="PULSANTE MARCIA", campo="SB32")
        M.append(g.nuovo(M, "A32", "CP1W-8ED", mod, q.REGOLE))
        a, r = self._inserisci(f, M)
        self.assertEqual(disegno(a), prima)
        self.assertIn("aggiornate solo nei testi (A31)", r["messaggio"])
        self.assertNotIn("ritoccate", r["messaggio"])
        c = q.Controllo(a)
        self.assertIn("SB32", {s.sigla for s in c.simboli.values()})
        self.assertNotIn("SB31", {s.sigla for s in c.simboli.values()})
        t = ET.parse(a)
        for d in t.getroot().findall("diagram"):
            if d.get("title") in prima:
                t.getroot().remove(d)
        t.write(a, encoding="utf-8")
        a, r = self._inserisci(f, M)
        self.assertEqual(set(disegno(a)), set(prima))
        self.assertNotIn("disposizione di prima", r["messaggio"])

    def test_ingressi_e_uscite_separati(self):
        """No page with inputs and outputs; the channels of one byte stay together; supply and commons before the channels; every symbol on the grid and far enough from the next."""
        mod = g.dati("moduli_plc")
        for k in sorted({m["Codice"] for m in mod}):
            M = g.prepara(g.righe([g.nuovo([], "A1", k, mod, q.REGOLE)]), mod, q.REGOLE)
            attesi = sorted((a, b) for z in M["A1"].values() for a, b, _ in z["c"]["alim"])
            visti = []
            for p in g.genera(M, False).pag:
                can = [e for e in p["e"] if e["n"].startswith("canale_")]
                ali = [e for e in p["e"] if e["n"].startswith("alimentazione")]
                with self.subTest(codice=k, pagina=p["t"]):
                    self.assertLessEqual(len({e["n"][7:9] in ("di", "ai") for e in can}), 1)
                    self.assertLessEqual(len(can), 8)
                    x = sorted(e["x"] for e in can)
                    self.assertTrue(all(b - a >= 100 for a, b in zip(x, x[1:])))
                    self.assertTrue(not x or x[-1] <= 970)
                    if ali and can:
                        self.assertLessEqual(max(e["x"] for e in ali) + 60, x[0])
                    self.assertFalse([e for e in p["e"] if e["x"] % 10 or e["y"] % 10])
                    visti += [(e["val"][1], e["val"][0]) for e in ali]
            self.assertEqual(sorted(visti), attesi, k)

    def test_ritocchi_senza_simboli_nuovi(self):
        """A wire drawn, a symbol deleted or moved, a label, a number or a text rewritten: the page is kept as well."""
        mod, f = g.dati("moduli_plc"), Path(self.tmp.name) / "impronta.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        M = []
        for k, primo in zip(("CP1W-8ED", "CJ1W-OD212", "CP1W-8ED", "CP1W-8ED", "CP1W-8ED", "CP1W-8ED", "CP1W-8ED"), (30, 50, 31, 32, 33, 34, 35)):
            M.append(g.nuovo(M, "A%d" % (len(M) + 31), k, mod, q.REGOLE))
            M[-1]["gruppi"][0]["partenza"] = "%d.00" % primo
            M = g.moduli(g.righe(M), mod, q.REGOLE)
            M[-1]["gruppi"][0]["canali"][0].update(des="PROVA", campo="SB%d" % primo, mors="X")
        M[1]["gruppi"][0]["canali"][1]["mors"] = "RELAY"
        self.assertEqual(g.verifica(M, mod, q.REGOLE), [])
        for stabile in (True, False):
            q.ripristina(f, "riparti")
            a, _ = self._inserisci(f, M, stabile)
            c = q.Controllo(a)
            self.assertEqual(c.pagine_plc()[3], set())
            self.assertTrue(all(any(s.info.get("plc_disegno") for s in q.pagine_plc.portatori(c, i)) for i in c.pagine_plc()[2]))
            # as QElectroTech saves it: not a touch
            t = ET.parse(a)
            pag = {}
            for d in t.getroot().findall("diagram"):
                pag.setdefault(d.get("title").split()[0], d)
            for e in t.getroot().iter("elementInformation"):
                e.text = (e.text or "").strip()
            t.write(a, encoding="utf-8")
            self.assertEqual(q.Controllo(a).pagine_plc()[3], set())
            scelto = lambda d: next(e for e in d.iter("element") if any(i.get("name") == "label" and (i.text or "").startswith("SB") for i in e.iter("elementInformation")))
            fili = lambda d: d.find("conductors")
            # A31 a wire more, A33 a symbol deleted with its wires, A34 a symbol moved, A35 a label, A36 a wire number, A37 a free text
            w = ET.fromstring(ET.tostring(fili(pag["A31"])[0]))
            altro = next(x for x in fili(pag["A31"]) if x.get("num") != w.get("num"))
            for k in ("element2", "terminal2", "terminalname2"):
                if altro.get(k) is not None:
                    w.set(k, altro.get(k))
            fili(pag["A31"]).append(w)
            e = scelto(pag["A33"])
            pag["A33"].find("elements").remove(e)
            for x in [x for x in fili(pag["A33"]) if e.get("uuid") in (x.get("element1"), x.get("element2"))]:
                fili(pag["A33"]).remove(x)
            e = scelto(pag["A34"])
            e.set("x", str(int(float(e.get("x"))) + 10))
            next(i for i in scelto(pag["A35"]).iter("elementInformation") if i.get("name") == "label").text = "SB99"
            fili(pag["A36"])[0].set("num", "777")
            next(i for i in pag["A37"].findall("inputs/input") if i.get("text") == "RISERVA").set("text", "MIO")
            t.write(a, encoding="utf-8")
            c = q.Controllo(a)
            c.esegui()
            toccate = {c.pagine[i].titolo.split()[0] for i in c.pagine_plc()[3]}
            self.assertEqual(toccate, {"A31", "A33", "A34", "A35", "A36", "A37"})
            conta = lambda c: {p.titolo.split()[0]: (sum(s.pag is p for s in c.simboli.values()), sum(x[0] is p for x in c.fili)) for p in c.pagine if re.match("A3[1-7] ", p.titolo)}
            prima = conta(c)
            a, r = self._inserisci(f, M, stabile)
            riga = next(x for x in r["messaggio"].split("Pagine ritoccate")[1:])
            self.assertEqual({x for x in re.findall(r"A3\d", riga)}, toccate)
            c = q.Controllo(a)
            c.esegui()
            self.assertEqual(conta(c), prima)
            self.assertIn("MIO", a.read_text(encoding="utf-8"))
            # still kept at the next insertion
            b, r = self._inserisci(f, M, stabile)
            c = q.Controllo(b)
            c.esegui()
            self.assertEqual(conta(c), prima)

    def test_numeri_ripetuti(self):
        """Repeated wire numbers are hidden, except at arrows and terminals; those shown again by the user stay."""
        P = g.Prog(False)
        P.freccia(g.ARRIVA), P.freccia(g.PARTE)
        P.defi("scatola", "Scatola", "simple", [], (-10, -10, 20, 20), [(0, 0, "e", "1")], "", [])
        P.defi("mors", "Morsetto", "terminal", [], (-10, -10, 20, 20), [(0, -10, "n", "1"), (0, 10, "s", "2")], "", [])
        for campo in (["+1"] * 4, ["11", "12", "13", "14"]):        # arrow and a row of four bridged terminals: same number, or another one towards the field
            p = P.pagina("MORSETTI")
            prima, k = P.metti(p, g.ARRIVA, 50, 100), 0
            for i, n in enumerate(campo):
                m = P.metti(p, "mors", 150 + 40 * i, 110)
                P.filo(p, prima, k, m, 0, "+1")
                P.filo(p, m, 1, P.metti(p, "scatola", 150 + 40 * i, 200), 0, n)
                prima, k = m, 0
        p = P.pagina("COMPONENTI")
        s = [P.metti(p, "scatola", x, 100) for x in (100, 150, 350, 400, 450)]
        for a, b in zip(s, s[1:]):
            P.filo(p, a, 0, b, 0, "0V")
        P.filo(p, P.metti(p, "scatola", 100, 300), 0, P.metti(p, "scatola", 200, 300), 0, "0V")     # on its own: not touched
        f = Path(self.tmp.name) / "numeri.qet"
        f.write_text(P.xml(), encoding="utf-8")

        def visti(file):
            c = q.Controllo(file)
            v = collections.defaultdict(list)
            for w in c.fili:
                if w[4].get("displaytext") != "0":
                    v[w[0].i].append((q.num(w[1]), "/".join(sorted(c.simboli[e[0]].tipo[:5] for e in w[2:4])), min(c.simboli[e[0]].x for e in w[2:4])))
            return {k: sorted(x) for k, x in v.items()}
        fai = lambda scrivi, **x: q.numeri_in_ordine(q.Controllo(q.attivo(f)), f, x, scrivi)
        self.assertEqual([len(x) for x in visti(f).values()], [8, 8, 5])
        r = fai(False)
        self.assertEqual([(x["pagina"], x["numero"], x["nascondi"], x["mostra"]) for x in r["righe"] if x["nascondi"]], [("1", "+1", 3, 0), ("3", "0V", 3, 0)])
        self.assertEqual(fai(False, pagine="3")["nascosti"], 3)
        self.assertEqual(fai(False, numeri="+*", pagine="1")["nascosti"], 3)
        fai(True)
        a = q.attivo(f)
        v = visti(a)
        # page 1: the arrow (which also serves the common side) and the four free sides
        self.assertEqual([x[1] for x in v[0]].count("simpl/termi"), 4)
        self.assertEqual([x[1] for x in v[0]].count("previ/termi"), 1)
        # page 2: the number changes at the terminals, so all of them stay
        self.assertEqual(len(v[1]), 8)
        c = q.Controllo(a)
        for s in c.simboli.values():
            if s.tipo == "terminal" and s.pag.i == 1:
                for k in (0, 1):
                    self.assertTrue([w for w in c.fili_di[(s.uuid, k)] if w[4].get("displaytext") != "0"], (s.pos, k))
        self.assertEqual(v[2], [("0V", "simpl/simpl", 100.0), ("0V", "simpl/simpl", 150.0)])
        self.assertEqual(sorted(w[1] for w in c.fili), sorted(w[1] for w in q.Controllo(f).fili))
        self.assertEqual(fai(False)["nascosti"], 0)
        # one shown again in QElectroTech stays visible; after "Undo" they can all be hidden again
        t = ET.parse(a)
        w = next(w for w in t.getroot().findall("diagram")[2].iter("conductor") if w.get("displaytext") == "0")
        w.set("displaytext", "1")
        t.write(a, encoding="utf-8")
        r = fai(False)
        self.assertEqual((r["nascosti"], r["tenuti"]), (0, 1))
        q.ripristina(f, "riparti")
        self.assertEqual((fai(False)["nascosti"], fai(False)["tenuti"]), (6, 0))
        with self.assertRaisesRegex(ValueError, "la pagina 9"):
            fai(False, pagine="9")

    def test_collega_rimandi(self):
        """Free page arrows with the same wire number are paired from the first page to the last; links already made stay."""
        P = g.Prog(False)
        P.freccia(g.ARRIVA), P.freccia(g.PARTE)
        P.defi("scatola", "Scatola", "simple", [], (-10, -10, 20, 20), [(0, 0, "e", "1")], "", [])
        # page: incoming wires, outgoing wires
        schema = ((["7"], ["24", "PE", "5"]), (["24"], ["24"]), (["24", "PE"], ["24"]), (["24", "24"], ["7", "8"]), ([], ["", "9"]))
        for k, (entra, esce) in enumerate(schema):
            p = P.pagina("PAGINA %d" % (k + 1))
            for y, (freccia, x, n) in enumerate([(g.ARRIVA, 50, n) for n in entra] + [(g.PARTE, 500, n) for n in esce]):
                y = 100 + 40 * y
                P.filo(p, P.metti(p, "scatola", 250, y), 0, P.metti(p, freccia, x, y), 0, n)
        f = Path(self.tmp.name) / "rimandi.qet"
        f.write_text(P.xml(), encoding="utf-8")
        c = q.Controllo(f)
        c.esegui()
        num = lambda c, s: q.num(c.fili_di[(s.uuid, 0)][0][1])
        v = [p for p in c.proposte if p["gruppo"] == "Rimandi di pagina"]
        coppie = [(num(c, a), a.pag.i + 1, b.pag.i + 1, bool(d)) for a, b, d in c.coppie_rimandi()]
        self.assertEqual(sorted(coppie), [("24", 1, 2, True), ("24", 2, 3, True), ("24", 3, 4, True), ("7", 4, 1, True), ("PE", 1, 3, False)])
        self.assertEqual(len(v), 5)
        self.assertIn("readonly", q.rapporto(c, "x", "g"))
        # one pair at a time or all together: only the links change
        messaggio = q.applica(c, f, {"scelte": {str(v[0]["id"]): v[0]["dopo"]}})
        self.assertIn("1 correzione", messaggio)
        a = q.attivo(f)
        d = q.Controllo(a)
        d.esegui()
        x, y = v[0]["modifiche"]
        self.assertEqual((d.simboli[x].link, d.simboli[y].link), ([y], [x]))
        self.assertEqual(len(d.coppie_rimandi()), 4)
        q.applica(d, f, {"scelte": {str(p["id"]): p["dopo"] for p in d.proposte if p["gruppo"] == "Rimandi di pagina"}})
        z = q.Controllo(a)
        z.esegui()
        self.assertEqual(z.simboli[x].link, [y])
        self.assertEqual(z.coppie_rimandi(), [])
        self.assertEqual(sorted(num(z, s) for s in z.simboli.values() if s.tipo.endswith("_report") and not s.link), ["", "24", "5", "8", "9"])
        senza = lambda f: re.sub(r"<links_uuids ?/>|<links_uuids>.*?</links_uuids>|<text>[^<]*</text>|<text ?/>| x=\"[^\"]*\"|\s+", "", f.read_text(encoding="utf-8"))
        self.assertEqual(senza(a), senza(f))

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
            self.assertEqual(len(c.pagine), 13)         # la mia, l'elenco codici, due riepiloghi, alimentazione, quattro di ingressi, comuni e due di uscite della CPU, una dell'espansione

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
        ritocca(ordina=True, **{a: ("Descrizione", "Pulsante  marcia"), b: ("Terminazione", "=X9")})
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
        # casella Terminazione svuotata in Excel: resta vuota
        dig = next(c for c in g.nuovo([], "A98", "6ES7131-6BH01-0BA0", g.dati("moduli_plc"), dict(q.REGOLE, plc_terminazione_ingressi="X"))["gruppi"][0]["canali"])
        self.assertEqual(dig["mors"], "X")
        canale(N, b)["mors"] = "X"
        fai("plc_excel", N, forza=True)
        ritocca(**{b: ("Terminazione", "")})
        self.assertEqual(canale(fai("plc_excel_leggi", N)["moduli"], b)["mors"], "")
        # una colonna grigia mischiata ferma tutto; negli analogici si scrive solo la descrizione
        ritocca(**{a: ("Modulo", "ALTRO")})
        with self.assertRaisesRegex(ValueError, "Espandi selezione"):
            fai("plc_excel_leggi", N)
        an = next(c["ad"] for m in M for z in m["gruppi"] if z["tipo"][0] == "A" for c in z["canali"])
        fai("plc_excel", N, forza=True)
        ritocca(**{an: ("Terminazione", "X1")})
        with self.assertRaisesRegex(ValueError, "Terminazione: su questa riga"):
            fai("plc_excel_leggi", N)

    def test_originale_spostato(self):
        """The original is moved away and the work goes on from the copy: the PLC table and the other files are still found."""
        f = Path(self.tmp.name) / "lavoro.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        f.with_name("lavoro_lavoro.json").write_text("{}")
        M = self._esempio()
        a, _ = self._inserisci(f, M)
        self.assertEqual((a.name, q.plc_pagina(a)["moduli"]), ("lavoro_controllo.qet", M))
        f.rename(f.with_name("vecchio.txt"))
        self.assertEqual(q.plc_pagina(a)["moduli"], M)
        b, r = self._inserisci(a, M)
        self.assertEqual((b.name, q.plc_pagina(b)["moduli"]), ("lavoro_controllo_controllo.qet", M))
        self.assertEqual({q.accanto(x, "_lavoro.json").name for x in (f, a, b)}, {"lavoro_lavoro.json"})
        self.assertEqual(q.file_excel(b)[0].name, "lavoro_parametri.xlsx")

    def test_rinomina_vecchia_disposizione(self):
        """The diagram and all the files of the job change name together, or none does; the others are not touched."""
        d = Path(self.tmp.name) / "rin"
        d.mkdir()
        f, M = d / "Rev. 0.qet", self._esempio()
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        (d / "Rev. 0_lavoro.json").write_text("x")
        self._inserisci(f, M)
        q.plc("plc_excel", {"m": M, "apri": False}, f)
        (d / "Rev. 0_controllo-backups").mkdir()
        (d / "Rev. 0_controllo-backups" / "Rev. 0_controllo 2026-12-26.qet").write_text("x")
        for n in ("Rev. 0.pdf", "Rev. 01.qet", "Rev. 0_note.txt", "Rev. 0_lavoro.json", "Rev. 0_controllo_controllo.html"):
            (d / n).write_text("x")
        prima = {str(p.relative_to(d)) for p in d.rglob("*")}
        for n in ("", " ", "a/b", "a:b", ".x", "x.", "x_controllo", "Rev. 0", "Rev. 0.qet"):
            with self.assertRaises(ValueError):
                q.rinomina(f, n)
        (d / "Occupato_tabella_io.csv").write_text("x")
        with self.assertRaisesRegex(ValueError, "esiste già"):
            q.rinomina(f, "Occupato")
        (d / "Occupato_tabella_io.csv").unlink()
        vero, conta = Path.rename, []

        def guasto(a, b):
            conta.append(1)
            if len(conta) == 4:
                raise PermissionError
            return vero(a, b)
        with unittest.mock.patch.object(Path, "rename", guasto), self.assertRaisesRegex(ValueError, "Non ho cambiato nulla"):
            q.rinomina(f, "Rev. 1")
        self.assertEqual({str(p.relative_to(d)) for p in d.rglob("*")}, prima)
        g_, n = q.rinomina(f, " Rev. 1.qet ")
        self.assertEqual(g_.name, "Rev. 1.qet")
        dopo = {str(p.relative_to(d)) for p in d.rglob("*")}
        fermi = {"Rev. 0.pdf", "Rev. 01.qet", "Rev. 0_note.txt"}
        self.assertEqual(dopo, {x if x in fermi else x.replace("Rev. 0", "Rev. 1") for x in prima})
        self.assertEqual(q.attivo(g_).name, "Rev. 1_controllo.qet")
        self.assertEqual(q.plc_pagina(g_)["moduli"], M)
        self.assertEqual(q.plc("plc_excel_leggi", {"m": M}, g_)["quanti"], 0)
        self.assertEqual(q.rinomina(q.attivo(g_), "Terzo")[0].name, "Terzo_controllo.qet")      # also starting from the copy

    def test_excel_indirizzi_plc(self):
        """The start address of a group changed in Excel: the other channels follow; wrong addresses change nothing."""
        mod, f = g.dati("moduli_plc"), Path(self.tmp.name) / "indirizzi.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        M = []
        for k, primo in (("CP1W-8ED", "40.00"), ("CP1W-8ED", "41.00"), ("6ES7131-6BH01-0BA0", "I0.0"), ("CJ1W-AD041-V1", None)):
            M.append(g.nuovo(M, "A%d" % (len(M) + 1), k, mod, q.REGOLE))
            if primo:
                M[-1]["gruppi"][0]["partenza"] = primo
            M = g.moduli(g.righe(M), mod, q.REGOLE)
        M[0]["gruppi"][0]["canali"][1]["des"] = "PROVA"
        fai = lambda cosa, M, **x: q.plc(cosa, dict(x, m=json.loads(json.dumps(M)), apri=False), f)
        ad = lambda M, i: [c["ad"] for c in M[i]["gruppi"][0]["canali"]]
        fx, fj = q.file_excel_plc(f)

        def scrivi(**cambi):
            """cambi: old address = new one"""
            segno, fogli = tabella_excel.leggi_xlsx(fx.read_bytes())
            testa, righe = fogli["PLC"]
            i, vero = testa.index("Indirizzo"), tabella_excel.fogli_plc(M)[0]
            voci = {r[0]: (([cambi.get(v, v) if k == i else v for k, v in enumerate(r)] + [""] * (len(testa) - len(r)))[1:], "", "", None, ()) for _, r in reversed(righe)}
            fx.write_bytes(tabella_excel.scrivi_xlsx([("PLC", vero[1], voci)], segno))
        fai("plc_excel", M)
        pag = zipfile.ZipFile(fx).read("xl/worksheets/sheet1.xml").decode("utf-8")
        ET.fromstring(pag)
        self.assertEqual(int(re.search(r'dataValidations count="(\d+)"', pag).group(1)), pag.count("<dataValidation "))
        self.assertRegex(pag, r'<c r="E2" s="1"')
        self.assertRegex(pag, r'<c r="E3" s="4"')
        # rows in reverse order; the number 64 as Excel leaves it, and a row further down already filled in
        scrivi(**{"40.00": "64", "40.01": "64.01", "I0.0": "i10,0"})
        self.assertIn("chiedi", fai("plc_excel", M))
        r = fai("plc_excel_leggi", M)
        self.assertEqual(sorted(x["cosa"] for x in r["righe"]), ["Indirizzo: da 40.00 a 64.00", "Indirizzo: da I0.0 a I10.0"])
        N = r["moduli"]
        self.assertEqual((ad(N, 0), ad(N, 1)[0], ad(N, 2)[8]), (["64.%02d" % k for k in range(8)], "41.00", "I11.0"))
        self.assertEqual((N[0]["gruppi"][0]["partenza"], N[0]["gruppi"][0]["canali"][1]["des"]), ("64.00", "PROVA"))
        self.assertEqual(q.plc("plc_controlla", {"m": N}, f)["moduli"], N)
        # read again: nothing more; an address changed on screen afterwards wins, also after saving
        self.assertEqual(fai("plc_excel_leggi", N, base=r["base"])["quanti"], 0)
        N[0]["gruppi"][0]["partenza"] = "70.00"
        N = q.plc("plc_controlla", {"m": N}, f)["moduli"]
        fai("plc_salva", N, base=r["base"])
        r = fai("plc_excel_leggi", N)
        self.assertEqual((r["quanti"], ad(r["moduli"], 0)[0]), (0, "70.00"))
        for cambi, errore in (({"40.00": "41.00"}, "già usato"), ({"40.03": "64.03"}, "solo sul primo canale"), ({"40.00": "64.5"}, "come quello di prima"), ({"40.00": ""}, "come quello di prima"),
                              ({"I0.0": "64.0"}, "come quello di prima"), ({"I0.0": "I64"}, "come quello di prima")):
            fai("plc_excel", M, forza=True)
            scrivi(**cambi)
            with self.assertRaisesRegex(ValueError, errore):
                fai("plc_excel_leggi", M)
        # two modules that swap their addresses
        fai("plc_excel", M, forza=True)
        scrivi(**{"40.00": "41.00", "41.00": "40.00"})
        r = fai("plc_excel_leggi", M)
        self.assertEqual((ad(r["moduli"], 0)[7], ad(r["moduli"], 1)[7]), ("41.07", "40.07"))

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
            c, al = m["Codice"], [z.split(":") for z in (m["Alimentazioni"] + " " + m["Comuni"]).split()]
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
        self.assertEqual(*(len(ET.parse(x).getroot().findall("diagram")) for x in (q.coppia(f)[0], a)))

    def test_testi_in_blocco(self):
        f = Path(self.tmp.name) / "schema.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        c = q.Controllo(f)
        prima, n = f.read_bytes(), blocco.riassunto(c)

        def scrivi(*regole):
            q.ripristina(f, "riparti")
            r = q.modifica_parametri(c, f, list(regole), True)
            self.assertEqual(q.coppia(f)[0].read_bytes(), prima)
            return f.parent / re.search(r"Aggiornato (.+?\.qet)", r["messaggio"]).group(1), r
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
        f = f.with_name("liberi.qet")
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

    def test_numeri_fuori_posto(self):
        """Numbers written on top of one another go beside their own wire, near the terminal or the arrow; the others do not move; wires and numbers do not change."""
        P = g.Prog(False)
        P.freccia(g.ARRIVA)
        P.defi("scatola", "Scatola", "simple", [], (-10, -10, 20, 20), [(0, 0, "e", "1")], "", [])
        P.defi("mors", "Morsetto", "terminal", [], (-10, -10, 20, 20), [(0, -10, "n", "1"), (0, 10, "s", "2")], "", [])
        P.defi("sopra", "Sopra", "simple", [], (-10, -10, 20, 20), [(0, 0, "s", "1")], "", [])
        P.defi("sotto", "Sotto", "simple", [], (-10, -10, 20, 20), [(0, 0, "n", "1")], "", [])
        p = P.pagina("USCITE")
        for x in (200, 400):
            a, m, b = P.metti(p, "sopra", x, 180), P.metti(p, "mors", x, 300), P.metti(p, "sotto", x, 420)
            P.filo(p, a, 0, m, 0, "Q%d" % x)
            P.filo(p, m, 1, b, 0, "Q%d" % x)
        P.filo(p, P.metti(p, "scatola", 600, 100), 0, P.metti(p, "scatola", 700, 100), 0, "SOLO")
        P.filo(p, P.metti(p, g.ARRIVA, 50, 500), 0, P.metti(p, "scatola", 300, 500), 0, "-")
        f = Path(self.tmp.name) / "posto.qet"
        t = P.xml()
        for n, xy in (("Q200", 'userx="200" usery="250" rotation="270"'), ("SOLO", 'userx="640" usery="100" rotation="0"'), ("-", 'userx="700" usery="300" rotation="270"')):
            self.assertIn('num="%s"' % n, t)
            t = t.replace('num="%s"' % n, 'num="%s" %s' % (n, xy))
        f.write_text(t, encoding="utf-8")
        c = q.Controllo(f)
        r = q.numeri_in_ordine(c, f, {}, False)
        self.assertEqual([(x["numero"], x["sposta"]) for x in r["righe"]], [("-", 1), ("Q200", 1)] if r["righe"][0]["numero"] == "-" else [("Q200", 1), ("-", 1)])
        self.assertEqual(q.numeri_in_ordine(c, f, {"numeri": "Q*"}, False)["spostati"], 1)
        prima = [dict(e.attrib) for e in c.root.iter("conductor")]
        q.numeri_in_ordine(c, f, {}, True)
        d = q.Controllo(f)
        dopo = [dict(e.attrib) for e in d.root.iter("conductor")]
        diversi = [(b["num"], float(b["userx"]), float(b["usery"]), b["rotation"]) for a, b in zip(prima, dopo) if a != b]
        self.assertEqual([x[0] for x in diversi], ["Q200", "-"])
        _, x, y, giro = diversi[0]       # the wire below the terminal: vertical text, between the terminal and the symbol
        self.assertEqual(giro, "270")
        self.assertTrue(180 < x <= 200, x)               # touching the wire, on the side chosen by its alignment
        self.assertTrue(310 < y - 20 and y < 420, y)
        _, x, y, giro = diversi[1]       # a "-" is never turned, and goes near the arrow
        self.assertEqual(giro, "0")
        self.assertTrue(50 <= x < 90 and 470 < y < 510, (x, y))
        for a, b in zip(prima, dopo):
            self.assertEqual({k: v for k, v in a.items() if k not in ("userx", "usery", "rotation")}, {k: v for k, v in b.items() if k not in ("userx", "usery", "rotation")})
        self.assertEqual(q.numeri_in_ordine(d, f, {}, False)["spostati"], 0)
        with self.assertRaises(ValueError):
            q.numeri_in_ordine(d, f, {}, True)

    def test_numero_rimesso_visibile(self):
        """If the wire that showed the number is deleted, another one shows it; a number the user hides again stays hidden."""
        P = g.Prog(False)
        P.defi("scatola", "Scatola", "simple", [], (-10, -10, 20, 20), [(0, 0, "e", "1")], "", [])
        p = P.pagina("COMPONENTI")
        s = [P.metti(p, "scatola", x, 100) for x in (100, 200, 450, 550)]
        for a, b in zip(s, s[1:]):
            P.filo(p, a, 0, b, 0, "0V")
        f = Path(self.tmp.name) / "rimesso.qet"
        f.write_text(P.xml(), encoding="utf-8")

        def fai(scrivi):
            r = q.numeri_in_ordine(q.Controllo(f), f, {}, scrivi)
            return r["nascosti"], r["mostrati"], r["tolti"]

        def cambia(cosa):
            t = ET.parse(f)
            for d in t.getroot().iter("conductors"):
                for w in list(d):
                    if d.tag == "conductors" and w.get("displaytext") == "1":
                        d.remove(w) if cosa == "cancella" else w.set("displaytext", "0")
            t.write(f, encoding="utf-8")
        self.assertEqual(fai(True), (2, 0, 0))
        cambia("cancella")
        self.assertEqual(fai(True), (0, 2, 0))          # the two wires left are no longer joined: one number each
        self.assertEqual(fai(False), (0, 0, 0))
        q.ripristina(f, "annulla")
        self.assertEqual(fai(False), (0, 2, 0))         # hidden by "Undo", not by the user
        fai(True)
        cambia("nascondi")
        self.assertEqual(fai(False), (0, 0, 2))

    def test_numeri_attraversati(self):
        """A number crossed by another wire moves along its own; if several automatic wires share a line, the numbers go near their ends."""
        P = g.Prog(False)
        P.defi("giu", "Giu", "simple", [], (-10, -10, 20, 20), [(0, 0, "s", "1")], "", [])
        P.defi("su", "Su", "simple", [], (-10, -10, 20, 20), [(0, 0, "n", "1")], "", [])
        P.defi("est", "Est", "simple", [], (-10, -10, 20, 20), [(0, 0, "e", "1")], "", [])
        P.defi("ovest", "Ovest", "simple", [], (-10, -10, 20, 20), [(0, 0, "w", "1")], "", [])
        p = P.pagina("USCITE")
        P.filo(p, P.metti(p, "giu", 200, 100), 0, P.metti(p, "su", 200, 400), 0, "A1")
        P.filo(p, P.metti(p, "est", 100, 250), 0, P.metti(p, "ovest", 300, 250), 0, "_")
        for k in range(3):          # three wires that turn on the same row
            P.filo(p, P.metti(p, "giu", 500 + 100 * k, 100), 0, P.metti(p, "su", 960 - 60 * k, 400), 0, "C%d" % k)
        f = Path(self.tmp.name) / "attraversati.qet"
        f.write_text(P.xml(), encoding="utf-8")
        q.numeri_in_ordine(q.Controllo(f), f, {}, True)
        c = q.Controllo(f)
        v = {k[1]: k[4] for k in c.fili}
        y = float(v["A1"].get("usery"))
        self.assertTrue(y <= 252 or y - 20 >= 248, y)
        for k in range(3):
            y = float(v["C%d" % k].get("usery"))
            self.assertTrue(y < 200 or y > 300, y)
        self.assertEqual(q.numeri_in_ordine(c, f, {}, False)["spostati"], 0)

    def test_lato_dei_numeri(self):
        """The numbers go to the side asked for, if there is room; the side is also written for the wires still to be drawn."""
        P = g.Prog(False)
        P.defi("giu", "Giu", "simple", [], (-10, -10, 20, 20), [(0, 0, "s", "1")], "", [])
        P.defi("su", "Su", "simple", [], (-10, -10, 20, 20), [(0, 0, "n", "1")], "", [])
        P.defi("est", "Est", "simple", [], (-10, -10, 20, 20), [(0, 0, "e", "1")], "", [])
        P.defi("ovest", "Ovest", "simple", [], (-10, -10, 20, 20), [(0, 0, "w", "1")], "", [])
        p = P.pagina("USCITE")
        for x, n in ((200, "A1"), (400, "B1"), (416, "B2")):        # B2 has a wire close on its left
            P.filo(p, P.metti(p, "giu", x, 100), 0, P.metti(p, "su", x, 300), 0, n)
        P.filo(p, P.metti(p, "est", 500, 400), 0, P.metti(p, "ovest", 700, 400), 0, "C1")
        P.filo(p, P.metti(p, "est", 500, 500), 0, P.metti(p, "ovest", 700, 500), 0, "D1")
        f = Path(self.tmp.name) / "lato.qet"
        t = re.sub(r'(vertical-alignment)="\w+"', r'\1="AlignRight"', P.xml())
        t = re.sub(r'(horizontal-alignment)="\w+"', r'\1="AlignBottom"', t)
        t = t.replace("</newdiagrams>", '<conductors vertical-alignment="AlignRight" horizontal-alignment="AlignBottom"/></newdiagrams>')      # as in every project saved by QElectroTech
        f.write_text(t.replace('num="A1"', 'num="A1" userx="200" usery="210" rotation="270"').replace('num="D1"', 'num="D1" userx="590" usery="500" rotation="0"'), encoding="utf-8")
        x = {"verticali": "sinistra", "orizzontali": "sopra"}
        self.assertEqual(q.lato_progetto(q.Controllo(f)), ("destra", "sotto"))
        self.assertEqual(q.numeri_in_ordine(q.Controllo(f), f, {"numeri": "A*"}, False)["spostati"], 0)
        r = q.numeri_in_ordine(q.Controllo(f), f, x, False)
        self.assertEqual((r["spostati"], r["fili"], r["restano"], r["nuovi"]), (4, 5, 1, True))
        self.assertFalse(q.numeri_in_ordine(q.Controllo(f), f, dict(x, numeri="A*"), False)["nuovi"])
        q.numeri_in_ordine(q.Controllo(f), f, x, True)
        c = q.Controllo(f)
        self.assertEqual(q.lato_progetto(c), ("sinistra", "sopra"))                     # the page starts from the side set in the project
        c.esegui()
        pagina = q.rapporto(c, "x", "g")
        self.assertEqual(re.findall(r"<option value=(\w+) selected>", pagina[pagina.index("id=n_lv"):pagina.index("id=n_v>")]), ["sinistra", "sopra"])
        c.root.remove(c.root.find("newdiagrams"))
        self.assertEqual(q.lato_progetto(c), ("destra", "sotto"))
        c = q.Controllo(f)
        v = {k[1]: k[4] for k in c.fili}
        self.assertTrue(float(v["A1"].get("userx")) < 200 and v["A1"].get("usery") == "210")
        self.assertTrue(float(v["D1"].get("usery")) < 500 and v["D1"].get("userx") == "590")
        self.assertTrue(float(v["B1"].get("userx")) < 400)                              # it was crossed by the wire of B2
        self.assertIsNone(v["C1"].get("userx"))                                         # placed by QElectroTech, on the new side
        self.assertEqual(float(v["B2"].get("userx")), 416)                              # no room: it stays where it was
        for e in [*c.root.iter("conductor"), *c.root.iter("defaultconductor")]:
            self.assertEqual((e.get("vertical-alignment"), e.get("horizontal-alignment")), ("AlignLeft", "AlignTop"))
        r = q.numeri_in_ordine(c, f, x, False)
        self.assertEqual((r["spostati"], r["fili"], r["nuovi"]), (0, 0, False))

    def test_numeri_vicino_alle_frecce(self):
        """An arrow gets its number before a terminal whose other side shows the same one, not before a terminal where the number changes."""
        for sopra, freccia in (("-", True), ("77", False)):
            P = g.Prog(False)
            P.freccia(g.ARRIVA)
            P.defi("scatola", "Scatola", "simple", [], (-10, -10, 20, 20), [(0, 0, "e", "1")], "", [])
            P.defi("mors", "Morsetto", "terminal", [], (-10, -10, 20, 20), [(0, -10, "n", "1"), (0, 10, "s", "2")], "", [])
            p = P.pagina("USCITE")
            a = P.metti(p, g.ARRIVA, 50, 500)
            for x in (300, 500):
                m = P.metti(p, "mors", x, 300)
                P.filo(p, P.metti(p, "scatola", x, 240), 0, m, 0, sopra)
                P.filo(p, a, 0, m, 1, "-")
            f = Path(self.tmp.name) / ("frecce%d.qet" % freccia)
            f.write_text(P.xml(), encoding="utf-8")
            q.numeri_in_ordine(q.Controllo(f), f, {}, True)
            d = q.Controllo(f)
            vicini = [x for x in d.fili if x[1] == "-" and x[4].get("userx") and float(x[4].get("userx")) < 130 and 460 < float(x[4].get("usery")) < 520]
            self.assertEqual(len(vicini), int(freccia), sopra)
            self.assertEqual(q.numeri_in_ordine(d, f, {}, False)["spostati"], 0)

    def test_numero_su_freccia_corta(self):
        """A number standing on the short wire of an arrow lies down along it."""
        P = g.Prog(False)
        P.freccia(g.ARRIVA)
        P.defi("scatola", "Scatola", "terminal", [], (-10, -10, 20, 20), [(0, 0, "n", "1")], "", [])
        P.defi("sotto", "Sotto", "simple", [], (-10, -10, 20, 20), [(0, 0, "s", "1")], "", [])
        p = P.pagina("USCITE")
        a, s = P.metti(p, g.ARRIVA, 260, 300), P.metti(p, "sotto", 300, 100)
        P.filo(p, a, 0, s, 0, "24170")
        P.filo(p, s, 0, P.metti(p, "scatola", 300, 420), 0, "24170")
        f = Path(self.tmp.name) / "corta.qet"
        f.write_text(P.xml().replace('num="24170"', 'num="24170" userx="281" usery="296" rotation="270"', 1), encoding="utf-8")
        q.numeri_in_ordine(q.Controllo(f), f, {}, True)
        d = q.Controllo(f)
        self.assertEqual(d.fili[0][4].get("rotation"), "0")
        self.assertTrue(275 < float(d.fili[0][4].get("usery")) <= 300)          # above or below the wire, as set in QElectroTech
        self.assertEqual(q.numeri_in_ordine(d, f, {}, False)["spostati"], 0)

    def test_filtro_tutti(self):
        """"TUTTE" or "tutti" written in a filter is the same as leaving it empty; "all" only with the page in English."""
        f = Path(self.tmp.name) / "schema.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        c, prima = q.Controllo(f), lingua._attuale
        self.addCleanup(setattr, lingua, "_attuale", prima)
        lingua._attuale = "it"
        vuoto = q.numeri_in_ordine(c, f, {}, False)
        self.assertTrue(vuoto["nascosti"])
        self.assertEqual(q.numeri_in_ordine(c, f, {"pagine": "TUTTE", "numeri": " Tutti "}, False), vuoto)
        conta = lambda **x: q.modifica_parametri(c, f, [dict(tipo="componenti", par="location", val="QX", **x)], False)["quanti"]
        self.assertEqual(conta(pagine="tutte", sigle="TUTTE", simbolo="tutti"), conta())
        with self.assertRaisesRegex(ValueError, "la pagina all non c'è"):
            q.numeri_in_ordine(c, f, {"pagine": "all"}, False)
        lingua._attuale = "en"
        self.assertEqual(q.numeri_in_ordine(c, f, {"pagine": "ALL", "numeri": "all"}, False)["nascosti"], vuoto["nascosti"])

    def test_tipo_breve_plc(self):
        """Kind of module shown between its label and its part number."""
        v = {x["c"]: x["s"] for x in q.plc_pagina(Path(self.tmp.name) / "x.qet")["codici"]}
        attesi = {"6ES7510-1DJ01-0AB0": "CPU", "6ES7214-1AG40-0XB0": "CPU", "6ES7138-6AA00-0BA0": "TM COUNT", "6ES7131-6BH01-0BA0": "DI", "6ES7132-6BH01-0BA0": "DQ", "CJ1W-AD041-V1": "AI",
                  "CJ1W-DA041": "AQ", "CJ1W-MAD42": "AI/AQ", "CP1W-20EDT1": "DI/DQ", "6ES7193-6AR00-0AA0": "BUS ADAPTER", "NJ-PA3001": "ALIM", "NX-SL3300": "CPU", "CJ1W-IC101": ""}
        self.assertEqual({k: v[k] for k in attesi}, attesi)

    def test_correzione_anche_in_tabella_io(self):
        """A word corrected in the diagram stays corrected after the PLC pages are made again from the table."""
        f = Path(self.tmp.name) / "accenti.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        M = [q.plc("plc_nuovo", {"m": [], "sigla": "A77", "codice": "6ES7131-6BH01-0BA0"}, f)["modulo"]]
        M[0]["gruppi"][0]["partenza"] = "I64.0"
        M[0]["gruppi"][0]["canali"][0]["des"] = "MODALITA' DI PROVA"
        c = q.Controllo(f)
        c.esegui()
        q.plc("plc_inserisci", {"m": M}, f, c)

        def proposte():
            c = q.Controllo(f)
            c.esegui()
            return c, [p for p in c.proposte if p["prima"] == "MODALITA'"]
        c, v = proposte()
        self.assertEqual(len(v), 1)
        self.assertIn("tabella I/O della scheda PLC (descrizioni: 1)", q.applica(c, f, {"scelte": {str(v[0]["id"]): v[0]["dopo"]}}))
        c, v = proposte()
        self.assertEqual(v, [])
        M = q.plc_leggi(q.file_tabella_io(f).read_bytes())
        self.assertEqual(M[0]["gruppi"][0]["canali"][0]["des"], "MODALITÀ DI PROVA")
        self.assertNotIn("ritoccate", q.plc("plc_inserisci", {"m": M}, f, c)["messaggio"])      # the correction does not make it a page changed by hand
        self.assertEqual(proposte()[1], [])

    def test_schema_e_originale(self):
        """The changes go into the diagram itself; the original is put away first and never written again."""
        d = Path(self.tmp.name)
        f, da_parte = d / "schema.qet", d / "TOOLKIT_DATA/ORIGINALE/schema_ORIGINALE.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        orig = f.read_bytes()

        def fai(par, val):
            c = q.Controllo(q.attivo(f))
            q.modifica_parametri(c, f, [dict(tipo="fili", par=par, val=val)], True)
            return c
        fai("conductor_section", "1,5")
        uno = f.read_bytes()
        vecchio = fai("function", "comando")
        due = f.read_bytes()
        self.assertIn(b'conductor_section="1,5"', due)
        self.assertEqual((q.coppia(f), q.coppia(da_parte)), ((da_parte, f), (da_parte, f)))      # aprire l'uno o l'altro è lo stesso
        self.assertEqual(da_parte.read_bytes(), orig)
        q.ripristina(f, "annulla")
        self.assertEqual(f.read_bytes(), uno)
        q.ripristina(f, "annulla")
        self.assertEqual(f.read_bytes(), due)
        # ritocco fatto in QET dopo l'apertura della pagina: non si sovrascrive; ricaricando, resta e la modifica si aggiunge
        c = q.Controllo(f)
        f.write_bytes(due.replace(b"MOTORE ROTOCELLA", b"MOTORE A MANO"))
        for x in (c, vecchio, q.Controllo(da_parte)):
            with self.assertRaises(ValueError):
                q.modifica_parametri(x, f, [dict(tipo="fili", par="cable", val="W1")], True)
        fai("cable", "W1")
        self.assertIn(b"MOTORE A MANO", f.read_bytes())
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
        self.assertEqual(sum("GENERATA" in p.titolo for p in q.Controllo(f).pagine), 1)
        q.ripristina(f, "riparti")
        self.assertEqual((f.read_bytes(), da_parte.read_bytes()), (orig, orig))
        self.assertEqual({p.relative_to(d).as_posix() for p in d.rglob("schema*")},
                         {"schema.qet", "TOOLKIT_DATA/ORIGINALE/schema_ORIGINALE.qet", "TOOLKIT_DATA/BACKUP/schema_PRECEDENTE.qet"})
        q.ripristina(f, "annulla")
        self.assertIn(b"MOTORE A MANO", f.read_bytes())
        # the diagram was deleted: the original is opened, and the first change makes the diagram again
        f.unlink()
        self.assertEqual(q.attivo(f), da_parte)
        fai("cable", "W2")
        self.assertIn(b'cable="W2"', f.read_bytes())
        self.assertEqual(da_parte.read_bytes(), orig)

    def test_originale_non_salvabile(self):
        """If the original cannot be put away, the diagram stays as it is."""
        d = Path(self.tmp.name)
        f = d / "schema.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        prima = f.read_bytes()
        (d / "TOOLKIT_DATA").write_text("x")
        with self.assertRaisesRegex(ValueError, "non ho cambiato nulla"):
            q.modifica_parametri(q.Controllo(f), f, [dict(tipo="fili", par="cable", val="W1")], True)
        self.assertEqual(f.read_bytes(), prima)

    def test_rinomina(self):
        """The diagram and its files in TOOLKIT_DATA change name together; those of the other diagrams stay."""
        d = Path(self.tmp.name)
        f, M = d / "Rev. 0.qet", self._esempio()
        for n in ("Rev. 0", "Rev. 0_controllo", "Rev. 01"):       # the second is only a similar name
            x = d / (n + ".qet")
            if n != "Rev. 0_controllo":
                x.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
                self._inserisci(x, M)
                q.plc("plc_excel", {"m": M, "apri": False}, x)
        q.plc("plc_crea", {"m": M, "stabile": True}, f)
        (d / "Rev. 0_controllo.qet").write_bytes(f.read_bytes())
        self.assertEqual(q.principale(d / "Rev. 0_controllo.qet").name, "Rev. 0_controllo.qet")
        (d / "Rev. 0-backups").mkdir()
        (d / "Rev. 0-backups" / "Rev. 0 2026.qet").write_text("x")
        tutti = lambda: {p.relative_to(d).as_posix() for p in d.rglob("*")}
        prima = tutti()
        with self.assertRaisesRegex(ValueError, "esiste già"):
            q.rinomina(f, "Rev. 01")
        self.assertEqual(tutti(), prima)
        g_, n = q.rinomina(f, "Nuovo")
        fermi = lambda x: "Rev. 01" in x or x == "Rev. 0_controllo.qet"
        self.assertEqual(tutti(), {x if fermi(x) else x.replace("Rev. 0", "Nuovo") for x in prima})
        self.assertEqual((g_.name, q.attivo(g_), q.plc_pagina(g_)["moduli"]), ("Nuovo.qet", g_, M))
        self.assertEqual(q.plc("plc_excel_leggi", {"m": M}, g_)["quanti"], 0)

    def test_riordina(self):
        """A job of the previous versions: all its files go into TOOLKIT_DATA, none is lost, all or none."""
        base = Path(self.tmp.name)
        tutti = lambda d: {p.relative_to(d).as_posix(): p.read_text() for p in d.rglob("*") if p.is_file()}

        def prepara(n, *file):
            d = base / n
            d.mkdir()
            for i, k in enumerate(file):
                p = d / ("a b" + k)
                p.parent.mkdir(exist_ok=True)
                p.write_text(k)
                os.utime(p, (1000 + i, 1000 + i))
            (d / "a bc.qet").write_text("altro")
            return d
        d = prepara("completo", ".qet", "_controllo.qet", "_controllo.bak", "_controllo.html", "_lavoro.json", "_numeri.json", "_tabella_io.csv", "_tabella_io.bak", "_tabella_io.xlsx",
                    "_tabella_io.xlsx.bak", "_tabella_io.json", "_parametri.xlsx", "_confronto.xlsx", "_plc.qet", ".pdf", "_controllo-backups/x.qet", "_vecchio.qet")
        f = d / "a b.qet"
        self.assertTrue(q.vecchio(f) and q.vecchio(d / "a b_controllo.qet"))
        self.assertFalse(q.vecchio(d / "a bc.qet"))
        prima = tutti(d)
        vero, conta = Path.rename, []

        def guasto(a, b):
            conta.append(1)
            if len(conta) == 6:
                raise PermissionError
            return vero(a, b)
        with unittest.mock.patch.object(Path, "rename", guasto), self.assertRaisesRegex(ValueError, "Non ho cambiato nulla"):
            q.riordina(f)
        self.assertEqual(tutti(d), prima)
        self.assertFalse((d / "TOOLKIT_DATA").exists())
        self.assertEqual(q.riordina(d / "a b_controllo.qet"), (f, 15))
        t = "TOOLKIT_DATA/%s/a b"
        self.assertEqual(tutti(d), {
            "a b.qet": "_controllo.qet", "a b.pdf": ".pdf", "a b_vecchio.qet": "_vecchio.qet", "a bc.qet": "altro", t % "ORIGINALE" + "_ORIGINALE.qet": ".qet", t % "BACKUP" + "_PRECEDENTE.qet": "_controllo.bak",
            t % "RAPPORTI" + "_rapporto.html": "_controllo.html", t % "BACKUP" + "_tabella_io.bak": "_tabella_io.bak", t % "BACKUP" + "_tabella_io.xlsx.bak": "_tabella_io.xlsx.bak",
            t % "BACKUP" + "_controllo-backups/x.qet": "_controllo-backups/x.qet", t % "EXCEL" + "_confronto.xlsx": "_confronto.xlsx", t % "PLC" + "_plc.qet": "_plc.qet",
            **{t % c + k: k for c, k in (("DATI_INTERNI", "_lavoro.json"), ("DATI_INTERNI", "_numeri.json"), ("DATI_INTERNI", "_tabella_io.json"), ("PLC", "_tabella_io.csv"), ("EXCEL", "_tabella_io.xlsx"), ("EXCEL", "_parametri.xlsx"))}})
        self.assertFalse(q.vecchio(f))
        with self.assertRaises(ValueError):
            q.riordina(f)
        # only the tables next to the diagram: it keeps its name and its place, with the backups of QElectroTech
        d = prepara("tabelle", ".qet", "_tabella_io.csv", "-backups/y.qet")
        q.riordina(d / "a b.qet")
        self.assertEqual(set(tutti(d)), {"a b.qet", "a bc.qet", "a b-backups/y.qet", t % "PLC" + "_tabella_io.csv"})
        # the original was moved away and a copy of the copy was made; the one being worked on wins, the others go into BACKUP
        d = prepara("spostato", "_controllo.qet", "_controllo_controllo.qet", "_controllo_controllo.bak")
        self.assertEqual(q.riordina(d / "a b_controllo.qet")[0].read_text(), "_controllo_controllo.qet")
        self.assertEqual(tutti(d)[t % "ORIGINALE" + "_ORIGINALE.qet"], "_controllo.qet")
        d = prepara("tre", ".qet", "_controllo.qet", "_controllo_controllo.qet")
        self.assertEqual([p.name for p in q.piano(d / "a b.qet")[2]], ["a b_controllo_controllo.qet"])      # newer: the page says so
        self.assertIn("più recenti", q.striscia(d / "a b.qet")[2])
        q.riordina(d / "a b.qet")
        self.assertEqual(tutti(d)[t % "BACKUP" + "_controllo_controllo.qet"], "_controllo_controllo.qet")
        # a file is in the way: nothing moves
        d = prepara("occupato", ".qet", "_controllo.qet")
        (d / "TOOLKIT_DATA").mkdir()
        (d / "TOOLKIT_DATA/RAPPORTI").mkdir()
        (d / "TOOLKIT_DATA/RAPPORTI/a b_rapporto.html").write_text("x")
        (d / "a b_controllo.html").write_text("y")
        prima = tutti(d)
        with self.assertRaisesRegex(ValueError, "esiste già"):
            q.riordina(d / "a b.qet")
        self.assertEqual(tutti(d), prima)


    def test_copia_vecchia_disposizione(self):
        """A job of the previous versions, not tidied up, goes on with its _controllo copy."""
        d = Path(self.tmp.name)
        f, copia = d / "schema.qet", d / "schema_controllo.qet"
        f.write_bytes((BASE / "esempi/nastro_di_prova.qet").read_bytes())
        copia.write_bytes(f.read_bytes())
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


class NienteEsceDalComputer(unittest.TestCase):
    """Solo aggiornamenti.py usa internet, e solo verso GitHub. Se qualcuno aggiunge un altro collegamento, queste prove falliscono."""
    RETE = {"urllib.request", "http.client", "socket", "ssl", "smtplib", "ftplib", "poplib", "imaplib", "telnetlib", "nntplib", "xmlrpc", "asyncio", "requests", "urllib3", "httpx", "aiohttp"}
    FUORI = {"pacchetto_lavoro.py", "allinea_github.py"}        # attrezzi di chi sviluppa: non fanno parte del programma
    INNOCUI = {"www.w3.org", "schemas.openxmlformats.org", "qelectrotech.org", "127.0.0.1:%d"}      # nomi di formati, non si aprono; e questo computer

    def sorgenti(self):
        return [f for f in sorted(BASE.glob("*.py")) if f.name not in self.FUORI]

    def test_un_solo_programma_usa_la_rete(self):
        for f in self.sorgenti():
            usati = set()
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(n, ast.Import):
                    usati |= {a.name for a in n.names}
                elif isinstance(n, ast.ImportFrom) and n.module:
                    usati |= {n.module} | {n.module + "." + a.name for a in n.names}
                elif isinstance(n, ast.Call) and getattr(n.func, "id", "") in ("eval", "exec", "__import__"):
                    self.fail("%s riga %d: codice non controllabile" % (f.name, n.lineno))
            self.assertEqual({u for u in usati if u in self.RETE or u.split(".")[0] in self.RETE}, {"urllib.request"} if f.name == "aggiornamenti.py" else set(), f.name)

    def test_nessun_indirizzo_esterno(self):
        for f in self.sorgenti():
            trovati = set(re.findall(r"(?:https?|wss?|ftp)://([\w.%:-]+)", f.read_text(encoding="utf-8"))) - self.INNOCUI
            self.assertEqual(trovati, {"api.github.com", "www.7-zip.org"} if f.name == "aggiornamenti.py" else set(), f.name)

    def test_ogni_pagina_e_chiusa(self):
        import aggiornamenti
        import catalogo
        import stile
        for avvia in (aggiornamenti.avvia, catalogo.avvia, q.avvia_dati, lambda: nuovo_progetto.avvia(Path("."))):
            with urllib.request.urlopen(avvia()[0], timeout=10) as r:
                for k, v in stile.PROTEZIONE:
                    self.assertEqual(r.headers[k], v)
        self.assertEqual((BASE / "controlla_qet.py").read_text(encoding="utf-8").count("for k in stile.PROTEZIONE:"), 3)
        c = q.Controllo(BASE / "esempi/nastro_di_prova.qet")
        c.esegui()
        self.assertIn(stile.PROTEZIONE_FILE, q.rapporto(c, "x"))
        self.assertIn("connect-src 'none'", stile.PROTEZIONE_FILE)
        self.assertNotIn(stile.PROTEZIONE_FILE, q.rapporto(c, "x", "g", {}))

    def test_solo_github(self):
        import aggiornamenti as a
        for u in ("https://api.github.com/x", "https://github.com/x", "https://objects.githubusercontent.com/x"):
            self.assertEqual(a.permesso(u), u)
        for u in ("http://api.github.com/x", "https://esempio.it/x", "https://github.com.esempio.it/x", "https://github.com@esempio.it/x", "https://fintogithubusercontent.com/x", "file:///etc/hosts"):
            for prova in (a.permesso, a.collega, lambda u: a._Rimando().redirect_request(urllib.request.Request("https://github.com/x"), None, 302, "", {}, u)):
                with self.assertRaises(ValueError, msg=u):
                    prova(u)


if __name__ == "__main__":
    unittest.main()
