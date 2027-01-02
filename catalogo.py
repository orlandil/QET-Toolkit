#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (C) 2026 the QET Toolkit authors. SPDX-License-Identifier: GPL-2.0-or-later
"""Catalogue of articles (personale/catalogo.csv): local page to search, edit, add and remove articles.

Usage:   python3 catalogo.py

It opens a page in the browser, visible only from this computer (127.0.0.1).
Before every save the previous version is copied to personale/backup_catalogo/.
The file is a CSV (separator ;) that also opens with LibreOffice or Excel: QET Toolkit reads the same file.
Only Python 3.8 or later is needed, there is nothing to install. The code was written with Claude (Anthropic).
"""
import collections
import csv
import hashlib
import http.server
import io
import json
import re
import secrets
import sys
import threading
import time
import webbrowser
from pathlib import Path

import lingua
import stile
import tabella_excel
from lingua import t as T
from nuovo_progetto import apri

QUI = Path(__file__).resolve().parent
PERSONALE = QUI / "personale"
FILE = PERSONALE / "catalogo.csv"
ESEMPIO = QUI / "esempi" / "catalogo_esempio.csv"
BACKUP = PERSONALE / "backup_catalogo"
COLONNE_BASE = ["Codice", "Descrizione", "Produttore", "Fornitore", "Simbolo"]
# columns of the file -> names on the page. The first ones are those of the materials list of QElectroTech (sources/materiallist), the last four are ours
NOMI = collections.OrderedDict([
    ("designation", "Codice"), ("description", "Descrizione"), ("manufacturer", "Produttore"), ("supplier", "Fornitore"), ("machine_manufacturer_reference", "Codice interno"),
    # the number of the manufacturer. The code may have a prefix, as in the community catalogue (SIE.3RV2011-1AA10): here it is always without
    ("manufacturer_reference", "Numero d'ordine"),
    ("voltage_rating", "Tensione nominale"), ("current_rating", "Corrente nominale"),
    ("coil_voltage", "Tensione bobina"), ("power_rating", "Potenza"),      # columns of the community catalogue, not fields of QElectroTech
    ("width", "Larghezza"), ("height", "Altezza"), ("depth", "Profondità"), ("ean", "EAN"),
    ("mounting", "Montaggio"),              # where the article is mounted: MONTAGGI
    ("rail_axis", "Asse DIN"),              # mm from its top edge to the centre line of the DIN rail (empty = half its height)
    ("main_article", "Articolo principale"),      # the articles it is an accessory of: 3RV2* = the whole family, a comma separates
    ("mandatory", "Obbligatorio")])         # the accessory is always needed
DUE_NOMI = ("designation", "description", "manufacturer", "supplier", "machine_manufacturer_reference", "manufacturer_reference",
            "voltage_rating", "current_rating", "width", "height", "depth")
MISURE = ["Larghezza", "Altezza", "Profondità"]
COLONNE_NUOVE = ["Numero d'ordine", "Tensione nominale", "Corrente nominale", "Tensione bobina", "Potenza"] + MISURE + ["Montaggio", "Asse DIN", "Articolo principale", "Obbligatorio"]
MONTAGGI = {"enclosure": "Carpenteria", "rail": "Piastra/guida DIN", "door": "Porta", "field": "Campo", "accessory": "Accessorio"}
# other names of the first columns, in files written by hand or by QElectroTech in another language
SINONIMI = {"code": "Codice", "articolo": "Codice", "codice articolo": "Codice", "article number": "Codice", "description": "Descrizione", "descrizione testuale": "Descrizione",
            "textual description": "Descrizione", "manufacturer": "Produttore", "costruttore": "Produttore", "marca": "Produttore", "supplier": "Fornitore", "numero interno": "Codice interno", "internal number": "Codice interno",
            "order number": "Numero d'ordine", "gtin": "EAN", "rated voltage": "Tensione nominale", "rated current": "Corrente nominale", "coil voltage": "Tensione bobina", "power rating": "Potenza"}
TIENI_BACKUP = 30


def decodifica(dati):
    """(columns, rows) of a catalogue file, with the names of the page. Two layouts are read: one line of titles, or the two of QElectroTech
    (the titles to read, and under them the names of its columns: the second line counts).
    """
    try:
        t = dati.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = dati.decode("cp1252", "replace")
    r = list(csv.reader(io.StringIO(t, newline=""), delimiter=max(";,\t", key=t.split("\n", 1)[0].count)))
    if not r:
        return [], []
    titoli, inizio = [c.strip() for c in r[0]], 1
    if len(r) > 1 and "designation" in [c.strip() for c in r[1]]:
        titoli, inizio = [k.strip() or t for k, t in zip(r[1] + [""] * len(titoli), titoli)], 2
    col = []
    for c in titoli:
        n = NOMI.get(c) or SINONIMI.get(c.lower()) or c
        col.append(c if n in col or n != c and n in titoli else n)
    righe = [(x + [""] * len(col))[:len(col)] for x in r[inizio:] if any(c.strip() for c in x)]
    for i, c in enumerate(col):
        if c in ("Montaggio", "Obbligatorio"):
            for x in righe:
                x[i] = MONTAGGI.get(x[i], x[i]) if c == "Montaggio" else "sì" if x[i].strip().lower() in ("1", "si", "sì", "yes", "true", "x") else ""
    return col, righe


def codifica(col, righe):
    """The file, in the layout of the materials list of QElectroTech: it opens in both programs.
    QElectroTech takes the second line for titles only if every name is one it knows, or is the same as the one above it. So the columns it does
    not know (ours, those of the user, and EAN, which its older versions do not have) carry the same name twice.
    """
    chiavi = {n: k for k, n in NOMI.items()}
    k = [chiavi.get(c, c) for c in col]
    fuori = {n: v for v, n in MONTAGGI.items()}
    o = io.StringIO()
    w = csv.writer(o, delimiter=";", lineterminator="\n")
    if "designation" in k:
        w.writerow([c if x in DUE_NOMI else x for c, x in zip(col, k)])
        w.writerow(k)
    else:
        w.writerow(col)
    for x in righe:
        w.writerow([fuori.get(v, v) if c == "Montaggio" else ("1" if v else "") if c == "Obbligatorio" else v for c, v in zip(col, x)])
    return o.getvalue().encode("utf-8-sig")


