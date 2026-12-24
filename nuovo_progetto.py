#!/usr/bin/env python3
"""New QElectroTech project with the cover page already filled in.

    python3 nuovo_progetto.py                      opens the form in the browser (only on this computer)
    python3 nuovo_progetto.py output.qet field=value ...   writes the file without the form

Creates a .qet file (QElectroTech 0.100 format) whose page 1 is the cover.
Installed power and rated current can be left empty: QET Toolkit suggests them when it checks the finished diagram.
The starting values of the form are in dati/copertina.csv (and personale/copertina.csv).
It never overwrites an existing file. Standard library only, Python 3.8 or later.
The code was written with Claude (Anthropic).
"""
import csv
import html
import http.server
import json
import os
import re
import secrets
import subprocess
import sys
import textwrap
import threading
import time
import urllib.parse
import uuid
import webbrowser
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lingua   # noqa: E402
from lingua import t as T   # noqa: E402
from genera_plc import stile_fili   # noqa: E402  wire numbers placed as set in QET

QUI = Path(__file__).resolve().parent
FONT = "Liberation Sans,%d,-1,5,%d,0,0,0,0,0,Regular"

# key, Italian label, English label
CAMPI = [
    ("cliente", "Cliente", "Customer"),
    ("commessa", "Commessa", "Job number"),
    ("impianto", "Designazione impianto", "Plant function"),
    ("matricola", "Matricola", "Serial number"),
    ("quadro", "Quadro", "Cabinet number"),
    ("riferimento", "Riferimento", "Reference n°"),
    ("schema", "N° schema", "Wiring diagram number"),
    ("anno", "Anno di costruzione", "Manufacture year"),
    ("temperatura", "Temperatura di esercizio (°C)", "Operating temperature (°C)"),
    ("umidita", "Umidità relativa (%)", "Relative humidity (%)"),
    ("altitudine", "Altitudine (m)", "Altitude (m)"),
    ("ip_esterno", "Grado di protezione esterno", "External protection"),
    ("ip_interno", "Grado di protezione interno", "Internal protection"),
    ("dimensioni", "B x H x P (mm)", "W x H x D (mm)"),
    ("dimensioni2", "B x H x P (mm)", "W x H x D (mm)"),
    ("peso", "Peso (kg)", "Weight (kg)"),
    ("tensione", "Tensione (V)", "Voltage (V)"),
    ("fasi", "Fasi", "Phases"),
    ("frequenza", "Frequenza (Hz)", "Frequency (Hz)"),
    ("ausiliari", "Tensioni ausiliarie (V)", "Auxiliary voltages (V)"),
    ("potenza", "Potenza installata (kW)", "Installed power (kW)"),
    ("corrente", "Corrente nominale (A)", "Rated current (A)"),
    ("corrente_max", "Corrente massima (A)", "Max current (A)"),
    ("icc", "Corrente di corto circuito (kA)", "Short circuit current (kA)"),
    ("data", "Data creazione", "Creation date"),
    ("modificato", "Modificato il", "Modified on"),
    ("autore", "Disegnato da", "Drawn by"),
    ("revisione", "Revisione", "Revision"),
]
NOMI = {k: (i, e) for k, i, e in CAMPI}
VALIDI = set(NOMI) | {"cartiglio"}          # plus those of CARTIGLIO, added below
LUNGHI = {"impianto", "ausiliari"}          # in the form: text area on several lines
CALCOLATI = {"potenza", "corrente"}         # empty: suggested by QET Toolkit

# title block of every page and project title: key, name of the field in QET, name of the variable in title blocks, starting value.
# {field} = taken from the fields of the cover
CARTIGLIO = [
    ("titolo_progetto", "Titolo del progetto", "projecttitle", "{impianto}"),
    ("cart_installazione", "Installazione", "plant", "{impianto}"),
    ("cart_posizione", "Posizione", "locmach", "{quadro}"),
    ("cart_file", "File", "filename", "{commessa}"),
    ("cart_autore", "Autore", "author", "{autore}"),
    ("cart_revisione", "Indice della revisione", "indexrev", "{revisione}"),
    ("cart_data", "Data", "date", "{data}"),
]
# names used in the title blocks supplied with QET -> field of the cover
ALTRI_NOMI = {"client": "cliente", "nom-client": "cliente", "projet": "commessa", "objet": "impianto", "document-n": "schema", "code": "schema",
              "ref": "riferimento", "revision": "revisione", "rev": "revisione", "dessin": "autore", "nom-dessinateur": "autore"}
