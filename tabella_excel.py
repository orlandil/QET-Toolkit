"""I parametri di uno schema QET in un file Excel (.xlsx), una riga per ogni componente, filo, pagina e testo.
Usato dalla scheda "Parametri" di controlla_qet.py. Solo libreria standard. Il codice è stato scritto con Claude (Anthropic)."""
import collections
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from xml.sax.saxutils import escape

import blocco

# titoli delle colonne: gli stessi nomi di QET 0.100 in italiano. Dove QET è rimasto in francese (campi ausiliari) sono tradotti
_AUSILIARI = (("description", "Descrizione testuale"), ("designation", "Numero dell'articolo"), ("manufacturer", "Costruttore"), ("manufacturer_reference", "Numero del comando"),
              ("machine_manufacturer_reference", "Numero interno"), ("supplier", "Fornitore"), ("quantity", "Quantità"), ("unity", "Unità"))
COMPONENTI = collections.OrderedDict((
    ("label", "Etichetta"), ("plant", "Installazione (=)"), ("location", "Posizione (+)"), ("function", "Funzione"))
    + _AUSILIARI + (("comment", "Commento"),) + tuple(("auxiliary%d" % i, "Blocco ausiliario %d" % i) for i in range(1, 5)))
ALTRI = {"%s_auxiliary%d" % (k, i): "%s ausiliario %d" % (t, i) for i in range(1, 5) for k, t in _AUSILIARI}     # colonne presenti solo se compilate
FILI = collections.OrderedDict([("num", "Testo")], **blocco.FILI)
FILI["numsize"] = "Dimensione del testo"
TESTI = collections.OrderedDict((("testo", "Testo"), ("pt", "Dimensione"), ("font", "Carattere"), ("x", "Posizione X"), ("y", "Posizione Y"), ("rotation", "Rotazione")))
# titoli delle tabelle esportate prima del cambio di nomi: si leggono ancora
VECCHI = {
    "Componenti": dict({"Sigla": "Etichetta", "Impianto": "Installazione (=)", "Posizione": "Posizione (+)", "Descrizione": "Descrizione testuale", "Codice articolo": "Numero dell'articolo",
                        "Produttore": "Costruttore", "Codice d'ordine": "Numero del comando", "Codice interno": "Numero interno"},
                       **{"Ausiliario %d" % i: "Blocco ausiliario %d" % i for i in range(1, 5)}, **ALTRI),
    "Fili": {"Numero": "Testo", "Sezione": "Sezione del filo", "Colore del filo (scritta)": "Colore del filo", "Tensione / protocollo": "Tensione / Protocollo", "Colore della linea": "Colore",
             "Spessore della linea": "Dimensione del tratto", "Colore del numero": "Colore del testo", "Numero visibile (sì/no)": "Testo visibile (sì/no)", "Grandezza del numero": "Dimensione del testo"},
    "Pagine": {"Titolo della pagina": "Titolo", "Impianto": "Installazione (=)", "Posizione": "Posizione (+)", "Revisione": "Indice della revisione"},
    "Testi": {"Grandezza": "Dimensione", "X": "Posizione X", "Y": "Posizione Y"},
}
NUMERI = {"numsize", "condsize", "pt", "x", "y", "rotation"}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RN = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
SEGNO = "_controllaqet"                 # foglio nascosto che riconosce il file


def _num(v):
    return ("%g" % round(float(v or 0), 2)).replace(".", ",")


def uguale(par, a, b):
    if par in NUMERI:
        try:
            return abs(float(a.replace(",", ".")) - float(b.replace(",", "."))) < .005
        except ValueError:
            pass
    if par in ("color", "text_color", "displaytext"):
        a, b = a.lower().replace("ì", "i"), b.lower().replace("ì", "i")
    return a.strip() == b.strip()


def _numero(v, minimo, massimo):
    try:
        n = float(v.replace(",", "."))
    except ValueError:
        n = None
    if n is None or not minimo <= n <= massimo:
        raise ValueError("serve un numero da %g a %g, non \"%s\"" % (minimo, massimo, v))
    return n