def misure(v):
    """600,2000,400 (or with x) written in one cell -> the three sizes; None if it is not three numbers. 0 = not known, left empty."""
    n = [x.strip() for x in re.split("[,x*×]", v.strip(), flags=re.I)]
    return [x if float(x) else "" for x in n] if len(n) == 3 and all(re.match(r"\d+(\.\d+)?$", x) for x in n) else None


def dividi(col, x):
    """The three sizes typed in one of the size columns, put each in its own column. Also 17,5 -> 17.5, as QElectroTech wants it."""
    if not all(c in col for c in MISURE):
        return x
    dove = [col.index(c) for c in MISURE]
    for i in dove:
        m = misure(x[i])
        if m:
            for j, v in zip(dove, m):
                x[j] = v
            break
        x[i] = re.sub(r"^(\d+),(\d)$", r"\1.\2", x[i])
    return x


def leggi():
    """(columns, rows, time of the file). Without a personal catalogue the sample one is shown: saving creates yours."""
    f = FILE if FILE.exists() else ESEMPIO
    if not f.exists():
        return COLONNE_BASE + COLONNE_NUOVE, [], None
    dati, data = f.read_bytes(), str(f.stat().st_mtime_ns) if f == FILE else None     # as text: the number would be too large for JavaScript
    col, righe = decodifica(dati)
    if not col:
        return COLONNE_BASE + COLONNE_NUOVE, [], data
    # an older catalogue gets the missing columns, empty: the file changes only when the user saves
    manca = [c for c in COLONNE_NUOVE if c not in col]
    return col + manca, [x + [""] * len(manca) for x in righe], data


def scrivi(col, righe, data_letta):
    """Saves the catalogue. Refuses if the file was changed by somebody else (Excel, QET Toolkit) after it was read."""
    if not col or not all(isinstance(c, str) and c.strip() for c in col):
        raise ValueError("colonne non valide")
    ora = str(FILE.stat().st_mtime_ns) if FILE.exists() else None
    if ora != data_letta:
        raise ValueError("il catalogo è stato modificato da un altro programma dopo che l'hai aperto: "
                         "ricarica la pagina (le tue modifiche non salvate andranno rifatte)")
    pulite = []
    for x in righe:
        x = [" ".join(str(v).split()) for v in (list(x) + [""] * len(col))[:len(col)]]
        if any(x):
            pulite.append(dividi(col, x))
    PERSONALE.mkdir(exist_ok=True)
    if FILE.exists():
        BACKUP.mkdir(exist_ok=True)
        (BACKUP / time.strftime("catalogo_%Y%m%d_%H%M%S.csv")).write_bytes(FILE.read_bytes())
        for vecchio in sorted(BACKUP.glob("catalogo_*.csv"))[:-TIENI_BACKUP]:
            vecchio.unlink()
    tmp = FILE.with_suffix(".tmp")
    tmp.write_bytes(codifica([c.strip() for c in col], pulite))
    tmp.replace(FILE)
    return str(FILE.stat().st_mtime_ns), len(pulite)


def preferiti():
    """Part numbers of the favourite articles (personale/preferiti.csv), the same for the catalogue, the bill of materials and the PLC tab."""
    try:
        righe = FILE.with_name("preferiti.csv").read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeDecodeError):
        return set()
    return {x[0].strip() for x in list(csv.reader(righe, delimiter=";"))[1:] if x and x[0].strip()}


def segna_preferito(codice, si):
    """Adds a part number to the favourites, or removes it. It is saved at once and the catalogue file is not touched."""
    codice, v = " ".join(str(codice).split()), preferiti()
    if not codice:
        raise ValueError("scrivi prima il codice dell'articolo")
    (v.add if si else v.discard)(codice)
    f = FILE.with_name("preferiti.csv")
    f.parent.mkdir(exist_ok=True)
    tmp = f.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as d:
        csv.writer(d, delimiter=";", lineterminator="\r\n").writerows([["Codice"]] + [[x] for x in sorted(v)])
    tmp.replace(f)


def file_excel():
    """(Excel file, JSON with what was exported)."""
    return FILE.with_suffix(".xlsx"), FILE.with_name("catalogo_excel.json")