VARIABILE = re.compile(r"%\{([a-z0-9_-]+)\}|%([a-z0-9_-]+)")

# layout of the cover: sections with a heading and rows of three columns
SEZIONI = [
    (("Dati commessa", "Job data"), None, [("cliente*", "commessa"), ("impianto*", "matricola"), ("quadro", "riferimento", "schema")]),
    (("Condizioni ambientali", "Environmental conditions"), (("Protezione", "Protection"), ("Dimensioni quadro", "Cabinet size")),
     [("temperatura", "ip_esterno", "dimensioni"), ("umidita", "ip_interno", "dimensioni2"), ("altitudine", None, "peso")]),
    (("Alimentazione", "Power supply"), (("Potenze e correnti", "Power and currents"), ("Documento", "Document")),
     [("tensione", "potenza", "data"), ("fasi", "corrente", "modificato"), ("frequenza", "corrente_max", "autore"),
      ("ausiliari", "icc", "anno")]),
]

PAGINA = (17 * 60, 8 * 80)          # default usable area of QET 0.100 (1020 x 640 px)
RIGA, INTEST, TESTA = 40, 20, 80    # everything in steps of 10: the QET grid


def valori_iniziali():
    """Starting values of the form: dati/copertina.csv, then personale/copertina.csv, then today's date and year."""
    v = {k: x for k, _, _, x in CARTIGLIO}
    for f in (QUI / "dati" / "copertina.csv", QUI / "personale" / "copertina.csv"):
        if f.exists():
            with open(f, encoding="utf-8-sig", newline="") as h:
                for r in csv.DictReader([x for x in h if not x.lstrip('" ').startswith("#")], delimiter=";"):
                    if r.get("Campo") in VALIDI:
                        v[r["Campo"]] = r.get("Valore") or ""
    v.setdefault("data", time.strftime("%d/%m/%Y"))
    v.setdefault("anno", time.strftime("%Y"))
    return v


VALIDI |= {k for k, _, _, _ in CARTIGLIO}


def cartelle_cartigli():
    """[(where it comes from, folder)]: own title blocks first, then those supplied with QET. Missing folders are skipped later."""
    casa, dati = Path.home(), Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    proprie = [casa / ".var/app/org.qelectrotech.QElectroTech/data/QElectroTech/QElectroTech", dati / "QElectroTech/QElectroTech", casa / ".qet"]
    comuni = [dati / "flatpak/app/org.qelectrotech.QElectroTech/current/active/files/share/qelectrotech",
              Path("/var/lib/flatpak/app/org.qelectrotech.QElectroTech/current/active/files/share/qelectrotech"),
              Path("/usr/share/qelectrotech"), Path("/usr/local/share/qelectrotech"), Path("/Applications/qelectrotech.app/Contents/Resources")]
    if os.environ.get("APPDATA"):
        proprie += [Path(os.environ["APPDATA"]) / "QElectroTech/QElectroTech", Path(os.environ["APPDATA"]) / "qet"]
    comuni += [Path(os.environ[k]) / "QElectroTech" for k in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(k)]
    r = [("I tuoi", QUI / "personale" / "cartigli")]
    r += [("I tuoi", d / n) for d in proprie for n in ("titleblocks", "titleblocks-company")]
    return r + [("Forniti con QElectroTech", d / "titleblocks") for d in comuni]


