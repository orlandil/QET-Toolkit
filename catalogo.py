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
import json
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
TIENI_BACKUP = 30


def leggi():
    """(columns, rows, time of the file). Without a personal catalogue the sample one is shown: saving creates yours."""
    f = FILE if FILE.exists() else ESEMPIO
    if not f.exists():
        return list(COLONNE_BASE), [], None
    dati, data = f.read_bytes(), str(f.stat().st_mtime_ns) if f == FILE else None     # as text: the number would be too large for JavaScript
    try:
        t = dati.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = dati.decode("cp1252", "replace")
    prima = t.split("\n", 1)[0]
    r = list(csv.reader(t.splitlines(), delimiter=max(";,\t", key=prima.count)))
    if not r:
        return list(COLONNE_BASE), [], data
    col = [c.strip() for c in r[0]]
    righe = [(x + [""] * len(col))[:len(col)] for x in r[1:] if any(c.strip() for c in x)]
    return col, righe, data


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
            pulite.append(x)
    PERSONALE.mkdir(exist_ok=True)
    if FILE.exists():
        BACKUP.mkdir(exist_ok=True)
        (BACKUP / time.strftime("catalogo_%Y%m%d_%H%M%S.csv")).write_bytes(FILE.read_bytes())
        for vecchio in sorted(BACKUP.glob("catalogo_*.csv"))[:-TIENI_BACKUP]:
            vecchio.unlink()
    tmp = FILE.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8-sig", newline="") as d:
        w = csv.writer(d, delimiter=";", lineterminator="\r\n")
        w.writerow([c.strip() for c in col])
        w.writerows(pulite)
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
body{max-width:none;font-size:14px;line-height:1.4;padding:0 20px 40px}
header{position:sticky;top:0;z-index:3;background:var(--f);padding:0 0 10px}
.riga{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px}
input[type=search]{min-width:320px}#filtri select{max-width:230px;margin-right:6px}button{padding:7px 13px}button.p{padding:8px 16px}
#stato{color:var(--s)}#stato.attento{color:var(--e);font-weight:600}
main table{margin-top:6px;background:var(--c1);border-radius:10px}
th,td{border:1px solid var(--b);padding:4px 7px}
th{background:var(--es);color:var(--t);position:sticky;top:var(--alto,96px);z-index:2;cursor:pointer;white-space:nowrap;user-select:none}
th .verso{color:var(--s);font-size:11px}
td[contenteditable]{min-width:60px;outline:none}
td[contenteditable]:focus{background:var(--c2);box-shadow:inset 0 0 0 2px var(--a)}
tr.cambiata td{background:color-mix(in srgb,var(--i) 14%,var(--c1))}
tr.nuova td{background:color-mix(in srgb,var(--v) 16%,var(--c1))}
tr.doppia td.cod{color:var(--e);font-weight:600}
td.vuoto{background:color-mix(in srgb,var(--e) 18%,var(--c1))}
td.st{width:1%;text-align:center}td.st button{padding:1px 7px}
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
  <p class="nota">Clic su una cella per modificarla · la stella mette l'articolo tra i preferiti, che stanno in cima · clic sull'intestazione per ordinare · il codice in rosso è doppio (stesso codice e stessa marca) ·
  prima di ogni salvataggio la versione precedente va in personale/backup_catalogo.</p>