def memoria():
    """(exported rows, mark, fingerprint of the file already read or just written). Needed to know what changed in Excel."""
    try:
        return json.loads(file_excel()[1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ricorda(m, dati):
    """Saves the memory of the export together with the fingerprint of the file."""
    file_excel()[1].write_text(json.dumps(dict(m, visto=hashlib.sha1(dati).hexdigest()), ensure_ascii=False), encoding="utf-8")


def excel_esporta(col, righe, forza=False, mostra=True):
    """The articles on screen in personale/catalogo.xlsx. Every row has an ID: in Excel rows can be sorted, added and removed."""
    fx = file_excel()[0]
    tabella_excel.non_aperta(fx)
    if fx.exists() and not forza and memoria().get("visto") != hashlib.sha1(fx.read_bytes()).hexdigest():
        return {"chiedi": "Nella tabella Excel ci sono modifiche non ancora importate. Esportando di nuovo si perdono. Continuo?"}
    righe = [[" ".join(str(v).split()) for v in x] for x in righe]
    voci = collections.OrderedDict((str(n), (x, "", "", None, ())) for n, x in enumerate(righe, 1))
    segno = secrets.token_hex(8)
    dati = tabella_excel.scrivi_xlsx([("Catalogo", [(c, "c%d" % i) for i, c in enumerate(col)], voci)], segno)
    PERSONALE.mkdir(exist_ok=True)
    try:
        fx.write_bytes(dati)
    except PermissionError:
        raise ValueError("non riesco a scrivere la tabella: se è aperta in Excel, chiudila e riprova")
    ricorda(dict(segno=segno, colonne=col, righe=righe), dati)
    if mostra:
        apri(fx)
    return {"segno": segno, "messaggio": "Creata la tabella con %d articoli. Modificala, salvala e poi premi \"Importa da Excel\"." % len(righe)}


def excel_importa(col, righe, ids, segno):
    """Brings back onto the articles on screen only what changed in Excel. It does not save: the Save button does.
    ids: for every row on screen its ID in the exported table (None if it was born later); valid only when the mark is the same.
    """
    fx, m = file_excel()[0], memoria()
    if not fx.exists():
        raise ValueError("la tabella non c'è ancora: premi prima \"Esporta in Excel\"")
    dati = fx.read_bytes()
    s, fogli = tabella_excel.leggi_xlsx(dati)
    if s != m.get("segno") or "Catalogo" not in fogli:
        raise ValueError("questa tabella non è l'ultima esportata: esportala di nuovo")
    if [c.lower() for c in col] != [c.lower() for c in m["colonne"]]:
        raise ValueError("le colonne del catalogo sono cambiate dopo l'esportazione: esporta di nuovo la tabella")
    titoli, lette = fogli["Catalogo"]
    manca = [c for c in ["ID"] + col if titoli.count(c) != 1]
    if manca:
        raise ValueError("nella tabella manca (o è doppia) la colonna %s: rimettila, oppure esporta di nuovo" % ", ".join(manca))
    dove, iid = [titoli.index(c) for c in col], titoli.index("ID")
    base, nuovo, aggiunte = {str(n): x for n, x in enumerate(m["righe"], 1)}, {}, []
    for _, x in lette:
        x = x + [""] * (len(titoli) - len(x))
        k, v = x[iid].strip(), [" ".join(x[i].split()) for i in dove]
        if k in base and k not in nuovo:
            nuovo[k] = v
        elif any(v):
            aggiunte.append(v)          # new row, or copied from another one together with its ID
    for i, c in enumerate(col):
        diversi = [k for k in nuovo if nuovo[k][i] != base[k][i]]
        if len(diversi) > 2 and sorted(nuovo[k][i] for k in diversi) == sorted(base[k][i] for k in diversi):
            raise ValueError("la colonna %s è stata ordinata da sola e non corrisponde più alle altre. Annulla l'ordinamento in Excel e ordina tutta la tabella" % c)
    righe = [[" ".join(str(v).split()) for v in x] for x in righe]
    chiave = lambda x: (x[cod].lower(), x[mar].lower() if mar is not None else "")
    trova = lambda t: next((i for i, c in enumerate(col) if t in c.lower()), None)
    cod, mar = trova("codice") or 0, trova("produttore")
    if segno != s:                      # the page was reloaded: rows are found again from their content
        liberi, ids = collections.defaultdict(list), [None] * len(righe)
        for k in base:
            liberi[tuple(base[k])].append(k)
            if nuovo.get(k, base[k]) != base[k]:
                liberi[tuple(nuovo[k])].append(k)
        presi, unici = set(), collections.Counter(chiave(x) for x in base.values())
        for n, x in enumerate(righe):
            ids[n] = next((k for k in liberi[tuple(x)] if k not in presi), None)
            presi.add(ids[n])
        per_codice = {chiave(x): k for k, x in base.items() if k not in presi and unici[chiave(x)] == 1}
        for n, x in enumerate(righe):
            if ids[n] is None:
                ids[n] = per_codice.pop(chiave(x), None)
    out, n_cambiate, tolte, n_nuove = [], 0, [], 0
    for x, k in zip(righe, ids):
        k, prima = str(k), list(x)
        if k in base and k not in nuovo:
            tolte.append(x[cod])
            continue
        if k in base:
            x = [nuovo[k][i] if nuovo[k][i] != base[k][i] else x[i] for i in range(len(col))]
        n_cambiate += x != prima
        out.append(dict(v=x, x=int(k) if k in base else None, stato="cambiata" if x != prima else ""))
    gia = {}
    for r in out:
        gia.setdefault(chiave(r["v"]), r)
    for v in aggiunte:
        r = gia.get(chiave(v)) if v[cod] else None
        if r:                           # same part number and same brand: updated, not duplicated
            x = [a or b for a, b in zip(v, r["v"])]
            if x != r["v"]:
                r["v"], r["stato"], n_cambiate = x, r["stato"] or "cambiata", n_cambiate + 1
        elif not any(r["v"] == v for r in out):
            out.insert(0, dict(v=v, x=None, stato="nuova"))
            gia[chiave(v)] = out[0]
            n_nuove += 1
    ricorda(m, dati)
    return dict(righe=out, segno=s, nuove=n_nuove, cambiate=n_cambiate, tolte=tolte)


PAGINA = r"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8">/*LINGUA*/<title>Archivio materiali</title>
<style>
/*STILE*/
body{max-width:none;font-size:14px;line-height:1.4;padding:0 20px 150px}
header{position:sticky;top:0;z-index:3;background:var(--f);padding:0 0 10px}
.riga{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px}
input[type=search]{min-width:320px}#filtri select{max-width:230px;margin-right:6px}button{padding:7px 13px}button.p{padding:8px 16px}
#stato{color:var(--s)}#stato.attento{color:var(--e);font-weight:600}
main table{margin-top:6px;background:var(--c1);border-radius:10px}
th,td{border:1px solid var(--b);padding:4px 7px}
th{background:var(--es);color:var(--t);position:sticky;top:var(--alto,96px);z-index:2;cursor:pointer;white-space:nowrap;user-select:none}
th .verso{color:var(--s);font-size:11px}
td[contenteditable]{min-width:60px;outline:none}
td.cod,td.num{white-space:nowrap}td.des{min-width:300px}
td[contenteditable]:focus{background:var(--c2);box-shadow:inset 0 0 0 2px var(--a)}
tr.cambiata td{background:color-mix(in srgb,var(--i) 14%,var(--c1))}
tr.nuova td{background:color-mix(in srgb,var(--v) 16%,var(--c1))}
tr.doppia td.cod{color:var(--e);font-weight:600}
td.vuoto{background:color-mix(in srgb,var(--e) 18%,var(--c1))}
td.no{box-shadow:inset 0 0 0 2px var(--e)}td select{border:0;background:none;padding:2px}td.ob{text-align:center}
#sotto{position:fixed;left:0;right:0;bottom:0;z-index:4}#sotto>div{background:var(--c1);border-top:1px solid var(--b);padding:8px 20px;max-height:30vh;overflow:auto}
#barra:not([hidden]){display:flex;flex-wrap:wrap;gap:8px;align-items:center;border-top:2px solid var(--a)}#barra b{margin-right:4px}#barra select{max-width:200px}#barra input{width:200px}#barra .fine{margin-left:auto}
tr.scelta td{background:color-mix(in srgb,var(--a) 18%,var(--c1))}
#leg input{width:290px;margin-left:8px}
td.st{width:1%;text-align:center;white-space:nowrap}td.st input,th.st input{width:16px;height:16px;vertical-align:middle;margin:0 6px 0 0;cursor:pointer}th.st{cursor:default;text-align:left}td.st button{padding:1px 7px}
td.az{white-space:nowrap;width:1%}
td.az button{padding:2px 8px;font-size:12px}
#altri{margin:10px 0}
dialog{border:0;border-radius:14px;max-width:720px;width:90%;background:var(--c1);color:var(--t)}dialog::backdrop{background:#0009}
#marche table{margin-top:6px}dialog th{position:static}
.nota{color:var(--s);font-size:12px}
</style></head><body>
/*TESTATA*/
<header>
  <div class="riga">
    <input type="search" id="cerca" placeholder="Cerca (codice, descrizione, marca…: più parole = tutte)">
    <span id="filtri"></span>
    <label><input type="checkbox" id="solopref"> ★ solo preferiti</label>
    <label id="obsl" hidden><input type="checkbox" id="obs"> anche obsoleti</label>
    <label><input type="checkbox" id="tutte"> tutte le colonne</label>
  </div>
  <div class="riga">
    <button id="nuovo">+ Nuovo articolo</button>
    <button id="bmarche">Marche…</button>
    <button class="p i i-salva" id="salva" disabled>Salva</button>
    <button class="i i-su" id="xe">Esporta in Excel</button>
    <button class="i i-giu" id="xi">Importa da Excel</button>
    <span id="stato"></span>
  </div>
</header>
<main>
  <table><thead id="testa"></thead><tbody id="corpo"></tbody></table>
  <div id="altri"></div>
  <p class="nota">Clic su una cella per modificarla · la stella mette l'articolo tra i preferiti, che stanno in cima · clic sull'intestazione per ordinare · la casella a sinistra seleziona gli articoli: con Maiusc ne prendi una fila, quella in alto prende tutti i trovati · il codice in rosso è doppio (stesso codice e stessa marca) ·
  prima di ogni salvataggio la versione precedente va in personale/backup_catalogo.</p>
  <p class="nota">Misure in mm. Puoi scriverle tutte e tre in una casella, es. 600,2000,400 (larghezza, altezza, profondità): si dividono da sole.</p>
  <p class="nota">Asse DIN: mm dal bordo alto dell'apparecchio al centro della guida. Vuoto = a metà altezza.</p>
  <p class="nota">Articolo principale si scrive sull'accessorio: un codice, oppure una famiglia con l'asterisco, es. 3RV2*. Più di uno si separano con la virgola. Obbligatorio = l'accessorio serve sempre.</p>
</main>
<div id="sotto">
  <div id="barra" hidden>
    <b id="nsel"></b>
    <button id="selprefsi">★ Aggiungi ai preferiti</button>
    <button id="selprefno">☆ Togli dai preferiti</button>
    <span><select id="selcampo" aria-label="Colonna da cambiare"></select>
    <input id="selvalore" list="selvalori" placeholder="Nuovo valore" aria-label="Nuovo valore"><datalist id="selvalori"></datalist>
    <button id="selcambia">Cambia</button></span>
    <button id="selelimina">Elimina selezionati</button>
    <label class="fine"><input type="checkbox" id="selsolo" style="width:auto"> mostra solo selezionati</label>
    <button id="selvia">Deseleziona</button>
  </div>
  <div id="leg" hidden></div>
</div>
<dialog id="marche">
  <h3 style="margin-top:0">Marche</h3>
  <p class="nota">Scrivi il nuovo nome e premi Rinomina: cambia su tutti gli articoli di quella marca (se il nome esiste già, le due marche si uniscono).
  Poi ricordati di salvare.</p>
  <input type="search" id="cercamarca" placeholder="Filtra marche">
  <table><thead><tr><th>Marca</th><th>Articoli</th><th>Nuovo nome</th><th></th></tr></thead><tbody id="lmarche"></tbody></table>
  <p><button id="chiudimarche">Chiudi</button></p>
</dialog>
<script>
"use strict";
const BASE = location.pathname;
let COL = [], R = [], DATA = null, sporco = false, ordine = null, quanti = 200, prossimo = 1, segno = null, P = new Set(), S = new Set(), ultimo = null;      // S = selected articles
const pref = r => P.has(num(r));
const $ = id => document.getElementById(id);
const pos = nome => COL.findIndex(c => c.toLowerCase().includes(nome));
let iCod, iNum, iDes, iMar, iObs, iMon, iMis = [], iAsse, iPri, iObb;
const MONTAGGI = ["Carpenteria", "Piastra/guida DIN", "Porta", "Campo", "Accessorio"];
const VISTE = ["codice", "numero d'ordine", "descrizione", "produttore", "fornitore", "simbolo", "famiglia", "tipologia", "tensione bobina", "potenza", "montaggio", "larghezza", "altezza", "profondità", "asse din", "articolo principale", "obbligatorio"];
const FILTRI = ["produttore", "famiglia", "tipologia", "fornitore", "montaggio"];

async function chiedi(cosa, dati) {
  const r = await fetch(BASE + cosa, {method: "POST", body: JSON.stringify(dati || {})});
  const j = await r.json();
  if (!j.ok) throw new Error(j.errore || "errore");
  return j;
}
function stato(t, attento) { const s = $("stato"); s.textContent = t; s.className = attento ? "attento" : ""; }
function cambia() { sporco = true; $("salva").disabled = false; stato("Modifiche non salvate", true); }

const INIZIO = /*DATI*/null;
async function carica() {
  const j = INIZIO && !R.length && !DATA ? INIZIO : await chiedi("dati");
  COL = j.colonne; DATA = j.data; P = new Set(j.preferiti); $("file").textContent = j.file;
  R = j.righe.map(v => ({id: prossimo++, v, stato: ""}));
  iCod = Math.max(0, pos("codice")); iNum = pos("numero d'ordine"); iDes = pos("descriz"); iMar = pos("produttore"); iObs = pos("obsolet");
  iMon = pos("montaggio"); iMis = ["larghezza", "altezza", "profondità"].map(pos); iAsse = pos("asse din"); iPri = pos("articolo principale"); iObb = pos("obbligatorio");
  $("obsl").hidden = iObs < 0;
  sporco = false; $("salva").disabled = true;
  stato(R.length + " articoli");
  S.clear(); ultimo = null; filtri(); disegna();
}

function valori(i) {
  const n = new Map();
  for (const r of R) { const v = r.v[i].trim(); if (v) n.set(v, (n.get(v) || 0) + 1); }
  return [...n.entries()].sort((a, b) => a[0].localeCompare(b[0], "it", {sensitivity: "base"}));
}
function filtri() {
  const f = $("filtri"), prima = {};
  f.querySelectorAll("select").forEach(s => prima[s.dataset.i] = s.value);
  f.textContent = "";
  for (const nome of FILTRI) {
    const i = pos(nome); if (i < 0) continue;
    const s = document.createElement("select"); s.dataset.i = i;
    const o = document.createElement("option"); o.value = ""; o.textContent = COL[i] + ": tutti"; s.append(o);
    for (const [v, n] of valori(i)) { const o = document.createElement("option"); o.value = v; o.textContent = v + " (" + n + ")"; s.append(o); }
    s.value = prima[i] || ""; if (s.value !== (prima[i] || "")) s.value = "";
    s.onchange = () => { quanti = 200; disegna(); };
    f.append(s);
  }
}
function visibili() {
  const tutte = $("tutte").checked;
  return COL.map((c, i) => i).filter(i => tutte || i === iCod || VISTE.includes(COL[i].trim().toLowerCase()));
}
// ---- sizes and accessories
function asse(r) {          // distance from the top edge to the centre of the rail: a number, inside the height when that is known
  const v = r.v[iAsse].trim().replace(/^(\d+),(\d+)$/, "$1.$2"), h = +r.v[iMis[1]] || 0;
  return !v ? "" : /^\d+(\.\d+)?$/.test(v) && (!h || +v <= h) ? v : null;
}
function misure(t) {        // "600,2000,400" (or with x) -> the three sizes; null = not three numbers
  const n = t.trim().split(/\s*[,x*×]\s*/i).map(x => x.trim());
  return n.length === 3 && n.every(x => /^\d+(\.\d+)?$/.test(x)) ? n.map(x => +x ? x : "") : null;
}
const nudo = s => s.toLowerCase().replace(/[-\s]/g, "");       // hyphens and spaces do not count: 3RV2901-2E = 3RV29012E
const voci = r => iPri < 0 ? [] : r.v[iPri].split(",").map(x => x.trim()).filter(Boolean);
const num = r => iNum >= 0 && r.v[iNum].trim() || r.v[iCod].trim();     // the number without the prefix; favourites and links use this one
const detto = (r, n) => nudo(r.v[iCod]) === n || nudo(num(r)) === n;
function prova(voce) {      // the test for one entry: the exact part number first, otherwise * = anything
  const n = nudo(voce);
  if (!voce.includes("*") || R.some(r => detto(r, n))) return r => detto(r, n);
  const e = new RegExp("^" + n.split("*").map(x => x.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join(".*") + "$");
  return r => !voci(r).length && (e.test(nudo(r.v[iCod])) || e.test(nudo(num(r))));       // a family never takes in the accessories
}
function principali(a) { const p = voci(a).map(prova); return p.length ? R.filter(r => r !== a && p.some(f => f(r))) : []; }
function accessori(m) { return R.filter(a => a !== m && voci(a).some(x => prova(x)(m))); }
function legami(r) {        // bottom strip: the articles tied to the one being edited
  const d = $("leg"); d.textContent = ""; d.hidden = iPri < 0 || !r.v[iCod].trim(); if (d.hidden) return;
  const nome = x => x.v[iCod] + (iObb >= 0 && /^s/i.test(x.v[iObb]) ? " (obbligatorio)" : "");
  const elenco = (titolo, v, f) => {
    const p = document.createElement("div"), b = document.createElement("b"); b.textContent = titolo; p.append(b, " ");
    p.append(document.createTextNode(v.slice(0, 40).map(f).join(" · ") + (v.length > 40 ? " …" : ""))); d.append(p); return p;
  };
  if (voci(r).length) {
    for (const x of voci(r)) if (!R.some(prova(x))) elenco("Nessun articolo per:", [x], y => y).style.color = "var(--e)";
    const v = principali(r); elenco(r.v[iCod] + " è accessorio di " + v.length + " articoli:", v, x => x.v[iCod]); return;
  }
  const v = accessori(r), p = elenco("Accessori di " + r.v[iCod] + ":", v, nome), i = document.createElement("input");
  if (!v.length) p.append("nessuno");
  i.placeholder = "Aggiungi un codice e premi Invio"; i.setAttribute("aria-label", i.placeholder);
  i.onkeydown = e => {
    if (e.key !== "Enter") return;
    const a = R.find(x => x !== r && i.value.trim() && detto(x, nudo(i.value)));
    if (!a) return stato("Codice non trovato in archivio: " + i.value, true);
    if (!v.includes(a)) { a.v[iPri] = [...voci(a), num(r)].join(", "); if (!a.stato) a.stato = "cambiata"; cambia(); disegna(); }
    legami(r); $("leg").querySelector("input").focus();
  };
  p.append(i);
}
function doppi() {
  const n = new Map();
  for (const r of R) { const k = (r.v[iCod] + "|" + (iMar >= 0 ? r.v[iMar] : "")).trim().toLowerCase(); if (r.v[iCod].trim()) n.set(k, (n.get(k) || 0) + 1); }
  return n;
}
function scelti() {
  const parole = $("cerca").value.toLowerCase().split(/\s+/).filter(Boolean);
  const sel = [...$("filtri").querySelectorAll("select")].filter(s => s.value);
  const obs = $("obs").checked, solo = $("solopref").checked;
  let v = $("selsolo").checked && S.size ? R.filter(r => S.has(r)) : R.filter(r => r.stato === "nuova" || (
    (!solo || pref(r)) &&
    (obs || iObs < 0 || !/^(si|sì|s|x|1|true)$/i.test(r.v[iObs].trim())) &&
    sel.every(s => r.v[s.dataset.i] === s.value) &&
    parole.every(p => r.v.join(" ").toLowerCase().includes(p))));
  if (ordine) {
    const [i, su] = ordine;
    v = v.slice().sort((a, b) => (a.stato === "nuova") - (b.stato === "nuova") ? (a.stato === "nuova" ? -1 : 1) :
      su * a.v[i].localeCompare(b.v[i], "it", {numeric: true, sensitivity: "base"}));
  } else {       // new articles, favourites, then the others in the order of the file
    const posto = r => r.stato === "nuova" ? 0 : pref(r) ? 1 : 2;
    v = v.slice().sort((a, b) => posto(a) - posto(b));
  }
  return v;
}
function disegna() {
  const vis = visibili(), v = scelti(), dop = doppi();
  const t = $("testa"); t.textContent = "";
  const tr = document.createElement("tr"), tt = document.createElement("th"), tb = document.createElement("input");
  tt.className = "st"; tb.type = "checkbox"; tb.id = "seltutti"; tb.title = "Seleziona tutti gli articoli trovati"; tb.setAttribute("aria-label", tb.title);
  tb.onchange = () => { const si = tb.checked; scelti().forEach(r => si ? S.add(r) : S.delete(r)); ultimo = null; disegna(); };
  tt.append(tb); tr.append(tt);
  for (const i of vis) {
    const th = document.createElement("th"); th.textContent = COL[i] + " ";
    const s = document.createElement("span"); s.className = "verso";
    s.textContent = ordine && ordine[0] === i ? (ordine[1] > 0 ? "▲" : "▼") : ""; th.append(s);
    th.onclick = () => { ordine = ordine && ordine[0] === i ? (ordine[1] > 0 ? [i, -1] : null) : [i, 1]; disegna(); };
    tr.append(th);
  }
  const th = document.createElement("th"); th.textContent = ""; tr.append(th); t.append(tr);
  const c = $("corpo"); c.textContent = "";
  for (const r of v.slice(0, quanti)) {
    const tr = document.createElement("tr"); tr.className = r.stato;
    const k = (r.v[iCod] + "|" + (iMar >= 0 ? r.v[iMar] : "")).trim().toLowerCase();
    if (dop.get(k) > 1) tr.classList.add("doppia");
    const st = document.createElement("td"), sb = document.createElement("button"); st.className = "st";
    const segna = () => { const s = pref(r); sb.textContent = s ? "★" : "☆"; sb.title = s ? "Togli dai preferiti" : "Aggiungi ai preferiti"; sb.setAttribute("aria-label", sb.title); sb.setAttribute("aria-pressed", s); };
    sb.onclick = async () => {
      const k = num(r), si = !P.has(k);
      try { await chiedi("preferito", {codice: k, si}); si ? P.add(k) : P.delete(k); [...c.rows].forEach(t => t.segna()); }
      catch (e) { stato("Preferito non salvato: " + e.message, true); }
    };
    segna(); tr.segna = segna;
    const sc = document.createElement("input"); sc.type = "checkbox"; sc.title = "Seleziona"; sc.setAttribute("aria-label", "Seleziona"); sc.checked = S.has(r); tr.classList.toggle("scelta", sc.checked);
    tr.scegli = () => { sc.checked = S.has(r); tr.classList.toggle("scelta", sc.checked); };
    sc.onclick = e => {       // Shift = the whole run from the last box clicked
      const a = v.indexOf(ultimo), b = v.indexOf(r), si = sc.checked;
      for (const x of e.shiftKey && a >= 0 ? v.slice(Math.min(a, b), Math.max(a, b) + 1) : [r]) si ? S.add(x) : S.delete(x);
      ultimo = r; if ($("selsolo").checked) disegna(); else { [...c.rows].forEach(t => t.scegli()); barra(v); }
    };
    st.append(sc, sb); tr.append(st);
    for (const i of vis) {
      const td = document.createElement("td"); if (i === iCod) td.classList.add("cod"); if (i === iNum) td.classList.add("num"); if (i === iDes) td.classList.add("des");
      const scritto = v => { r.v[i] = v; if (!r.stato) { r.stato = "cambiata"; tr.classList.add("cambiata"); } cambia(); };
      if (i === iMon) {
        const s = document.createElement("select"); s.setAttribute("aria-label", COL[i]);
        for (const x of new Set(["", ...MONTAGGI, r.v[i]])) { const o = document.createElement("option"); o.value = o.textContent = x; s.append(o); }
        s.value = r.v[i]; s.onchange = () => { scritto(s.value); filtri(); }; s.onfocus = () => legami(r); td.append(s); tr.append(td); continue;
      }
      if (i === iObb) {
        const s = document.createElement("input"); s.type = "checkbox"; s.setAttribute("aria-label", COL[i]); s.checked = /^(si|sì|s|x|1|true|yes|y)$/i.test(r.v[i].trim());
        s.onchange = () => { scritto(s.checked ? "sì" : ""); legami(r); }; td.className = "ob"; td.append(s); tr.append(td); continue;
      }
      try { td.contentEditable = "plaintext-only"; } catch (e) { td.contentEditable = "true"; }
      td.textContent = r.v[i]; if (i === iCod && !r.v[i].trim()) td.classList.add("vuoto");
      td.oninput = () => { r.v[i] = td.innerText.replace(/\s+/g, " "); if (!r.stato) { r.stato = "cambiata"; tr.classList.add("cambiata"); } cambia(); };
      td.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); td.blur(); } };
      const giusta = () => { if (i === iAsse) { const m = asse(r); td.classList.toggle("no", m === null); td.title = m === null ? "Serve un numero in mm, non più grande dell'altezza" : ""; } if (iMis.includes(i)) { const no = r.v[i].trim() && !/^\d+(\.\d+)?$/.test(r.v[i].trim()); td.classList.toggle("no", !!no); td.title = no ? "Serve un numero in mm, oppure tutte e tre le misure: 600,2000,400" : ""; } };
      giusta(); td.onfocus = () => legami(r);
      td.onblur = () => { if (i === iAsse) { const m = asse(r); if (m !== null && m !== r.v[i]) { td.textContent = m; scritto(m); } giusta(); } if (iMis.includes(i)) {
          const m = misure(r.v[i]), una = r.v[i].trim().replace(/^(\d+),(\d)$/, "$1.$2");
          if (m) { iMis.forEach((k, n) => { r.v[k] = m[n]; const c = tr.cells[vis.indexOf(k) + 1]; c.textContent = m[n]; c.classList.remove("no"); c.title = ""; }); scritto(r.v[i]); }
          else if (una !== r.v[i]) { td.textContent = una; scritto(una); }
          giusta();
        } if (i === iPri) legami(r); if (i === iCod) segna(); if (i === iCod || i === iMar) segnadoppi(); };
      tr.append(td);
    }
    const az = document.createElement("td"); az.className = "az";
    const d = document.createElement("button"); d.textContent = "Duplica"; d.title = "Nuovo articolo uguale a questo";
    d.onclick = () => { const v = r.v.slice(); if (iNum >= 0) v[iNum] = ""; nuovo(v); };
    const x = document.createElement("button"); x.textContent = "Elimina"; x.title = "Elimina l'articolo dall'archivio";
    x.onclick = () => { if (confirm("Eliminare " + (r.v[iCod] || "questo articolo") + " dall'archivio?")) { R = R.filter(z => z !== r); S.delete(r); cambia(); filtri(); disegna(); } };
    az.append(d, " ", x); tr.append(az); c.append(tr);
  }
  barra(v);
  const a = $("altri"); a.textContent = "";
  a.append(document.createTextNode(Math.min(quanti, v.length) + " di " + v.length + " articoli trovati (" + R.length + " in archivio) "));
  if (v.length > quanti) { const b = document.createElement("button"); b.textContent = "Mostra tutti"; b.onclick = () => { quanti = Infinity; disegna(); }; a.append(b); }
  document.documentElement.style.setProperty("--alto", document.querySelector("header").offsetHeight + "px");
}
// ---- actions on the selected articles
function barra(v) {
  const n = v.filter(r => S.has(r)).length, t = $("seltutti");
  t.checked = n > 0 && n === v.length; t.indeterminate = n > 0 && n < v.length;
  $("barra").hidden = !S.size; $("nsel").textContent = S.size === 1 ? "1 articolo selezionato" : S.size + " articoli selezionati";
  if (!S.size) $("selsolo").checked = false;
  const s = $("selcampo");
  if (S.size && s.options.length !== COL.length - (iNum >= 0 ? 2 : 1)) {
    s.textContent = "";
    COL.forEach((c, i) => { if (i === iCod || i === iNum) return; const o = document.createElement("option"); o.value = i; o.textContent = c; s.append(o); });
    s.value = iMar >= 0 ? iMar : s.options[0].value; proposte();
  }
}
function proposte() {       // the values already in use in that column
  const i = +$("selcampo").value, l = $("selvalori"); l.textContent = ""; $("selvalore").value = "";
  for (const x of i === iMon ? MONTAGGI : i === iObb ? ["sì"] : valori(i).map(x => x[0])) { const o = document.createElement("option"); o.value = x; l.append(o); }
}
const codici = v => v.slice(0, 15).map(r => r.v[iCod] || "?").join("\n") + (v.length > 15 ? "\n…" : "");
function eliminaScelti() {
  const v = R.filter(r => S.has(r));
  if (!confirm("Eliminare " + v.length + " articoli dall'archivio?\n\n" + codici(v))) return;
  R = R.filter(r => !S.has(r)); S.clear(); ultimo = null; $("leg").hidden = true; $("selsolo").checked = false;
  cambia(); filtri(); disegna(); stato(v.length + " articoli eliminati: premi Salva per confermare", true);
}
function cambiaScelti() {
  const i = +$("selcampo").value, v = R.filter(r => S.has(r)); let t = $("selvalore").value.trim().replace(/\s+/g, " ");
  if (t && (iMis.includes(i) || i === iAsse)) { t = t.replace(/^(\d+),(\d+)$/, "$1.$2"); if (!/^\d+(\.\d+)?$/.test(t)) return stato("Serve un numero in mm", true); }
  if (!confirm(t ? COL[i] + " = " + t + "\nCambiare " + v.length + " articoli?" : COL[i] + "\nSvuotare la casella in " + v.length + " articoli?")) return;
  let n = 0; for (const r of v) if (r.v[i] !== t) { r.v[i] = t; if (!r.stato) r.stato = "cambiata"; n++; }
  if (n) cambia();
  filtri(); disegna(); stato(n + " articoli cambiati" + (n ? ": premi Salva per confermare" : ""), sporco);
}
async function preferitiScelti(si) {
  const v = [...new Set(R.filter(r => S.has(r)).map(num))].filter(k => k && P.has(k) !== si); let n = 0;
  try { for (const k of v) { await chiedi("preferito", {codice: k, si}); si ? P.add(k) : P.delete(k); n++; } stato(si ? n + " articoli aggiunti ai preferiti" : n + " articoli tolti dai preferiti", sporco); }
  catch (e) { stato("Preferito non salvato: " + e.message, true); }
  disegna();
}
function segnadoppi() {
  const dop = doppi(), vis = visibili(), righe = $("corpo").rows, v = scelti().slice(0, quanti);
  v.forEach((r, n) => { const k = (r.v[iCod] + "|" + (iMar >= 0 ? r.v[iMar] : "")).trim().toLowerCase(); righe[n] && righe[n].classList.toggle("doppia", dop.get(k) > 1); });
}
function nuovo(valori) {
  const v = valori || COL.map(() => "");
  if (!valori) for (const s of $("filtri").querySelectorAll("select")) if (s.value) v[s.dataset.i] = s.value;
  if (iObs >= 0) v[iObs] = "";
  R.unshift({id: prossimo++, v, stato: "nuova"}); cambia(); disegna();
  const td = $("corpo").rows[0] && $("corpo").rows[0].cells[visibili().indexOf(iCod) + 1];
  if (td) { td.focus(); window.scrollTo(0, 0); }
}
async function salva() {
  const senza = R.filter(r => r.v.some(x => x.trim()) && !r.v[iCod].trim()).length;
  if (senza && !confirm(senza + " articoli non hanno il codice. Salvare lo stesso?")) return;
  $("salva").disabled = true; stato("Salvo…");
  try {
    const j = await chiedi("salva", {colonne: COL, righe: R.map(r => r.v), data: DATA});
    DATA = j.data; sporco = false; R.forEach(r => r.stato = ""); R = R.filter(r => r.v.some(x => x.trim())); S.forEach(r => R.includes(r) || S.delete(r));
    stato("Salvato: " + j.righe + " articoli. Copia della versione precedente in backup_catalogo."); filtri(); disegna();
  } catch (e) { $("salva").disabled = false; stato("Non salvato: " + e.message, true); alert("Non salvato: " + e.message); }
}
async function esporta(forza) {
  stato("Preparo la tabella…");
  try {
    const righe = R.slice(), j = await chiedi("excel_esporta", {colonne: COL, righe: righe.map(r => r.v), forza});
    if (j.chiedi) { stato(""); if (confirm(j.chiedi)) await esporta(true); return; }
    segno = j.segno; R.forEach(r => r.x = null); righe.forEach((r, n) => r.x = n + 1);
    stato(j.messaggio + (sporco ? " Qui ci sono ancora modifiche da salvare." : ""), sporco);
  } catch (e) { stato("Non esportato: " + e.message, true); }
}
async function importa() {
  stato("Leggo la tabella…");
  try {
    const j = await chiedi("excel_importa", {colonne: COL, righe: R.map(r => r.v), ids: R.map(r => r.x || null), segno});
    const t = j.tolte.length;
    if (t && !confirm("In Excel mancano " + t + " articoli: " + j.tolte.slice(0, 8).join(", ") + (t > 8 ? "…" : "") + ".\nLi elimino anche dall'archivio?")) return stato("Non ho importato nulla.", sporco);
    if (!t && !j.nuove && !j.cambiate) { segno = j.segno; j.righe.forEach((r, n) => R[n].x = r.x); return stato("Nessuna modifica trovata: hai salvato la tabella in Excel?", sporco); }
    const prima = new Map(R.filter(r => r.stato).map(r => [r.v.join("\t"), r.stato]));
    S.clear(); ultimo = null; segno = j.segno; R = j.righe.map(r => ({id: prossimo++, v: r.v, x: r.x, stato: r.stato || prima.get(r.v.join("\t")) || ""}));
    cambia(); filtri(); disegna();
    stato("Importati: " + j.nuove + " nuovi, " + j.cambiate + " cambiati, " + t + " eliminati. Controlla e premi Salva.", true);
  } catch (e) { stato("Non importato: " + e.message, true); }
}
$("xe").onclick = () => esporta(); $("xi").onclick = importa;
function marche() {
  const l = $("lmarche"), f = $("cercamarca").value.toLowerCase(); l.textContent = "";
  if (iMar < 0) return;
  for (const [m, n] of valori(iMar)) {
    if (f && !m.toLowerCase().includes(f)) continue;
    const tr = document.createElement("tr");
    const a = document.createElement("td"); a.textContent = m;
    const b = document.createElement("td"); b.textContent = n;
    const c = document.createElement("td"); const inp = document.createElement("input"); inp.value = m; c.append(inp);
    const d = document.createElement("td"); const bt = document.createElement("button"); bt.textContent = "Rinomina";
    bt.onclick = () => {
      const nuovo = inp.value.trim(); if (!nuovo || nuovo === m) return;
      let k = 0; for (const r of R) if (r.v[iMar] === m) { r.v[iMar] = nuovo; if (!r.stato) r.stato = "cambiata"; k++; }
      cambia(); filtri(); disegna(); marche(); stato(k + " articoli: " + m + " → " + nuovo + " (da salvare)", true);
    };
    d.append(bt); tr.append(a, b, c, d); l.append(tr);
  }
}
$("cerca").oninput = () => { quanti = 200; disegna(); };
$("solopref").onchange = $("obs").onchange = $("tutte").onchange = () => disegna();
$("nuovo").onclick = () => nuovo();
$("selelimina").onclick = eliminaScelti; $("selcambia").onclick = cambiaScelti; $("selcampo").onchange = proposte;
$("selprefsi").onclick = () => preferitiScelti(true); $("selprefno").onclick = () => preferitiScelti(false);
$("selsolo").onchange = () => { quanti = 200; disegna(); };
$("selvia").onclick = () => { S.clear(); ultimo = null; $("selsolo").checked = false; disegna(); };
$("salva").onclick = salva;
$("bmarche").onclick = () => { marche(); $("marche").showModal(); };
$("cercamarca").oninput = marche;
$("chiudimarche").onclick = () => $("marche").close();
document.addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (sporco) salva(); } });
window.addEventListener("beforeunload", e => { if (sporco) { e.preventDefault(); e.returnValue = ""; } });
setInterval(() => chiedi("vivo").catch(() => stato("Il programma è stato chiuso: le modifiche non si possono più salvare", true)), 30000);
carica().catch(e => stato("Non riesco a leggere il catalogo: " + e.message, true));
</script></body></html>
"""


def avvia():
    """Starts the page. Returns (address, [time of the last request])."""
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
            for k in stile.PROTEZIONE:
                self.send_header(*k)
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            col, righe, data = leggi()      # data already inside the page: everything is visible at once
            dati = json.dumps({"ok": True, "colonne": col, "righe": righe, "data": data, "file": str(FILE), "preferiti": sorted(preferiti())}, ensure_ascii=False)
            self._invia(PAGINA.replace("/*LINGUA*/", lingua.script()).replace("/*STILE*/", stile.BASE).replace("/*TESTATA*/", stile.testata("Archivio materiali", "<span id=file></span>")).replace("/*DATI*/null", dati.replace("</", "<\\/")), "text/html")

        def do_POST(self):
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            cosa = self.path.rsplit("/", 1)[1]
            try:
                x = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if cosa == "vivo":
                    r = {"ok": True}
                elif cosa == "dati":
                    col, righe, data = leggi()
                    r = {"ok": True, "colonne": col, "righe": righe, "data": data, "file": str(FILE), "preferiti": sorted(preferiti())}
                elif cosa == "preferito":
                    segna_preferito(x["codice"], x.get("si"))
                    r = {"ok": True}
                elif cosa == "salva":
                    data, n = scrivi(x["colonne"], x["righe"], x.get("data"))
                    r = {"ok": True, "data": data, "righe": n}
                elif cosa == "excel_esporta":
                    r = dict(excel_esporta(x["colonne"], x["righe"], x.get("forza")), ok=True)
                elif cosa == "excel_importa":
                    r = dict(excel_importa(x["colonne"], x["righe"], x["ids"], x.get("segno")), ok=True)
                else:
                    r = {"ok": False, "errore": "richiesta sconosciuta"}
            except Exception as e:
                r = {"ok": False, "errore": str(e)}
            self._invia(json.dumps(r, ensure_ascii=False), "application/json")

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pagina)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/%s/" % (s.server_port, gettone)
    return url, ultimo


def servi():
    """Page opened as a program on its own."""
    url, ultimo = avvia()
    print(T("Archivio materiali:"), url)
    print(T("Il programma si chiude da solo qualche minuto dopo che chiudi la pagina (oppure Ctrl+C)."), flush=True)
    webbrowser.open(url)
    try:
        while time.time() - ultimo[0] < 180:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


AIUTO_IT = """Archivio materiali (personale/catalogo.csv): pagina locale per cercare, modificare, aggiungere e togliere articoli.

Uso:   python3 catalogo.py

Si apre una pagina nel browser, visibile solo da questo computer (127.0.0.1).
Prima di ogni salvataggio la versione precedente viene copiata in personale/backup_catalogo/.
Il file resta un CSV (separatore ;) che si apre anche con LibreOffice o Excel: QET Toolkit legge lo stesso file.
Serve solo Python 3.8 o successivo, nessuna libreria da installare. Scritto con l'aiuto di Claude (Anthropic)."""

if __name__ == "__main__":
    if "--help" in sys.argv or "-h" in sys.argv:
        print(AIUTO_IT if lingua.lingua() == "it" else __doc__)
    else:
        servi()