def cartigli():
    """{name: dict(gruppo, xml, colonne, righe, celle)} of the title blocks found on the computer."""
    r = {}
    for gruppo, d in cartelle_cartigli():
        for f in sorted(d.glob("*.titleblock"), key=lambda f: f.name.lower()) if d.is_dir() else ():
            try:
                t = f.read_text(encoding="utf-8-sig")
                x = ET.fromstring(t)
                nome, g = (x.get("name") or "").strip(), x.find("grid")
                if x.tag != "titleblocktemplate" or not nome or nome in r or g is None:
                    continue
                celle = []
                for e in g:
                    if e.tag in ("field", "logo"):
                        celle.append(dict(r=int(e.get("row")), c=int(e.get("col")), rs=int(e.get("rowspan") or 0) + 1, cs=int(e.get("colspan") or 0) + 1, logo=e.tag == "logo",
                                          e=scritta(e.find("label")) if e.get("displaylabel") != "false" else "", v=scritta(e.find("value"))))
                misure = lambda k: [z for z in (g.get(k) or "").split(";") if z]
                r[nome] = dict(gruppo=gruppo, xml=t[t.index("<titleblocktemplate"):].strip(), colonne=misure("cols"), righe=misure("rows"), celle=celle)
            except (OSError, ValueError, TypeError, ET.ParseError):
                continue
    return r


def scritta(e):
    """Text of a label in the language in use, otherwise English, otherwise whatever there is."""
    v = {t.get("lang"): t.text or "" for t in e.findall("translation")} if e is not None else {}
    return v.get(lingua.lingua()) or v.get("en") or v.get("it") or next((x for x in v.values() if x), "")


def riga(v):
    """Text on a single line."""
    return " ".join(str(v or "").split())


def risolvi(d):
    """Puts the values of the cover in place of {field} in the title block data."""
    return dict(d, **{k: riga(re.sub(r"\{([a-z0-9_]+)\}", lambda m: riga(d.get(m[1])) if m[1] in NOMI else m[0], d.get(k) if d.get(k) is not None else x)) for k, _, _, x in CARTIGLIO})


def data_qet(v):
    """24/12/2026 -> 20261224, the way QET writes it. "null" = no date."""
    for f in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return time.strftime("%Y%m%d", time.strptime(v.strip(), f))
        except ValueError:
            pass
    return "null"


def A(s):
    """Value quoted for an XML attribute."""
    return '"' + html.escape(str(s), quote=True).replace("\n", "&#xa;") + '"'


def copertina(d, pagina=PAGINA):
    """Lines and texts of the cover, all on the 10 px grid and at least 25 px from the borders.
    d = {key: value}; pagina = usable area (width, height) in px. QET draws it from 25 px (5 margin + 20 headers).
    """
    linee, testi = [], []
    col = int((pagina[0] - 60) / 30) * 10
    L, T = 30 + int((pagina[0] - 3 * col) / 20) * 10, 40
    W, eti = 3 * col, 150

    def linea(x1, y1, x2, y2, w=1):
        linee.append((x1, y1, x2, y2, w))

    def testo(x, y, t, pt, peso=50):
        testi.append((x, y, t, pt, peso))

    def valore(x, y, h, k, largo):
        """Writes a value in its box, on two lines if it is long; a dash if it is empty."""
        v = (d.get(k) or "").strip()
        if not v or set(v) <= set("-/x "):
            v = "-"
        car = max(10, int(largo / 6.2))
        r = [z for p in v.splitlines() for z in (textwrap.wrap(p, car) or [""])][:2]
        testo(x, y + (10 if h >= 50 or len(r) == 1 else 0), "\n".join(r), 9 if len(r) == 1 else 8)

    y = T
    testo(L + 10, y, "SCHEMA ELETTRICO", 22, 75)
    testo(L + 10, y + 40, "Electrical wiring diagram", 10)
    testo(L + 2 * col + 10, y, "Quadro / Cabinet", 8)
    q = (d.get("quadro") or "").strip() or "-"
    testo(L + 2 * col + 10, y + 20, q, 16 if len(q) < 18 else 11, 75)
    y += TESTA
    for (tit, tit_en), altri, righe in SEZIONI:
        linea(L, y, L + W, y, 2)
        testo(L + 10, y, "%s / %s" % (tit, tit_en), 8, 75)
        for k, (a, b) in enumerate(altri or ()):
            testo(L + (k + 1) * col + 10, y, "%s / %s" % (a, b), 8, 75)
            linea(L + (k + 1) * col, y, L + (k + 1) * col, y + INTEST)
        y += INTEST
        linea(L, y, L + W, y)
        for riga in righe:
            h = RIGA + (10 if any(c and c.rstrip("*") in LUNGHI for c in riga) else 0)
            x = L
            for k, c in enumerate(riga):
                largo = col * (2 if c and c.endswith("*") else 1)
                if c:
                    c = c.rstrip("*")
                    it, en = NOMI[c]
                    testo(x + 10, y + (10 if h >= 50 else 0), "%s:\n%s:" % (it, en), 7)
                    valore(x + eti, y, h, c, largo - eti - 10)
                if k:
                    linea(x, y, x, y + h)
                x += largo
                if x >= L + W:
                    break
            y += h
            linea(L, y, L + W, y)
    linea(L, y, L + W, y, 2)
    linea(L, T - 10, L + W, T - 10, 2)
    linea(L, T - 10, L, y, 2)
    linea(L + W, T - 10, L + W, y, 2)
    if y + 30 <= pagina[1] + 25 - 25:
        testo(L, y + 10, lingua.t("Copertina creata con nuovo_progetto.py (QET Toolkit). Potenza installata e corrente nominale: "
                                  "se vuote le propone QET Toolkit dai carichi dello schema."), 6)
    return linee, testi