</main>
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
let COL = [], R = [], DATA = null, sporco = false, ordine = null, quanti = 200, prossimo = 1, segno = null, P = new Set();
const pref = r => P.has(r.v[iCod].trim());
const $ = id => document.getElementById(id);
const pos = nome => COL.findIndex(c => c.toLowerCase().includes(nome));
let iCod, iDes, iMar, iObs;
const VISTE = ["codice", "descrizione", "produttore", "fornitore", "simbolo", "famiglia", "tipologia"];
const FILTRI = ["produttore", "famiglia", "tipologia", "fornitore"];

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
  iCod = Math.max(0, pos("codice")); iDes = pos("descriz"); iMar = pos("produttore"); iObs = pos("obsolet");
  $("obsl").hidden = iObs < 0;
  sporco = false; $("salva").disabled = true;
  stato(R.length + " articoli");
  filtri(); disegna();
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
function doppi() {
  const n = new Map();
  for (const r of R) { const k = (r.v[iCod] + "|" + (iMar >= 0 ? r.v[iMar] : "")).trim().toLowerCase(); if (r.v[iCod].trim()) n.set(k, (n.get(k) || 0) + 1); }
  return n;
}
function scelti() {
  const parole = $("cerca").value.toLowerCase().split(/\s+/).filter(Boolean);
  const sel = [...$("filtri").querySelectorAll("select")].filter(s => s.value);
  const obs = $("obs").checked, solo = $("solopref").checked;
  let v = R.filter(r => r.stato === "nuova" || (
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
  const tr = document.createElement("tr"); tr.append(document.createElement("th"));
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
      const k = r.v[iCod].trim(), si = !P.has(k);
      try { await chiedi("preferito", {codice: k, si}); si ? P.add(k) : P.delete(k); [...c.rows].forEach(t => t.segna()); }
      catch (e) { stato("Preferito non salvato: " + e.message, true); }
    };
    segna(); tr.segna = segna; st.append(sb); tr.append(st);
    for (const i of vis) {
      const td = document.createElement("td"); if (i === iCod) td.classList.add("cod");
      try { td.contentEditable = "plaintext-only"; } catch (e) { td.contentEditable = "true"; }
      td.textContent = r.v[i]; if (i === iCod && !r.v[i].trim()) td.classList.add("vuoto");
      td.oninput = () => { r.v[i] = td.innerText.replace(/\s+/g, " "); if (!r.stato) { r.stato = "cambiata"; tr.className = "cambiata"; } cambia(); };
      td.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); td.blur(); } };
      td.onblur = () => { if (i === iCod) segna(); if (i === iCod || i === iMar) segnadoppi(); };
      tr.append(td);
    }
    const az = document.createElement("td"); az.className = "az";
    const d = document.createElement("button"); d.textContent = "Copia"; d.title = "Nuovo articolo uguale a questo";
    d.onclick = () => { nuovo(r.v.slice()); };
    const x = document.createElement("button"); x.textContent = "Togli"; x.title = "Togli l'articolo dall'archivio";
    x.onclick = () => { if (confirm("Togliere " + (r.v[iCod] || "questo articolo") + " dall'archivio?")) { R = R.filter(z => z !== r); cambia(); filtri(); disegna(); } };
    az.append(d, " ", x); tr.append(az); c.append(tr);
  }
  const a = $("altri"); a.textContent = "";
  a.append(document.createTextNode(Math.min(quanti, v.length) + " di " + v.length + " articoli trovati (" + R.length + " in archivio) "));
  if (v.length > quanti) { const b = document.createElement("button"); b.textContent = "Mostra altri 200"; b.onclick = () => { quanti += 200; disegna(); }; a.append(b); }
  document.documentElement.style.setProperty("--alto", document.querySelector("header").offsetHeight + "px");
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
    DATA = j.data; sporco = false; R.forEach(r => r.stato = ""); R = R.filter(r => r.v.some(x => x.trim()));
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
    if (t && !confirm("In Excel mancano " + t + " articoli: " + j.tolte.slice(0, 8).join(", ") + (t > 8 ? "…" : "") + ".\nLi tolgo anche dall'archivio?")) return stato("Non ho importato nulla.", sporco);
    if (!t && !j.nuove && !j.cambiate) { segno = j.segno; j.righe.forEach((r, n) => R[n].x = r.x); return stato("Nessuna modifica trovata: hai salvato la tabella in Excel?", sporco); }
    const prima = new Map(R.filter(r => r.stato).map(r => [r.v.join("\t"), r.stato]));
    segno = j.segno; R = j.righe.map(r => ({id: prossimo++, v: r.v, x: r.x, stato: r.stato || prima.get(r.v.join("\t")) || ""}));
    cambia(); filtri(); disegna();
    stato("Importati: " + j.nuove + " nuovi, " + j.cambiate + " cambiati, " + t + " tolti. Controlla e premi Salva.", true);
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
