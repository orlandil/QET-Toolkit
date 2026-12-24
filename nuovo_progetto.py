#!/usr/bin/env python3
"""Nuovo progetto QElectroTech con la copertina già compilata.

    python3 nuovo_progetto.py                      apre il modulo nel browser (solo su questo computer)
    python3 nuovo_progetto.py uscita.qet campo=valore ...   scrive il file senza modulo

Crea un file .qet (formato QElectroTech 0.100) con la pagina 1 = copertina.
Potenza installata e corrente nominale si possono lasciare vuote: le propone
QET Toolkit quando controlli lo schema finito, dai carichi che legge.
I valori di partenza del modulo stanno in dati/copertina.csv (e personale/copertina.csv).
Non sovrascrive mai un file che esiste già. Solo libreria standard, Python 3.8 o più.
Programma scritto con Claude (Anthropic).
"""
import csv
import html
import http.server
import json
import os
import secrets
import subprocess
import sys
import textwrap
import threading
import time
import urllib.parse
import uuid
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from genera_plc import stile_fili   # noqa: E402  numeri dei fili come impostato in QET

QUI = Path(__file__).resolve().parent
FONT = "Liberation Sans,%d,-1,5,%d,0,0,0,0,0,Regular"

# chiave, etichetta italiana, etichetta inglese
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
LUNGHI = {"impianto", "ausiliari"}          # nel modulo: area di testo su più righe
CALCOLATI = {"potenza", "corrente"}         # vuoti: li propone QET Toolkit

# disposizione della copertina: sezioni con intestazione e righe da tre colonne
SEZIONI = [
    (("Dati commessa", "Job data"), None, [("cliente*", "commessa"), ("impianto*", "matricola"), ("quadro", "riferimento", "schema")]),
    (("Condizioni ambientali", "Environmental conditions"), (("Protezione", "Protection"), ("Dimensioni quadro", "Cabinet size")),
     [("temperatura", "ip_esterno", "dimensioni"), ("umidita", "ip_interno", "dimensioni2"), ("altitudine", None, "peso")]),
    (("Alimentazione", "Power supply"), (("Potenze e correnti", "Power and currents"), ("Documento", "Document")),
     [("tensione", "potenza", "data"), ("fasi", "corrente", "modificato"), ("frequenza", "corrente_max", "autore"),
      ("ausiliari", "icc", "anno")]),
]

PAGINA = (17 * 60, 8 * 80)          # area utile QET 0.100 di default (1020 x 640 px)
RIGA, INTEST, TESTA = 40, 20, 80    # tutto a passo 10: la griglia di QET


def valori_iniziali():
    v = {}
    for f in (QUI / "dati" / "copertina.csv", QUI / "personale" / "copertina.csv"):
        if f.exists():
            with open(f, encoding="utf-8-sig", newline="") as h:
                for r in csv.DictReader([x for x in h if not x.lstrip('" ').startswith("#")], delimiter=";"):
                    if r.get("Campo") in NOMI:
                        v[r["Campo"]] = r.get("Valore") or ""
    v.setdefault("data", time.strftime("%d/%m/%Y"))
    v.setdefault("anno", time.strftime("%Y"))
    return v


def A(s):
    return '"' + html.escape(str(s), quote=True).replace("\n", "&#xa;") + '"'


def copertina(d, pagina=PAGINA):
    """Linee e testi della copertina, tutti sulla griglia da 10 px e ad almeno 25 px dai bordi.
    d = {chiave: valore}; pagina = area utile (larghezza, altezza) in px. QET la disegna da 25 px (5 margine + 20 intestazioni)."""
    linee, testi = [], []
    col = int((pagina[0] - 60) / 30) * 10
    L, T = 30 + int((pagina[0] - 3 * col) / 20) * 10, 40
    W, eti = 3 * col, 150

    def linea(x1, y1, x2, y2, w=1):
        linee.append((x1, y1, x2, y2, w))

    def testo(x, y, t, pt, peso=50):
        testi.append((x, y, t, pt, peso))

    def valore(x, y, h, k, largo):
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
        testo(L, y + 10, "Copertina creata con nuovo_progetto.py (QET Toolkit). Potenza installata e corrente nominale: "
              "se vuote le propone QET Toolkit dai carichi dello schema.", 6)
    return linee, testi


def xml_progetto(d):
    linee, testi = copertina(d)
    titolo = (d.get("impianto") or d.get("quadro") or "Nuovo progetto").strip().splitlines()[0]
    comune = 'author=%s plant=%s locmach=%s indexrev=%s' % (
        A(d.get("autore", "")), A(d.get("impianto", "").strip().splitlines()[0] if d.get("impianto", "").strip() else ""),
        A(d.get("quadro", "")), A(d.get("revisione", "")))
    o = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<project title=%s version="0.100.0"><properties/><newdiagrams>' % A(titolo) +
         '<conductors num="" type="multi" displaytext="1" numsize="7" onetextperfolio="0" %s/>' % stile_fili(),
         '<inset %s title="" folio="%%id" auto_page_num="" filename="" version="" date="null" displayAt="bottom"/>' % comune,
         '<xrefs><xref type="coil" displayhas="cross" snapto="label" xrefpos="AlignBottom" showpowerctc="true" offset="0" master_label="%f-%l%c" slave_label="(%f-%l%c)"/>'
         '<xref type="protection" displayhas="cross" snapto="label" xrefpos="AlignBottom" showpowerctc="true" offset="0" master_label="%f-%l%c" slave_label="(%f-%l%c)"/></xrefs>'
         '</newdiagrams>',
         '<diagram title="COPERTINA" order="1" folio="1" %s date=%s cols="17" colsize="60" rows="8" rowsize="80" '
         'displaycols="true" displayrows="true" height="640" version="0.100.0">' % (comune, A(d.get("data", ""))),
         '<defaultconductor num="" type="multi" displaytext="1" numsize="7" %s/><elements/><conductors/><inputs>' % stile_fili()]
    for x, y, t, pt, peso in testi:
        o.append('<input x="%.1f" y="%.1f" z="5" text=%s font="%s" rotation="0" color="#000000"/>' % (x, y, A(t), FONT % (pt, peso)))
    o.append('</inputs><shapes>')
    for x1, y1, x2, y2, w in linee:
        o.append('<shape type="Line" x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" z="1" is_movable="0" closed="0">'
                 '<pen widthF="%d" color="#000000" style="SolidLine"/><brush style="NoBrush" color="#000000"/></shape>' % (x1, y1, x2, y2, w))
    o.append('</shapes></diagram><collection><category name="import"><names><name lang="it">Elementi importati</name>'
             '<name lang="en">Imported elements</name></names></category></collection></project>')
    return "\n".join(o).encode("utf-8")