def fogli(c):
    """[(nome, [(titolo, parametro o None se solo da leggere)], {chiave: (valori, dove, nome, cambia, blocchi)})]
    cambia(parametro, nuovo valore) -> [((elemento, tipo, nome), valore)]; blocchi: parametri che su quella riga non si possono cambiare.
    c: lo schema controllato, oppure fogli già pronti (quelli di fogli_plc)"""
    if isinstance(c, list):
        return c
    r = []
    # ---- componenti
    altri = sorted({k for s in c.simboli.values() for k, v in s.info.items() if v.strip()} - set(COMPONENTI) - {"formula"})
    par = collections.OrderedDict(COMPONENTI, **{k: ALTRI.get(k, k) for k in altri})
    voci = collections.OrderedDict()
    for s in sorted(c.simboli.values(), key=lambda s: (s.pag.i, s.y, s.x)):
        if s.tipo in ("slave", "next_report", "previous_report"):
            continue                    # i contatti prendono i dati dalla bobina

        def cambia(k, v, s=s):
            if k == "label":
                return [((e, tipo, nome), w) for e, tipo, nome, w in c._cambia_sigla(s)(v)]
            e = next((i for i in s.xml.findall("elementInformations/elementInformation") if i.get("name") == k), None)
            return [((s.xml, "info", k) if e is None else (e, "testo", None), v)]
        voci[s.uuid] = ([s.pos, s.nome] + [s.info.get(k, "").strip() for k in par], s.pos, s.sigla or s.nome, cambia, ())
    r.append(("Componenti", [("Dove", None), ("Simbolo", None)] + [(t, k) for k, t in par.items()], voci))
    # ---- fili
    voci = collections.OrderedDict()
    for p, _, a, b, f in c.fili:
        def cambia(k, v, f=f):
            if k == "num":
                return [((f, "attr", k), v)]
            if k == "numsize":
                return [((f, "attr", k), "%d" % round(_numero(v, 1, 72)))]
            if not v and k in ("condsize", "displaytext"):
                raise ValueError("non può essere vuoto")
            return [((f, "attr", k), blocco._valore(k, v or "vuoto"))]
        n = (f.get("num") or "").strip()
        val = ["" if n == "_" else n] + [_num(f.get(k) or 9) if k == "numsize" else blocco._leggibile(k, f.get(k)).replace(".", "," if k == "condsize" else ".") for k in list(FILI)[1:]]
        chiave = "|".join([str(p.i)] + [f.get(k) or "" for k in ("element1", "terminal1", "element2", "terminal2")])
        while chiave in voci:
            chiave += "'"
        voci[chiave] = ([p.folio, c.capo(a), c.capo(b)] + val, p.folio, "filo " + (val[0] or "senza numero"), cambia, ())
    r.append(("Fili", [("Pagina", None), ("Da", None), ("A", None)] + [(t, k) for k, t in FILI.items()], voci))
    # ---- pagine
    voci = collections.OrderedDict()
    for p in c.pagine:
        voci[str(p.i)] = ([p.folio] + [blocco._leggibile(k, p.xml.get(k)) for k in blocco.PAGINE], p.folio, "pagina " + p.folio,
                          lambda k, v, x=p.xml: [((x, "attr", k), blocco._valore(k, v or "vuoto"))], ())
    r.append(("Pagine", [("Pagina", None)] + [(t, k) for k, t in blocco.PAGINE.items()], voci))
    # ---- testi
    voci = collections.OrderedDict()

    def riga(t, s, testo, leggi, scrivi_testo):
        def cambia(k, v):
            if k == "testo":
                return [scrivi_testo(v)]
            if k == "pt":
                n, html = _numero(v, 1, 72), t.get("text") if t.tag == "input" else None
                r = [((t, "attr", "font"), blocco.nuovo_font(t.get("font"), n))]
                if html and blocco.CSS_PT.search(html):
                    r.append(((t, "attr", "text"), blocco.CSS_PT.sub(lambda m: m.group(1) + "%g" % n + m.group(3), html)))
                if s and testo and leggi["pt"]:
                    x, y = blocco._ancora(s, float(t.get("x") or 0), float(t.get("y") or 0), float(t.get("rotation") or 0), testo, float(leggi["pt"].replace(",", ".")), n)
                    r += [((t, "attr", "x"), blocco.scrivi(x)), ((t, "attr", "y"), blocco.scrivi(y))]
                return r
            if k == "font":
                if not v or re.search(r"[,;'\"<>&]", v):
                    raise ValueError("carattere non valido: \"%s\"" % v)
                return [((t, "attr", "font"), blocco.nuovo_font(t.get("font"), None, v))]
            return [((t, "attr", k), "%g" % _numero(v, -20000, 20000))]
        return cambia

    def dati(t, testo):
        return dict(testo=testo, pt=_num(blocco.punti(t.get("font"))) if blocco.punti(t.get("font")) else "", font=(t.get("font") or "").split(",")[0],
                    x=_num(t.get("x")), y=_num(t.get("y")), rotation=_num(t.get("rotation")))
    for s in sorted(c.simboli.values(), key=lambda s: (s.pag.i, s.y, s.x)):
        for k, t in enumerate(s.xml.findall("dynamic_texts/dynamic_elmt_text")):
            testo = (t.findtext("text") or "").strip()
            if not testo:
                continue
            d, mio = dati(t, testo), (t.get("text_from") or "UserText") == "UserText"
            voci["%s|%s|%d" % (s.uuid, t.get("uuid"), k)] = (
                [s.pos, s.sigla or s.nome, blocco.TIPI[blocco.tipo_testo(s, t)]] + [d[x] for x in TESTI], s.pos, "testo \"%s\"" % testo[:40],
                riga(t, s, testo, d, lambda v, e=t.find("text"): ((e, "testo", None), v)), (() if mio else ("testo",)) + (() if d["pt"] else ("pt", "font")))
    for p in c.pagine:
        for k, t in enumerate(p.xml.findall("inputs/input")):
            h = t.get("text") or ""
            ricco = "<html" in h.lower() or "<!doctype" in h.lower()
            testo = blocco._piano(h) if ricco else h.strip()
            if not testo:
                continue
            d = dati(t, testo)
            m = blocco.CSS_PT.search(h) if ricco else None
            if m:
                d["pt"] = _num(m.group(2))
            voci["%d|libero|%d" % (p.i, k)] = (
                [p.folio, "", "Testo libero"] + [d[x] for x in TESTI], p.folio, "testo \"%s\"" % testo[:40],
                riga(t, None, testo, d, lambda v, t=t: ((t, "attr", "text"), v)), (("testo", "font") if ricco else ()) + (() if d["pt"] else ("pt",)))
    r.append(("Testi", [("Dove", None), ("Componente", None), ("Tipo", None)] + [(t, k) for k, t in TESTI.items()], voci))
    return r