def xml_progetto(d):
    """Bytes of the new .qet: project properties, chosen title block, defaults for new pages and the cover."""
    linee, testi = copertina(d)
    d, scelto = risolvi(d), None
    if d.get("cartiglio"):
        scelto = cartigli().get(d["cartiglio"])
        if not scelto:
            raise ValueError("non trovo il cartiglio \"%s\"" % d["cartiglio"])
    # project properties: every field filled in can be used in title blocks as %{field}. QET updates the saved... ones by itself
    prop = {k: riga(d.get(k)) for k in NOMI if riga(d.get(k))}
    for m in VARIABILE.finditer(" ".join(x["v"] for x in scelto["celle"]) if scelto else ""):
        n = m[1] or m[2]
        if n in ALTRI_NOMI and riga(d.get(ALTRI_NOMI[n])):
            prop[n] = riga(d[ALTRI_NOMI[n]])
    prop.update({"saveddate": time.strftime("%d/%m/%Y"), "saveddate-eu": time.strftime("%d-%m-%Y"), "saveddate-us": time.strftime("%Y-%m-%d")})
    prop = "".join('<property show="1" name=%s>%s</property>' % (A(k), html.escape(v)) for k, v in prop.items())
    modello = "<titleblocktemplates>%s</titleblocktemplates>" % scelto["xml"] if scelto else ""
    titolo = d["titolo_progetto"] or riga(d.get("quadro")) or T("Nuovo progetto")
    comune = "author=%s plant=%s locmach=%s filename=%s indexrev=%s date=%s" % tuple(
        A(x) for x in (d["cart_autore"], d["cart_installazione"], d["cart_posizione"], d["cart_file"], d["cart_revisione"], data_qet(d["cart_data"])))
    if scelto:
        comune += ' titleblocktemplate=%s titleblocktemplateCollection="embedded"' % A(d["cartiglio"])
    o = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<project title=%s version="0.100.0">%s<properties>%s</properties><newdiagrams>' % (A(titolo), modello, prop) +
         '<conductors num="" type="multi" displaytext="1" numsize="7" onetextperfolio="0" %s/>' % stile_fili(),
         '<inset %s title="" folio="%%id" auto_page_num="" version="" displayAt="bottom"/>' % comune,
         '<xrefs><xref type="coil" displayhas="cross" snapto="label" xrefpos="AlignBottom" showpowerctc="true" offset="0" master_label="%f-%l%c" slave_label="(%f-%l%c)"/>'
         '<xref type="protection" displayhas="cross" snapto="label" xrefpos="AlignBottom" showpowerctc="true" offset="0" master_label="%f-%l%c" slave_label="(%f-%l%c)"/></xrefs>'
         '</newdiagrams>',
         '<diagram title="%s" order="1" folio="1" %s cols="17" colsize="60" rows="8" rowsize="80" '
         'displaycols="true" displayrows="true" height="640" version="0.100.0">' % (T("COPERTINA"), comune),
         '<defaultconductor num="" type="multi" displaytext="1" numsize="7" %s/><elements/><conductors/><inputs>' % stile_fili()]
    for x, y, t, pt, peso in testi:
        o.append('<input x="%.1f" y="%.1f" z="5" text=%s font="%s" rotation="0" color="#000000"/>' %
                 (x, y, A("<br/>".join(html.escape(z, quote=False) for z in t.split("\n"))), FONT % (pt, peso)))      # QET reads the text as HTML
    o.append('</inputs><shapes>')
    for x1, y1, x2, y2, w in linee:
        o.append('<shape type="Line" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" z="1" is_movable="0" closed="0">'
                 '<pen widthF="%d" color="#000000" style="SolidLine"/><brush style="NoBrush" color="#000000"/></shape>' % (x1, y1, x2, y2, w))
    o.append('</shapes></diagram><collection><category name="import"><names><name lang="it">Elementi importati</name>'
             '<name lang="en">Imported elements</name></names></category></collection></project>')
    return "\n".join(o).encode("utf-8")