def libero(f):
    base, k = Path(f), 1
    while f.exists():
        k += 1
        f = base.with_name("%s_%d%s" % (base.stem, k, base.suffix))
    return f


def crea(f, d):
    f = Path(f).expanduser()
    if f.suffix.lower() != ".qet":
        f = f.with_name(f.name + ".qet")
    f = libero(f)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(xml_progetto(d))
    return f


def apri(f):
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
.riga input[type=checkbox]{width:18px;height:18px}"""


def modulo(v, cartella, gettone):
    def campo(k):
        it, en = NOMI[k]
        nota = " (vuoto: la calcola QET Toolkit)" if k in CALCOLATI else ""
        val = html.escape(v.get(k, ""), quote=True)
        box = ("<textarea id=%s name=%s>%s</textarea>" % (k, k, val) if k in LUNGHI
               else "<input id=%s name=%s value=\"%s\">" % (k, k, val))
        return "<div%s><label for=%s>%s<small>%s%s</small></label>%s</div>" % (
            " class=largo" if k == "impianto" else "", k, html.escape(it), html.escape(en), nota, box)
    o = ["<!doctype html><html lang=it><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
         "<title>Nuovo progetto QET</title><style>%s</style></head><body>" % CSS,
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
    nome = html.escape(str(Path(cartella) / "nuovo_progetto.qet"), quote=True)
    o.append("<h2>Dove salvarlo</h2><div class=riga><div><label for=file>File da creare<small>Percorso completo. Se esiste già, "
             "aggiungo _2, _3…</small></label><input id=file name=file value=\"%s\"></div>"
             "<label class=c><input type=checkbox id=apri checked> Aprilo in QElectroTech</label></div>" % nome)
    o.append("<div class=barra><p id=esito role=status aria-live=polite>Il nome del file si aggiorna da quadro e commessa finché non lo cambi tu.</p>"
             "<button type=submit>Crea il progetto</button></div></form>")
    o.append("""<script>
const f=document.getElementById('f'),fi=document.getElementById('file'),es=document.getElementById('esito');let tocco=false;
fi.addEventListener('input',()=>tocco=true);
function nome(){if(tocco)return;const p=[f.commessa.value,f.quadro.value].map(s=>s.trim().replace(/[\\\\/:*?"<>|]+/g,'-').replace(/\\s+/g,'_')).filter(Boolean);
 const d=fi.value.replace(/[^\\\\/]*$/,'');fi.value=d+(p.join('_')||'nuovo_progetto')+'.qet';}
f.commessa.addEventListener('input',nome);f.quadro.addEventListener('input',nome);
f.addEventListener('submit',async e=>{e.preventDefault();const d={};for(const x of f.elements)if(x.name)d[x.name]=x.value;
 es.className='';es.textContent='Creo il file…';
 try{const r=await (await fetch('/%s/crea',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({dati:d,apri:document.getElementById('apri').checked})})).json();
 es.className=r.ok?'':'err';es.textContent=r.ok?'Creato: '+r.file:'Non creato: '+r.errore;}catch(x){es.className='err';es.textContent='Il programma non risponde: rilancialo.';}});
setInterval(()=>fetch('/%s/vivo').catch(()=>{}),30000);
</script></body></html>""" % (gettone, gettone))
    return "".join(o)


def cartella_documenti():
    d = Path.home() / "Documenti"
    return d if d.is_dir() else Path.home()


def avvia(cartella):
    """Accende il modulo. Restituisce (indirizzo, [ora dell'ultima richiesta])."""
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
                d = {k: str(v) for k, v in r["dati"].items() if k in NOMI}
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
    url, ultimo = avvia(cartella)
    print("Modulo del nuovo progetto:", url)
    print("Il programma si chiude da solo qualche minuto dopo che chiudi la pagina (oppure Ctrl+C).", flush=True)
    webbrowser.open(url)
    try:
        while time.time() - ultimo[0] < 180:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


def main(a):
    if a and a[0] in ("-h", "--help"):
        print(__doc__)
        return
    if a:
        d = valori_iniziali()
        for x in a[1:]:
            k, _, v = x.partition("=")
            if k not in NOMI:
                sys.exit("campo sconosciuto: %s (validi: %s)" % (k, ", ".join(NOMI)))
            d[k] = v.replace("\\n", "\n")
        print("Creato:", crea(a[0], d))
        return
    servi(cartella_documenti())


if __name__ == "__main__":
    main(sys.argv[1:])