TIPI_PLC = {"DI": "Ingresso", "DO": "Uscita", "AI": "Ingresso analogico", "AO": "Uscita analogica"}
CANALI = (("des", "Descrizione"), ("campo", "Apparecchio"), ("mors", "Morsettiera"), ("com", "Comune"))


def canali_plc(M):
    """{ID: (modulo, gruppo, canale)}. L'ID contiene il codice: se il modulo viene cambiato con un altro, le righe vecchie non si applicano."""
    return collections.OrderedDict(("|".join((m["sigla"], m["codice"], g["tipo"], str(k))), (m, g, x)) for m in M for g in m["gruppi"] for k, x in enumerate(g["canali"]))


def fogli_plc(M):
    """La tabella I/O della scheda PLC: un foglio solo, una riga per canale. M: i moduli di genera_plc.moduli"""
    voci = collections.OrderedDict()
    for chiave, (m, g, x) in canali_plc(M).items():
        voci[chiave] = ([m["sigla"], m["codice"], TIPI_PLC[g["tipo"]], x["ad"], x["pin"]] + [x[p] for p, _ in CANALI], "%s, %s" % (m["sigla"], x["ad"]), "canale " + x["ad"],
                        lambda p, v, chiave=chiave: [((chiave, "plc", p), " ".join(v.split()))], ("campo", "mors", "com") if g["tipo"][0] == "A" else ())
    return [("PLC", [(t, None) for t in ("Modulo", "Codice", "Tipo", "Indirizzo", "Pin")] + [(t, p) for p, t in CANALI], voci)]