def libero(f):
    """First free file name: x.qet, x_2.qet, x_3.qet..."""
    base, k = Path(f), 1
    while f.exists():
        k += 1
        f = base.with_name("%s_%d%s" % (base.stem, k, base.suffix))
    return f


def crea(f, d):
    """Writes the new project and returns its path. An existing file is never overwritten."""
    f = Path(f).expanduser()
    if f.suffix.lower() != ".qet":
        f = f.with_name(f.name + ".qet")
    f = libero(f)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(xml_progetto(d))
    return f


def apri(f):
    """Opens a file with the program chosen on the computer."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(f))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(f)])
        else:
            subprocess.Popen(["xdg-open", str(f)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


CSS = """:root{--f:#fff;--t:#1d2329;--s:#5c6670;--b:#d9dee3;--i:#2f5f8a;--e:#b3261e}
@media(prefers-color-scheme:dark){:root{--f:#15181b;--t:#e8ebee;--s:#9aa4ae;--b:#343a41;--i:#8fbfe8;--e:#ff8a80}}
body{background:var(--f);color:var(--t);font:16px/1.5 system-ui,sans-serif;max-width:900px;margin:0 auto;padding:24px 16px}
h1{font-size:1.5rem;margin:0 0 4px}h2{font-size:1.05rem;margin:28px 0 8px}p{color:var(--s);margin:4px 0}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px 16px}
label{display:block;font-size:.875rem;color:var(--s)}label small{display:block;font-size:.75rem}
input,textarea{font:inherit;color:inherit;background:transparent;border:1px solid var(--s);border-radius:4px;padding:6px 8px;width:100%;box-sizing:border-box}
textarea{min-height:3.2rem}.largo{grid-column:1/-1}
button{font:inherit;padding:10px 18px;border-radius:6px;border:1px solid var(--i);background:var(--i);color:var(--f);font-weight:600;cursor:pointer}
:focus-visible{outline:2px solid var(--i);outline-offset:2px}
.barra{position:sticky;bottom:0;background:var(--f);border-top:1px solid var(--b);padding:12px 0;margin-top:24px;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
#esito{flex:1;min-width:14rem;margin:0;color:var(--t)}.err{color:var(--e)!important}
.riga{display:flex;gap:16px;align-items:end;flex-wrap:wrap}.riga>div{flex:1;min-width:16rem}.riga label.c{display:flex;gap:8px;align-items:center;color:var(--t)}
select{font:inherit;color:inherit;background:var(--f);border:1px solid var(--s);border-radius:4px;padding:6px 8px;width:100%}
.foglio{overflow-x:auto}#tante{table-layout:fixed;border-collapse:collapse;width:100%;min-width:860px;background:#fff;color:#000;font-size:12px;line-height:1.2}#tante td{border:1px solid #000;padding:2px 4px;overflow:hidden;white-space:nowrap}#tante small{color:#555}#tante .logo{text-align:center;color:#888}
.riga input[type=checkbox]{width:18px;height:18px}"""


def modulo(v, cartella, gettone):
    """HTML page with the form. v: starting values."""
    def campo(k):
        """One field of the form with its label."""
        it, en = NOMI[k]
        nota = " (vuoto: la calcola QET Toolkit)" if k in CALCOLATI else ""
        val = html.escape(v.get(k, ""), quote=True)
        box = ("<textarea id=%s name=%s>%s</textarea>" % (k, k, val) if k in LUNGHI
               else "<input id=%s name=%s value=\"%s\">" % (k, k, val))
        return "<div%s><label for=%s>%s<small>%s%s</small></label>%s</div>" % (
            " class=largo" if k == "impianto" else "", k, html.escape(it), "" if lingua.lingua() == "en" else html.escape(en), nota, box)
    o = ["<!doctype html><html lang=it><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
         "%s<title>Nuovo progetto QET</title><style>%s</style></head><body>" % (lingua.script(), CSS),
         "<h1>Nuovo progetto QElectroTech</h1><p>Compila quello che sai: i campi vuoti restano con un trattino e li completi dopo in QElectroTech. "
         "Il file non viene mai sovrascritto. Tutto resta su questo computer.</p><form id=f>"]
    for (tit, _), altri, righe in SEZIONI:
        nomi = [tit] + [a for a, _ in (altri or ())]
        o.append("<h2>%s</h2><div class=g>" % html.escape(" · ".join(nomi)))
        chiavi = [c.rstrip("*") for col in range(3) for r in righe for c in [r[col] if col < len(r) else None] if c]
        for k in chiavi:
            o.append(campo(k))
        o.append("</div>")
    o.append("<h2>Revisione</h2><div class=g>%s</div>" % campo("revisione"))
    trovati, gruppi = cartigli(), {}
    for n, x in trovati.items():
        gruppi.setdefault(x["gruppo"], []).append(n)
    o.append("<h2>Cartiglio e proprietà del progetto</h2><p>Si compilano da soli con i dati scritti sopra e valgono anche per le pagine nuove. Se cambi un campo qui, resta come l'hai scritto.</p>"
             "<div class=g><div class=largo><label for=cartiglio>Cartiglio</label><select id=cartiglio name=cartiglio><option value=\"\">Quello predefinito di QElectroTech</option>%s</select></div>" %
             "".join("<optgroup label=\"%s\">%s</optgroup>" % (html.escape(g, quote=True), "".join("<option%s>%s</option>" % (" selected" if n == v.get("cartiglio") else "", html.escape(n)) for n in l)) for g, l in gruppi.items()))
    for k, it, var, _ in CARTIGLIO:
        o.append("<div><label for=%s>%s<small data-var=%s></small></label><input id=%s name=%s data-m=\"%s\"></div>" % (k, it, var, k, k, html.escape(v.get(k, ""), quote=True)))
    o.append("</div><div id=ante hidden><p>Anteprima</p><div class=foglio><table id=tante></table></div></div>")
    dati = json.dumps(dict(c={n: {k: x[k] for k in ("colonne", "righe", "celle")} for n, x in trovati.items()}, altri=ALTRI_NOMI), ensure_ascii=False).replace("<", "\\u003c")
    nome = html.escape(str(Path(cartella) / "nuovo_progetto.qet"), quote=True)
    o.append("<h2>Dove salvarlo</h2><div class=riga><div><label for=file>File da creare<small>Percorso completo. Se esiste già, "
             "aggiungo _2, _3…</small></label><input id=file name=file value=\"%s\"></div>"
             "<label class=c><input type=checkbox id=apri checked> Aprilo in QElectroTech</label></div>" % nome)
    o.append("<div class=barra><p id=esito role=status aria-live=polite>Il nome del file si aggiorna da quadro e commessa finché non lo cambi tu.</p>"
             "<button type=submit>Crea il progetto</button></div></form>")
    o.append("<script>const T=" + dati + ";</script>")
    o.append("""<script>
const f=document.getElementById('f'),fi=document.getElementById('file'),es=document.getElementById('esito');let tocco=false;
fi.addEventListener('input',()=>tocco=true);
function nome(){if(tocco)return;const p=[f.commessa.value,f.quadro.value].map(s=>s.trim().replace(/[\\\\/:*?"<>|]+/g,'-').replace(/\\s+/g,'_')).filter(Boolean);
 const d=fi.value.replace(/[^\\\\/]*$/,'');fi.value=d+(p.join('_')||'nuovo_progetto')+'.qet';}
const campi=[...f.querySelectorAll('[data-m]')],uno=s=>(s||'').trim().replace(/\\s+/g,' ');
function valore(n){const c=campi.find(x=>x.labels[0].querySelector('small').dataset.var===n);if(c)return c.value;if(n==='title')return _t('COPERTINA');if(/^folio(-id|-total)?$/.test(n))return '1';
 if(n.startsWith('saveddate'))return new Date().toLocaleDateString('it');if(n==='version')return '0.100.0';const k=T.altri[n]||n;return f.elements[k]&&f.elements[k].name?uno(f.elements[k].value):''}
function cartiglio(){for(const x of campi)if(!x.dataset.mio)x.value=uno(x.dataset.m.replace(/\\{([a-z0-9_]+)\\}/g,(t,k)=>f.elements[k]?uno(f.elements[k].value):t));
 const t=T.c[f.cartiglio.value],V=/%\\{([a-z0-9_-]+)\\}|%([a-z0-9_-]+)/g;document.getElementById('ante').hidden=!t;
 for(const x of campi){const s=x.labels[0].querySelector('small'),z=t&&t.celle.find(c=>[...c.v.matchAll(V)].some(m=>(m[1]||m[2])===s.dataset.var));s.textContent=!t?'':z?(z.e?'nel cartiglio: '+z.e:'si vede nel cartiglio'):'non si vede in questo cartiglio'}
 if(!t)return;const b=document.getElementById('tante'),px=c=>/px$/.test(c)?parseFloat(c)/10.2:/^t/.test(c)?parseFloat(c.slice(1)):null,fissi=t.colonne.reduce((a,c)=>a+(px(c)||0),0);b.textContent='';
 const g=document.createElement('colgroup');for(const c of t.colonne){const o=document.createElement('col');o.style.width=(px(c)===null?Math.max(0,100-fissi)*parseFloat(c.replace(/^r/,''))/100:px(c))+'%';g.append(o)}b.append(g);
 t.righe.forEach((h,r)=>{const tr=b.insertRow();for(let c=0;c<t.colonne.length;c++){if(t.celle.some(x=>(x.r!==r||x.c!==c)&&x.r<=r&&r<x.r+x.rs&&x.c<=c&&c<x.c+x.cs))continue;const td=tr.insertCell(),x=t.celle.find(x=>x.r===r&&x.c===c);td.style.height=parseFloat(h)+'px';
  if(!x)continue;td.rowSpan=x.rs;td.colSpan=x.cs;if(x.logo){td.className='logo';td.textContent='logo';continue}if(x.e){const s=document.createElement('small');s.textContent=x.e+' : ';td.append(s)}td.append(x.v.replace(V,(_,a,b)=>valore(a||b)))}})}
f.addEventListener('input',e=>{if(e.target.dataset.m!==undefined)e.target.dataset.mio=e.target.value.trim()?1:'';cartiglio()});cartiglio();
f.commessa.addEventListener('input',nome);f.quadro.addEventListener('input',nome);
f.addEventListener('submit',async e=>{e.preventDefault();const d={};for(const x of f.elements)if(x.name)d[x.name]=x.value;
 es.className='';es.textContent='Creo il file…';
 try{const r=await (await fetch('/__G__/crea',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({dati:d,apri:document.getElementById('apri').checked})})).json();
 es.className=r.ok?'':'err';es.textContent=r.ok?'Creato: '+r.file:'Non creato: '+r.errore;}catch(x){es.className='err';es.textContent='Il programma non risponde: rilancialo.';}});
setInterval(()=>fetch('/__G__/vivo').catch(()=>{}),30000);
</script></body></html>""".replace("__G__", gettone))
    return "".join(o)


def cartella_documenti():
    """Suggested folder for the new file."""
    d = Path.home() / "Documenti"
    return d if d.is_dir() else Path.home()


def avvia(cartella):
    """Starts the form. Returns (address, [time of the last request])."""
    gettone, ultimo = secrets.token_urlsafe(16), [time.time()]

    class Pagina(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _ok(self):
            return self.headers.get("Host") == "127.0.0.1:%d" % self.server.server_port and self.path.startswith("/" + gettone + "/")

        def _invia(self, corpo, tipo, stato=200):
            corpo = corpo.encode("utf-8")
            self.send_response(stato)
            self.send_header("Content-Type", tipo + "; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            if self.path.endswith("/vivo"):
                return self._invia("ok", "text/plain")
            self._invia(modulo(valori_iniziali(), cartella, gettone), "text/html")

        def do_POST(self):
            if not self._ok() or not self.path.endswith("/crea") or self.headers.get("Content-Type") != "application/json":
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            try:
                r = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1 << 20)))
                d = {k: str(v) for k, v in r["dati"].items() if k in VALIDI}
                if not str(r["dati"].get("file", "")).strip():
                    raise ValueError("manca il nome del file")
                f = crea(r["dati"]["file"].strip(), d)
                if r.get("apri"):
                    apri(f)
                out = {"ok": True, "file": str(f)}
            except Exception as e:
                out = {"ok": False, "errore": str(e)}
            self._invia(json.dumps(out), "application/json")

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pagina)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/%s/" % (s.server_port, gettone)
    return url, ultimo


def servi(cartella):
    """Form opened as a program on its own."""
    url, ultimo = avvia(cartella)
    print(T("Modulo del nuovo progetto:"), url)
    print(T("Il programma si chiude da solo qualche minuto dopo che chiudi la pagina (oppure Ctrl+C)."), flush=True)
    webbrowser.open(url)
    try:
        while time.time() - ultimo[0] < 180:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


AIUTO_IT = """Nuovo progetto QElectroTech con la copertina già compilata.

    python3 nuovo_progetto.py                      apre il modulo nel browser (solo su questo computer)
    python3 nuovo_progetto.py uscita.qet campo=valore ...   scrive il file senza modulo

Crea un file .qet (formato QElectroTech 0.100) con la pagina 1 = copertina.
Potenza installata e corrente nominale si possono lasciare vuote: le propone
QET Toolkit quando controlli lo schema finito, dai carichi che legge.
I valori di partenza del modulo stanno in dati/copertina.csv (e personale/copertina.csv).
Non sovrascrive mai un file che esiste già. Solo libreria standard, Python 3.8 o più.
Programma scritto con Claude (Anthropic)."""


def main(a):
    """Command line."""
    if a and a[0] in ("-h", "--help"):
        print(AIUTO_IT if lingua.lingua() == "it" else __doc__)
        return
    if a:
        d = valori_iniziali()
        for x in a[1:]:
            k, _, v = x.partition("=")
            if k not in VALIDI:
                sys.exit(T("campo sconosciuto: %s (validi: %s)" % (k, ", ".join(sorted(VALIDI)))))
            d[k] = v.replace("\\n", "\n")
        print(T("Creato:"), crea(a[0], d))
        return
    servi(cartella_documenti())


if __name__ == "__main__":
    main(sys.argv[1:])