def valori(c):
    """{foglio: {chiave: {parametro: valore}}} dello schema com'è adesso"""
    return {nome: {k: {p: v[0][i] for i, (_, p) in enumerate(col) if p} for k, v in voci.items()} for nome, col, voci in fogli(c)}


def grigie(c):
    """{foglio: {ID: {titolo: valore}}} delle colonne da non toccare: servono a scoprire un ordinamento che ha mischiato le righe"""
    return {nome: {k: {t: v[0][i] for i, (t, p) in enumerate(col) if not p} for k, v in voci.items()} for nome, col, voci in fogli(c)}


def controlla_ordine(c, lette, base, ferme, avvisi=None):
    """Le righe si riordinano liberamente, ma intere. Se una parte delle colonne è rimasta indietro ci si ferma.
    avvisi: lista a cui aggiungere il dubbio su una colonna sola, al posto di fermarsi (nel PLC le descrizioni si spostano anche apposta)"""
    rimedio = " Annulla l'ordinamento in Excel (Ctrl+Z) e rifallo scegliendo \"Espandi selezione\", oppure usa le freccette nei titoli. Se non puoi più annullare, esporta di nuovo."
    colonne = {nome: col for nome, col, _ in fogli(c)}
    for nome, (testa, dati) in lette.items():
        for n, x in dati:
            for t, v in ferme.get(nome, {}).get(x[0] if x else "", {}).items():
                if t in testa and testa.index(t) < len(x) and x[testa.index(t)].strip() not in ("", v.strip()):
                    raise ValueError("%s, riga %d: nella colonna %s c'è \"%s\", ma per quell'ID era \"%s\". Le righe sono state ordinate senza portarsi dietro tutte le colonne, oppure la cella è stata cambiata.%s" % (nome, n, t, x[testa.index(t)], v, rimedio))
        # una sola colonna ordinata per conto suo: gli stessi valori, ma quasi tutti su un'altra riga
        titoli = {t: p for t, p in colonne.get(nome, ()) if p}
        for i, t in enumerate(testa):
            if t not in titoli:
                continue
            cambi = [(base[nome][x[0]].get(titoli[t], ""), (x[i] if i < len(x) else "").strip()) for _, x in dati if x and x[0] in base.get(nome, {})]
            cambi = [(a, b) for a, b in cambi if not uguale(titoli[t], a, b)]
            a, b = (collections.Counter(z[k] for z in cambi if z[k]) for k in (0, 1))
            if len(a) >= 4 and sum((a & b).values()) >= .8 * max(sum(a.values()), sum(b.values())):
                testo = "%s, colonna %s: i valori sono gli stessi di prima ma su righe diverse, come se fosse stata ordinata solo quella colonna.%s"
                if avvisi is None:
                    raise ValueError(testo % (nome, t, rimedio))
                avvisi.append(testo % (nome, t, " Se li hai spostati apposta va bene."))


def come_letta(c, lette, base):
    """La base dopo aver applicato la tabella: quello che c'è scritto nelle sue celle"""
    r = {n: {k: dict(v) for k, v in x.items()} for n, x in base.items()}
    for nome, col, _ in fogli(c):
        testa, dati = lette.get(nome, ([], []))
        titoli = {t: p for t, p in col if p}
        for _, x in dati:
            if x and x[0] in r.get(nome, {}):
                r[nome][x[0]].update({titoli[t]: (x[i] if i < len(x) else "").strip() for i, t in enumerate(testa) if t in titoli})
    return r


def modifiche(c, lette, base):
    """lette: fogli letti da Excel; base: valori scritti quando la tabella è stata esportata o applicata.
    Conta come modifica solo quello che l'utente ha cambiato rispetto a base. -> (modifiche, anteprima, avvisi)"""
    mod, righe, avvisi, errori, vecchi, ignorate = collections.OrderedDict(), [], [], [], 0, 0
    for nome, col, voci in fogli(c):
        if nome not in lette:
            avvisi.append("Il foglio %s non c'è più: lo salto." % nome)
            continue
        testa, dati = lette[nome]
        titoli = {t: p for t, p in col if p}
        mie = {i: (t, titoli[t]) for i, t in enumerate(testa) if t in titoli}
        mancano = [t for t in titoli if t not in testa]
        if mancano:
            avvisi.append("Foglio %s: mancano le colonne %s: le salto." % (nome, ", ".join(mancano)))
        posto = {p: i for i, (_, p) in enumerate(col) if p}
        viste = {}
        for n, x in dati:
            chiave = x[0] if x else ""
            if not any(x[1:]) and not chiave:
                continue
            if chiave not in voci:
                ignorate += 1
                continue
            adesso, dove, chi, cambia, fermi = voci[chiave]
            if chiave in viste:
                if viste[chiave] != x:
                    errori.append("%s, riga %d: è una copia di un'altra riga, toglila" % (nome, n))
                continue
            viste[chiave] = x
            fatte = []
            for i, (titolo, par) in mie.items():
                v = (x[i] if i < len(x) else "").strip()
                ora = adesso[posto[par]]
                prima = base.get(nome, {}).get(chiave, {}).get(par, ora)
                if uguale(par, v, ora):
                    continue
                if uguale(par, v, prima):
                    vecchi += 1
                    continue
                try:
                    if par in fermi:
                        raise ValueError("su questa riga non si può cambiare da qui")
                    nuove = cambia(par, v)
                except ValueError as e:
                    errori.append("%s, riga %d, %s: %s" % (nome, n, titolo, e))
                    continue
                fatte.append((par, nuove))
                if par == "label" and c.simboli[chiave].info.get("formula", "").strip() not in ("", ora):
                    avvisi.append("%s in %s ha una sigla automatica in QET: potrebbe tornare com'era quando apri lo schema." % (chi, dove))
                righe.append(dict(dove=dove, nome=nome, testo=chi, cosa="%s: da %s a %s" % (titolo, ora or "vuoto", v or "vuoto")))
            # la grandezza sposta il testo per non coprire il simbolo; se X o Y sono scritte a mano valgono quelle
            for par, nuove in sorted(fatte, key=lambda z: z[0] != "pt"):
                for (e, tipo, k), v in nuove:
                    if par == "font" and (e, tipo, k) in mod:
                        v = blocco.nuovo_font(mod[(e, tipo, k)], None, v.split(",")[0])
                    mod[(e, tipo, k)] = v
    if errori:
        raise ValueError("\n".join(errori[:12] + (["... e altri %d errori" % (len(errori) - 12)] if len(errori) > 12 else [])))
    if ignorate:
        avvisi.append("Righe saltate: %d. Il loro ID non corrisponde a niente nello schema: righe aggiunte a mano, ID modificato o elemento cancellato." % ignorate)
    if vecchi:
        avvisi.append("%d valori dello schema sono cambiati dopo l'esportazione e tu non li hai toccati: restano come sono nello schema. Per vederli nella tabella, esporta di nuovo." % vecchi)
    return mod, righe, avvisi


# ---------------- file .xlsx ----------------
def _colonna(i):
    s = ""
    i += 1
    while i:
        i, k = divmod(i - 1, 26)
        s = chr(65 + k) + s
    return s


def scrivi_xlsx(c, segno):
    """Byte del file. Prima colonna = ID che lega la riga al suo elemento: le righe si possono ordinare come si vuole. Tutte le celle sono di tipo testo, così +Q1 non diventa una formula."""
    pulito = lambda v: re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)
    cella = lambda i, n, v, st: '<c r="%s%d" s="%d"%s' % (_colonna(i), n, st, ' t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % escape(pulito(v)) if v else "/>")
    tab = []
    for nome, col, voci in fogli(c):
        col = [("ID", None)] + col
        larg = [max([len(t) + 4] + [len(v[0][i - 1]) + 2 for v in voci.values()] + [{"des": 45, "campo": 18, "mors": 18}.get(p, 0)]) if i else 5 for i, (t, p) in enumerate(col)]
        ferma = {"Componenti": 4, "PLC": 6}.get(nome, 3)        # la sigla resta in vista scorrendo a destra
        o = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="%s"><sheetViews><sheetView workbookViewId="0"><pane xSplit="%d" ySplit="1" topLeftCell="%s2" activePane="bottomRight" state="frozen"/></sheetView></sheetViews><cols>' % (NS[1:-1], ferma, _colonna(ferma))]
        o += ['<col min="%d" max="%d" width="%d"%s customWidth="1"/>' % (i + 1, i + 1, min(w, 45), ' style="1"' if i else "") for i, w in enumerate(larg)]
        o.append('</cols><sheetData><row r="1">' + "".join(cella(i, 1, t, 2 if p else 3) for i, (t, p) in enumerate(col)) + "</row>")
        for n, (k, v) in enumerate(voci.items(), 2):
            o.append('<row r="%d">' % n + cella(0, n, k, 4) + "".join(cella(i, n, x, 1 if col[i][1] and col[i][1] not in v[4] else 4) for i, x in enumerate(v[0], 1)) + "</row>")
        # un foglio protetto non si può ordinare: le colonne da non toccare rifiutano la scrittura con una regola di convalida
        ferme = " ".join("%s1:%s%d" % (_colonna(i), _colonna(i), len(voci) + 1) for i, (_, p) in enumerate(col) if not p)
        o.append('</sheetData><autoFilter ref="A1:%s%d"/><dataValidations count="1"><dataValidation type="custom" errorStyle="stop" allowBlank="0" showErrorMessage="1" errorTitle="Sola lettura" error="Questa colonna serve a ritrovare la riga: non si modifica. Scrivi nelle colonne con il titolo blu." sqref="%s"><formula1>FALSE</formula1></dataValidation></dataValidations></worksheet>' % (_colonna(len(col) - 1), len(voci) + 1, ferme))
        tab.append((nome, "".join(o)))
    tab.append((SEGNO, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="%s"><sheetData><row r="1">%s</row></sheetData></worksheet>' % (NS[1:-1], cella(0, 1, segno, 4))))
    tipo = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    capo = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    pezzi = {
        "[Content_Types].xml": capo + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % i for i in range(1, len(tab) + 1)) + "</Types>",
        "_rels/.rels": capo + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="%sofficeDocument" Target="xl/workbook.xml"/></Relationships>' % tipo,
        "xl/workbook.xml": capo + '<workbook xmlns="%s" xmlns:r="%s"><workbookProtection lockStructure="1"/><sheets>' % (NS[1:-1], RN[1:-1])
        + "".join('<sheet name="%s" sheetId="%d"%s r:id="rId%d"/>' % (n, i, ' state="hidden"' if n == SEGNO else "", i) for i, (n, _) in enumerate(tab, 1)) + "</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": capo + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join('<Relationship Id="rId%d" Type="%sworksheet" Target="worksheets/sheet%d.xml"/>' % (i, tipo, i) for i in range(1, len(tab) + 1))
        + '<Relationship Id="rId%d" Type="%sstyles" Target="styles.xml"/></Relationships>' % (len(tab) + 1, tipo),
        # stili: 1 cella da modificare, 2 titolo modificabile, 3 titolo solo da leggere, 4 cella solo da leggere
        "xl/styles.xml": capo + '<styleSheet xmlns="%s"><fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font><font><sz val="11"/><color rgb="FF666666"/><name val="Calibri"/></font></fonts>'
        '<fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF2F5F8A"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FF808080"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFEEEEEE"/></patternFill></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="49" fontId="1" fillId="2" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1"/><xf numFmtId="49" fontId="1" fillId="3" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1"/><xf numFmtId="49" fontId="2" fillId="4" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1"/></cellXfs></styleSheet>' % NS[1:-1],
    }
    pezzi.update(("xl/worksheets/sheet%d.xml" % i, x) for i, (_, x) in enumerate(tab, 1))
    d = io.BytesIO()
    with zipfile.ZipFile(d, "w", zipfile.ZIP_DEFLATED) as z:
        for n, x in pezzi.items():
            z.writestr(n, x)
    return d.getvalue()


def non_aperta(fx):
    if fx.with_name(".~lock.%s#" % fx.name).exists() or fx.with_name("~$" + fx.name).exists():
        raise ValueError("la tabella risulta aperta: chiudila in Excel o LibreOffice e riprova. Se è già chiusa (per esempio dopo un blocco del computer), aprila e richiudila una volta")


def leggi_xlsx(dati):
    """-> (segno, {foglio: (titoli, [(numero di riga, [celle])])}). La prima cella è la chiave."""
    try:
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            if sum(i.file_size for i in z.infolist()) > 300e6:
                raise ValueError("il file Excel è troppo grande")
            leggi = lambda n: ET.fromstring(z.read(n))
            testo = lambda e: "".join(t.text or "" for r in e.iter() if r.tag in (NS + "si", NS + "is", NS + "r") for t in r.findall(NS + "t"))
            comuni = [testo(e) for e in leggi("xl/sharedStrings.xml").findall(NS + "si")] if "xl/sharedStrings.xml" in z.namelist() else []
            dove = {r.get("Id"): r.get("Target") for r in leggi("xl/_rels/workbook.xml.rels")}
            fogli_ = {}
            for s in leggi("xl/workbook.xml").iter(NS + "sheet"):
                t = dove[s.get(RN + "id")]
                righe = []
                for n, r in enumerate(leggi(t.lstrip("/") if t.startswith("/") else "xl/" + t).iter(NS + "row"), 1):
                    n, celle = int(r.get("r") or n), []
                    for i, e in enumerate(r.findall(NS + "c")):
                        if e.get("r"):
                            i = 0
                            for x in re.match(r"[A-Z]+", e.get("r")).group():
                                i = i * 26 + ord(x) - 64
                            i -= 1
                        v, tp = e.findtext(NS + "v") or "", e.get("t")
                        if tp == "s":
                            v = comuni[int(v)]
                        elif tp == "inlineStr":
                            v = testo(e.find(NS + "is"))
                        elif tp == "e":
                            raise ValueError("%s, cella %s%d: contiene un errore di Excel (%s). Se volevi scrivere un testo che inizia con + o =, metti prima un apostrofo" % (s.get("name"), _colonna(i), n, v))
                        elif tp in (None, "n") and v:
                            v = ("%.15g" % float(v)).replace(".", ",")
                        celle += [""] * (i + 1 - len(celle))
                        celle[i] = v
                    righe.append((n, celle))
                fogli_[s.get("name")] = righe
    except (zipfile.BadZipFile, KeyError, IndexError, ET.ParseError):
        raise ValueError("non riesco a leggere il file: salvalo in formato Excel (.xlsx)")
    if not fogli_.get(SEGNO) or not fogli_[SEGNO][0][1]:
        raise ValueError("questo file non è una tabella esportata da qui")
    segno = fogli_.pop(SEGNO)[0][1][0]
    return segno, {n: ([VECCHI.get(n, {}).get(t, t) for t in r[0][1]], r[1:]) for n, r in fogli_.items() if r}
