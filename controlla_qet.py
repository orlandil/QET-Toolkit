#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (C) 2026 gli autori di QET Toolkit. SPDX-License-Identifier: GPL-2.0-or-later
"""Controllo e correzione di uno schema QElectroTech (.qet). Linux e Windows.

Uso:   python3 controlla_qet.py schema.qet
       python3 controlla_qet.py                      (pagina di avvio: apri uno schema, nuovo progetto, catalogo)
       python3 controlla_qet.py schema.qet --rapporto (solo rapporto, senza correzioni)

Lo schema originale non viene MAI modificato: le correzioni scelte finiscono in una
copia "<nome>_controllo.qet", sempre la stessa. Accanto allo schema viene scritto "<nome>_controllo.html".
Serve solo Python 3.8 o successivo, nessuna libreria da installare.
La cartella dati e il file dizionario_it_en.txt.gz devono stare nella stessa cartella di questo programma.
"""
import base64
import bisect
import collections
import copy
import csv
import gzip
import hashlib
import html
import http.server
import io
import json
import math
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
import xml.parsers.expat
import xml.etree.ElementTree as ET
from pathlib import Path

import blocco
import catalogo as archivio
import genera_plc
import nuovo_progetto
import tabella_excel

# ---------------- DATI MODIFICABILI ----------------
# Tabelle, parole e abitudini stanno in file CSV, non qui:
#   dati/        valori generici, uguali per tutti
#   personale/   le tue versioni: se un file c'è anche qui, vince questo
# Si cambiano dalla scheda "Dati" della pagina, oppure con Excel o LibreOffice.
QUI = Path(__file__).resolve().parent
DATI, PERSONALE = QUI / "dati", QUI / "personale"
# file: (titolo, colonne, {colonna: "n" numero obbligatorio, "n?" facoltativo, "t" testo obbligatorio, [valori ammessi]})
SCHEMI = {
    "protezioni_motore": ("Termiche e salvamotori", "kW;Min A;Max A;Avviamento;Scritta vicina;Nota", {"kW": "n", "Min A": "n", "Max A": "n", "Avviamento": ["diretto", "stella-triangolo"]}),
    "fusibili": ("Fusibili", "Apparecchio;Tensione V;Valore;Unita;Fusibile A;Nota", {"Apparecchio": "t", "Tensione V": "n?", "Valore": "n", "Unita": ["kW", "W", "VA", "A"], "Fusibile A": "n"}),
    "portata_fili": ("Portata dei fili", "Sezione mm2;Portata A;Nota", {"Sezione mm2": "n", "Portata A": "n"}),
    "impostazioni": ("Impostazioni", "Voce;Valore;Spiegazione", {"Voce": "t", "Valore": "t"}),
    "controlli": ("Controlli attivi", "Controllo;Attivo;Spiegazione", {"Controllo": "t", "Attivo": ["si", "no"]}),
    "parole": ("Parole", "Tipo;Parola;Diventa", {"Tipo": ["marca", "sinonimi", "frase", "corretta", "preferita"], "Parola": "t"}),
    "pagine": ("Pagine", "Tipo;Testo;Unita", {"Tipo": ["esclusa", "morsettiere", "copertina", "ordine"], "Testo": "t"}),
    "sigle_standard": ("Sigle standard", "Simbolo contiene;Morsetti minimi;Regola;Sigla;Descrizione", {"Simbolo contiene": "t", "Morsetti minimi": "n?", "Regola": ["inizia con", "contiene"], "Sigla": "t"}),
    "moduli_plc": ("Moduli PLC", "Codice;Marca;Descrizione;Tipo;Canali;Pin;Passo;Alimentazioni;Fonte pin", {"Codice": "t", "Tipo": ["DI", "DO", "AI", "AO"], "Canali": "n", "Pin": "t", "Passo": "n?"}),
}
NOTA_CSV = re.compile(r'\s*"?#')          # righe di spiegazione nei file CSV: il programma le salta
A_RIGHE = ("impostazioni", "controlli")     # qui il file personale può contenere solo le righe cambiate
REGOLE = {}
POTENZIALI_COMUNI = TITOLO_MORSETTIERE = TITOLI_ESCLUSI = None      # calcolati da carica_regole
PORTATA, TAGLIE, PAROLE_TECNICHE, PAROLE_PREFERITE = {}, [], set(), set()
# Numeri di filo da considerare "non compilati".
FILO_VUOTO = {"", "_"}
# Simboli che di norma non hanno sigla (parola nel percorso del simbolo).
SENZA_SIGLA = re.compile(r"terre|earth|diode|scherm|ecran|network_supplies|/plc/", re.I)
# ----------------------------------------------------

SENZA_NOME = "(SENZA NOME)"
CODA = "_controllo"           # la copia di lavoro è <nome>_controllo.qet
# Indirizzi PLC. Siemens (I0.0, %Q1.7, E0.0, A0.0) si riconoscono ovunque. Omron CJ/CP (0.00, 100.15) e NX (I001, Q15000,
# AI109) somigliano a tarature e sigle: valgono solo sui simboli del PLC (vedi Simbolo.indirizzi).
IND_SIEMENS = re.compile(r"^%?[IQEA]\d+\.[0-7]$")
IND_OMRON = re.compile(r"^(\d{1,4}\.(0\d|1[0-5])|[IQ]\d{3,5}|A[IQO]\d{1,5})$")
RISERVA = re.compile(r"^\W*(RISERVA|SCORTA|LIBERO|SPARE)\b", re.I)
GENERATA = re.compile(r"^MORSETTIERA (.+?)(?: \(\d+/\d+\))? - GENERATA$")
# simboli creati da genera_plc.py, dentro la categoria "plc" (o plc_2, plc_3... se la prima è ancora in uso)
SIMBOLO_PLC = re.compile(r"import/plc(_\d+)?/(canale|modulo)_\w+\.elmt$")
PAGINA_PLC = re.compile(r"import/plc(_\d+)?/(canale_(di|do|ai|ao)(_pin_lungo)?|modulo_\w+|campo_d[io](_lungo)?|morsetto|potenziale|alimentazione|01coming_arrow|02going_arrow)\.elmt$")
CATEGORIA_PLC = re.compile(r"plc(_\d+)?$")
FORMATO_PAGINA = {"title", "order", "folio", "cols", "colsize", "rows", "rowsize", "displaycols", "displayrows", "height", "version"}
TAG_XML = re.compile(rb"<[^\s/>]+(?:\s+[^\s=]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*\s*(/?)>")
RIMANDI = ("next_report", "previous_report")
NOME = "QET Toolkit"
ERR, ATT, INFO = "errore", "attenzione", "info"


def num(s):
    """Numero di filo senza spazi e senza note tra parentesi, es. '11001 (CHA GIALLO)'."""
    return re.sub(r"\s*\(.*?\)\s*", "", s or "").strip()


def testo_html(s):
    s = re.sub(r"<style.*?</style>", " ", s or "", flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def numero(t):
    return float(str(t).strip().replace(",", "."))


def controlla_righe(nome, righe, inizio=2):
    """Lista degli errori trovati nelle righe di una tabella. inizio: numero della prima riga di dati nel file."""
    err, chiavi = [], set()
    for n, x in enumerate(righe, inizio):
        for col, tipo in SCHEMI[nome][2].items():
            v = x.get(col, "")
            if isinstance(tipo, list):
                if v not in tipo:
                    err.append("riga %d, %s: \"%s\" non va bene, scrivi %s" % (n, col, v, " oppure ".join(tipo)))
            elif not v:
                if tipo != "n?":
                    err.append("riga %d: manca %s" % (n, col))
            elif tipo != "t":
                try:
                    if not 0 <= numero(v) < 1e9:
                        raise ValueError
                except ValueError:
                    err.append("riga %d, %s: \"%s\" non è un numero valido" % (n, col, v))
        if nome in A_RIGHE:
            k = x.get("Voce") or x.get("Controllo")
            if k in chiavi:
                err.append("riga %d: %s è scritto due volte" % (n, k))
            chiavi.add(k)
        if nome == "protezioni_motore" and not err and numero(x["Min A"]) > numero(x["Max A"]):
            err.append("riga %d: il minimo è più alto del massimo" % n)
        if nome == "moduli_plc" and not err and len(x["Pin"].split()) != numero(x["Canali"]):
            err.append("riga %d: %d pin per %s canali" % (n, len(x["Pin"].split()), x["Canali"]))
        if nome in ("pagine", "sigle_standard"):
            try:
                re.compile(x.get("Testo") or x.get("Simbolo contiene") or "")
            except re.error:
                err.append("riga %d: testo di ricerca non valido" % n)
    return err


def spiegazioni(nome):
    """Righe # in testa a dati/<nome>.csv: {"testo": [frasi], "colonne": {colonna: come si compila}}. Le mostra anche la scheda Dati."""
    r = {"testo": [], "colonne": {}}
    for x in (DATI / (nome + ".csv")).read_text(encoding="utf-8-sig").splitlines():
        if NOTA_CSV.match(x):
            x = x.strip().strip('";,').lstrip("# ").strip()
            k, _, v = x.partition(": ")
            if k in SCHEMI[nome][1].split(";"):
                r["colonne"][k] = v
            elif x:
                r["testo"].append(x)
    return r


def leggi_tabella(f, nome):
    dati = f.read_bytes()
    try:
        t = dati.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = dati.decode("cp1252", "replace")
    linee = t.splitlines()
    note = sum(1 for x in linee if NOTA_CSV.match(x))
    linee = [x for x in linee if not NOTA_CSV.match(x)] or [""]
    prima = linee[0]
    righe = [r for r in csv.reader(linee, delimiter=max(";,\t", key=prima.count)) if any(x.strip() for x in r)]
    testa, voluta = [x.strip() for x in righe[0]] if righe else [], SCHEMI[nome][1].split(";")
    if testa[:len(voluta)] != voluta:
        raise ValueError("la prima riga deve essere %s" % ";".join(voluta))
    v = [dict(zip(voluta, [x.strip() for x in r] + [""] * len(voluta))) for r in righe[1:]]
    err = controlla_righe(nome, v, 2 + note)
    if err:
        raise ValueError("; ".join(err[:5]))
    return v


def tabella(nome, solo_generica=False):
    f, mio = DATI / (nome + ".csv"), PERSONALE / (nome + ".csv")
    try:
        g = leggi_tabella(f, nome)
        if solo_generica or not mio.exists():
            return g
        f = mio
        m = leggi_tabella(f, nome)
    except (OSError, ValueError) as e:
        raise ValueError("%s/%s: %s" % (f.parent.name, f.name, e))
    if nome not in A_RIGHE:
        return m
    k = SCHEMI[nome][1].split(";")[0]
    mie = {x[k]: x for x in m}
    strane = set(mie) - {x[k] for x in g}
    if strane:
        raise ValueError("%s/%s: voce sconosciuta: %s" % (f.parent.name, f.name, ", ".join(sorted(strane))))
    return [dict(x, **{c: v for c, v in mie.get(x[k], {}).items() if v and c != "Spiegazione"}) for x in g]


def salva_tabella(nome, righe):
    """Scrive la versione personale. La precedente resta come .bak."""
    if nome not in SCHEMI:
        raise ValueError("tabella sconosciuta")
    col = SCHEMI[nome][1].split(";")
    righe = [{c: " ".join(str(x.get(c, "")).split()) for c in col} for x in righe]
    righe = [x for x in righe if any(x.values())]
    err = controlla_righe(nome, righe)
    if err:
        raise ValueError("non salvato. " + "; ".join(err[:5]))
    f, vecchio = PERSONALE / (nome + ".csv"), None
    PERSONALE.mkdir(exist_ok=True)
    if f.exists():
        vecchio = f.read_bytes()
        f.with_suffix(".bak").write_bytes(vecchio)
    with open(f, "w", encoding="utf-8-sig", newline="") as d:
        d.writelines(x + "\r\n" for x in (DATI / (nome + ".csv")).read_text(encoding="utf-8-sig").splitlines() if NOTA_CSV.match(x))
        w = csv.writer(d, delimiter=";")
        w.writerow(col)
        w.writerows([x[c] for c in col] for x in righe)
    try:
        carica_regole()
    except ValueError:
        if vecchio is None:
            f.unlink()
        else:
            f.write_bytes(vecchio)
        carica_regole()
        raise


def posizione_quadro(p):
    """Dalla scheda Morsettiere: la posizione scelta diventa quella del quadro per tutti gli schemi. Cambia solo quella voce."""
    p = str(p).strip().lstrip("+")
    if not p or re.search(r"[\s*;]", p):
        raise ValueError("posizione non valida")
    f = PERSONALE / "impostazioni.csv"
    v = [x for x in (leggi_tabella(f, "impostazioni") if f.exists() else []) if x["Voce"] != "posizioni_quadro"]
    salva_tabella("impostazioni", v + [dict(next(x for x in tabella("impostazioni", True) if x["Voce"] == "posizioni_quadro"), Valore=p)])
    return "D'ora in poi +%s sta sopra in tutti gli schemi, quando la scelta è automatica e la morsettiera non ha una sua posizione." % p


def ripristina_tabella(nome):
    if nome not in SCHEMI:
        raise ValueError("tabella sconosciuta")
    f = PERSONALE / (nome + ".csv")
    if f.exists():
        f.replace(f.with_suffix(".bak"))
    carica_regole()


def carica_regole():
    global POTENZIALI_COMUNI, TITOLO_MORSETTIERE, TITOLI_ESCLUSI
    T = {n: tabella(n) for n in SCHEMI}
    imp = {x["Voce"]: x["Valore"] for x in T["impostazioni"]}
    testuali = ("taglie_commerciali", "potenziali_comuni", "posizioni_quadro")
    R = {}
    try:
        for k, v in imp.items():
            R[k] = v if k in testuali or k.startswith("plc_") else numero(v)
        taglie = sorted(numero(x) for x in imp["taglie_commerciali"].split())
    except ValueError:
        raise ValueError("impostazioni: il valore di %s non è un numero" % k)
    if not taglie or min(R[k] for k in ("tensione_trifase", "tensione_monofase", "cos_fi", "rendimento_alimentatori")) <= 0:
        raise ValueError("impostazioni: tensioni, cos_fi, rendimento e taglie devono essere maggiori di zero")
    R["controlli"] = {x["Controllo"]: x["Attivo"] == "si" for x in T["controlli"]}
    R["motori"] = [(numero(x["kW"]), numero(x["Min A"]), numero(x["Max A"]), x["Avviamento"], x["Scritta vicina"]) for x in T["protezioni_motore"]]
    R["fusibili"] = [(x["Apparecchio"].lower(), numero(x["Tensione V"]) if x["Tensione V"] else None, numero(x["Valore"]), x["Unita"], numero(x["Fusibile A"])) for x in T["fusibili"]]
    R["marche"] = [x["Parola"].upper() for x in T["parole"] if x["Tipo"] == "marca"]
    R["sinonimi_da_uniformare"] = [[w.strip().upper() for w in x["Parola"].split("|") if w.strip()] for x in T["parole"] if x["Tipo"] == "sinonimi"]
    R["frasi_sbagliate"] = [(x["Parola"], x["Diventa"]) for x in T["parole"] if x["Tipo"] == "frase" and x["Diventa"]]
    pag = {k: [x["Testo"] for x in T["pagine"] if x["Tipo"] == k] for k in ("esclusa", "morsettiere", "ordine")}
    R["standard_ordine_pagine"] = pag["ordine"]
    R["copertina"] = [(x["Testo"], x["Unita"]) for x in T["pagine"] if x["Tipo"] == "copertina"]
    R["sigle_standard"] = [(x["Simbolo contiene"], int(numero(x["Morsetti minimi"] or 0)), x["Regola"], x["Sigla"].upper(), x["Descrizione"]) for x in T["sigle_standard"]]
    # tutto letto senza errori: da qui in poi si cambia
    REGOLE.clear()
    REGOLE.update(R)
    POTENZIALI_COMUNI = re.compile("^(%s)$" % "|".join(re.escape(x).replace(r"\*", ".*") for x in imp["potenziali_comuni"].split()), re.I)
    TITOLO_MORSETTIERE = re.compile("|".join(pag["morsettiere"]) or "(?!)", re.I)
    TITOLI_ESCLUSI = re.compile("|".join(pag["esclusa"]) or "(?!)", re.I)
    PORTATA.clear()
    PORTATA.update({numero(x["Sezione mm2"]): numero(x["Portata A"]) for x in T["portata_fili"]})
    TAGLIE[:] = taglie
    for ins, tipo in ((PAROLE_TECNICHE, "corretta"), (PAROLE_PREFERITE, "preferita")):
        ins.clear()
        ins.update(x["Parola"].lower() for x in T["parole"] if x["Tipo"] == tipo)


def file_personale(nome):
    """File scritti dal programma: stanno in personale/. Quelli delle versioni precedenti vengono copiati lì."""
    f = PERSONALE / nome
    if not f.exists() and (QUI / nome).exists():
        PERSONALE.mkdir(exist_ok=True)
        f.write_bytes((QUI / nome).read_bytes())
    return f


CATALOGO = {"quando": None, "voci": []}


def catalogo(esempio=False):
    """Voci di personale/catalogo.csv: codice, descrizione, produttore, fornitore, simbolo. esempio: se non c'è, usa il catalogo di esempio."""
    f = file_personale("catalogo.csv")
    if esempio and not f.exists():
        f = archivio.ESEMPIO
    try:
        quando = (str(f), f.stat().st_mtime_ns)
    except OSError:
        CATALOGO.update(quando=None, voci=[])
        return []
    if quando != CATALOGO["quando"]:
        dati = f.read_bytes()
        try:
            t = dati.decode("utf-8-sig")
        except UnicodeDecodeError:
            t = dati.decode("cp1252", "replace")
        prima = t.split("\n", 1)[0]
        righe = csv.reader(t.splitlines(), delimiter=max(";,\t", key=prima.count))
        nomi = {"designation": "codice|articolo|code", "description": "descriz|description", "manufacturer": "produttore|marca|costruttore",
                "supplier": "fornitore|supplier", "simbolo": "simbolo|tipo|famiglia"}
        testa = [x.strip().lower() for x in next(righe, [])]
        dove = {k: next((i for i, x in enumerate(testa) if re.search(v, x)), None) for k, v in nomi.items()}
        voci = []
        if dove["designation"] is not None:
            for x in righe:
                v = {k: x[i].strip() if i is not None and i < len(x) else "" for k, i in dove.items()}
                if v["designation"]:
                    voci.append(v)
        CATALOGO.update(quando=quando, voci=voci)
    return CATALOGO["voci"]


def cerca_catalogo(t, quanti=40):
    parole = t.lower().split()
    r, n = [], 0
    for v in catalogo(True):
        testo = " ".join(v.values()).lower()
        if all(p in testo for p in parole):
            n += 1
            if len(r) < quanti:
                r.append(v)
    return r, n


def aggiungi_catalogo(righe):
    """Aggiunge articoli al catalogo. Tiene tutte le colonne del file (anche quelle che il controllo non usa)."""
    f = file_personale("catalogo.csv")
    campi = ("designation", "description", "manufacturer", "supplier", "simbolo")
    nomi = {"designation": "codice|articolo|code", "description": "descriz|description", "manufacturer": "produttore|marca|costruttore",
            "supplier": "fornitore|supplier", "simbolo": "simbolo|tipo|famiglia"}
    testa, tab = ["Codice", "Descrizione", "Produttore", "Fornitore", "Simbolo"], []
    if f.exists():
        dati = f.read_bytes()
        try:
            t = dati.decode("utf-8-sig")
        except UnicodeDecodeError:
            t = dati.decode("cp1252", "replace")
        r = list(csv.reader(t.splitlines(), delimiter=max(";,\t", key=t.split("\n", 1)[0].count)))
        if r:
            testa, tab = [x.strip() for x in r[0]], [x + [""] * (len(r[0]) - len(x)) for x in r[1:] if any(c.strip() for c in x)]
    basso = [x.lower() for x in testa]
    dove = {k: next((i for i, x in enumerate(basso) if re.search(v, x)), None) for k, v in nomi.items()}
    if dove["designation"] is None:
        raise ValueError("nel catalogo manca la colonna del codice")
    if dove["simbolo"] is None or dove["simbolo"] == dove["designation"]:
        testa.append("Simbolo")
        dove["simbolo"] = len(testa) - 1
        tab = [x + [""] for x in tab]
    val = lambda x, k: x[dove[k]].strip() if dove[k] is not None and dove[k] < len(x) else ""
    gia = {(val(x, "designation").lower(), val(x, "manufacturer").lower()): x for x in tab}
    n, nuove = 0, set()
    for v in righe:
        v = {k: str(v.get(k, "")).strip() for k in campi}
        k = (v["designation"].lower(), v["manufacturer"].lower())
        if v["designation"] and k not in gia:
            x = [""] * len(testa)
            for c in campi:
                if dove[c] is not None:
                    x[dove[c]] = v[c]
            gia[k] = x
            nuove.add(k)
            tab.append(x)
            n += 1
        elif k in nuove and v["simbolo"] and gia[k][dove["simbolo"]] and not adatto(gia[k][dove["simbolo"]], v["simbolo"]):
            gia[k][dove["simbolo"]] += "," + v["simbolo"]     # stesso codice, altro simbolo ammesso
    if n:
        PERSONALE.mkdir(exist_ok=True)
        if f.exists():
            f.with_suffix(".bak").write_bytes(f.read_bytes())
        with open(f, "w", encoding="utf-8-sig", newline="") as d:
            w = csv.writer(d, delimiter=";", lineterminator="\r\n")
            w.writerow(testa)
            w.writerows(tab)
    return n


def adatto(simbolo, componente):
    """Il tipo scritto nel catalogo (parole separate da virgola) compare nel simbolo dello schema?"""
    v = [x.strip().lower() for x in simbolo.split(",") if x.strip()]
    return not v or any(x in componente.lower() for x in v)


class Unione:
    def __init__(self):
        self.p = {}

    def trova(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def unisci(self, a, b):
        self.p[self.trova(a)] = self.trova(b)


class Simbolo:
    def __init__(self, pag, e, d):
        self.xml = e
        self.pag, self.uuid, self.tipo_file = pag, e.get("uuid"), e.get("type", "")
        self.x, self.y = float(e.get("x", 0)), float(e.get("y", 0))
        self.giri = int(float(e.get("orientation") or 0))
        self.tipo = (d.get("link_type") if d is not None else None) or "simple"
        kind = {}
        self.nome = self.tipo_file.split("/")[-1].replace(".elmt", "")
        def_t = []
        if d is not None:
            kind = {k.get("name"): (k.text or "") for k in d.iter("kindInformation")}
            n = {x.get("lang"): x.text for x in d.findall("names/name")}
            self.nome = n.get("it") or n.get("en") or next(iter(n.values()), None) or self.nome
            def_t = d.findall("description/terminal")
        self.sottotipo, self.stato = kind.get("type", ""), kind.get("state", "")
        self.info = {i.get("name"): (i.text or "") for i in e.iter("elementInformation")}
        self.sigla = self.info.get("label", "").strip()
        self.testi = [(t.text or "").strip() for t in e.findall("dynamic_texts/dynamic_elmt_text/text")]
        self.vuole_sigla = any(t.text == "label" for t in e.iter("info_name"))
        self.link = [k.get("uuid") for k in e.findall("links_uuids/link_uuid")]
        self.term = []
        for t in e.findall("terminals/terminal"):
            tx, ty = float(t.get("x")), float(t.get("y"))
            m = min(def_t, default=None,
                    key=lambda q: math.dist((tx, ty), (float(q.get("x")), float(q.get("y")))))
            ax, ay = tx, ty
            for _ in range(self.giri % 4):
                ax, ay = -ay, ax
            self.term.append(dict(id=t.get("id"), uuid=m.get("uuid") if m is not None else None,
                                  nome=(m.get("name") or "") if m is not None else "",
                                  x=round(self.x + ax, 1), y=round(self.y + ay, 1)))

    @property
    def gruppi(self):
        """Coppie (monte, valle) dei morsetti di un apparecchio passante, es. fusibile o contatto."""
        n = len(self.term)
        if n < 2 or n % 2:
            return []
        for a, b in ((("x", "y"), ("y", "x")) if self.giri % 2 else (("y", "x"), ("x", "y"))):
            v = sorted(range(n), key=lambda k: self.term[k][a])
            su, giu = v[:n // 2], v[n // 2:]
            if self.term[su[-1]][a] < self.term[giu[0]][a]:
                su.sort(key=lambda k: self.term[k][b])
                giu.sort(key=lambda k: self.term[k][b])
                if all(abs(self.term[i][b] - self.term[j][b]) < 1 for i, j in zip(su, giu)):
                    return list(zip(su, giu))
        return []

    @property
    def e_plc(self):
        """Modulo o canale di un PLC?"""
        return (self.sottotipo == "plc" or "/plc/" in self.tipo_file.lower() or "plc_address" in self.info
                or bool(re.search(r"\bPLC\b", self.nome, re.I))
                or any(re.match(r"^(CJ[12][WMG]|CP[12][A-Z]|NX)-?[A-Z0-9]", x) for x in self.testi + [self.info.get("designation", "")]))

    def e_indirizzo(self, t):
        return bool(IND_SIEMENS.match(t) or self.e_plc and IND_OMRON.match(t))

    @property
    def indirizzi(self):
        """Indirizzi PLC scritti sul simbolo, senza il % iniziale."""
        plc = self.e_plc
        return [t.lstrip("%") for t in self.testi if IND_SIEMENS.match(t) or plc and IND_OMRON.match(t)]

    @property
    def riserva(self):
        """Canale PLC di riserva: lo dice la funzione del canale oppure la scritta sotto (pagine di genera_plc.py)."""
        if self.tipo != "slave" or not self.e_plc:
            return False
        for k in ("plc_function", "function"):
            if self.info.get(k, "").strip():
                return bool(RISERVA.match(self.info[k].strip()))
        return any(abs(float(i.get("x") or 0) + 40 - self.x) < 20 and float(i.get("y") or 0) > self.y and RISERVA.match(testo_html(i.get("text")))
                   for i in self.pag.xml.findall("inputs/input"))

    @property
    def pos(self):
        r, c = int((self.y - 25) // self.pag.hr), int((self.x - 25) // self.pag.wc)
        return "%s-%s%d" % (self.pag.folio, chr(65 + max(0, min(25, r))), max(0, c))

    @property
    def descr(self):
        return "%s (%s)" % (self.sigla, self.nome) if self.sigla else self.nome


class Pagina:
    def __init__(self, i, d, totale=1):
        self.i, self.xml = i, d
        # numero automatico di QET: %id = posizione della pagina, %total = quante sono, %autonum = numerazione automatica.
        # "%id/%total" diventa solo il numero: le posizioni si leggono 4-D1, non 4/12-D1.
        f = re.sub(r"\s*(/|-|\bdi\b|\bof\b)\s*%total", "", d.get("folio") or "")
        for a, b in (("%id", str(i + 1)), ("%total", str(totale)), ("%autonum", d.get("auto_page_num") or "")):
            f = f.replace(a, b)
        self.folio, self.titolo = f.strip() or str(i + 1), " ".join((d.get("title") or "").split())
        self.wc, self.hr = float(d.get("colsize") or 60), float(d.get("rowsize") or 80)


def posizioni(dati, quali):
    """(inizio, fine, inizio della chiusura) degli elementi XML per cui quali(percorso dei tag, attributi) è vero.
    Un elemento vuoto (<collection/>) non ha chiusura: None."""
    pezzi, pila, via, par = [], [], [], xml.parsers.expat.ParserCreate()

    def apre(t, a):
        via.append(t)
        pila.append(par.CurrentByteIndex if quali(via, a) else None)

    def chiude(t):
        i = pila.pop()
        via.pop()
        if i is not None:
            m = TAG_XML.match(dati, i)
            pezzi.append((i, m.end(), None) if m.group(1) else (i, dati.index(b">", par.CurrentByteIndex) + 1, par.CurrentByteIndex))
    par.StartElementHandler, par.EndElementHandler = apre, chiude
    par.Parse(dati, True)
    return pezzi


def togli_elementi(dati, quali):
    for i, j, _ in reversed(posizioni(dati, quali)):
        dati = dati[:i] + dati[j:]
    return dati


def aggiungi_dentro(dati, quali, nuovo):
    """Mette nuovo in fondo al primo elemento trovato; None se non c'è."""
    v = posizioni(dati, quali)
    if not v:
        return None
    i, j, k = v[0]
    if k is not None:
        return dati[:k] + nuovo + dati[k:]
    nome = re.match(rb"<([^\s/>]+)", dati[i:j]).group(1)
    return dati[:j - 2] + b">" + nuovo + b"</" + nome + b">" + dati[j:]


class Controllo:
    def __init__(self, percorso, standard=False):
        if not REGOLE:
            carica_regole()
        self.con_standard = standard
        self.file = Path(percorso)
        self.dati = self.file.read_bytes()
        self.root = ET.fromstring(self.dati)
        if self.root.tag != "project":
            raise ValueError("non sembra un progetto QElectroTech")
        self.esiti, self.proposte, self.note = [], [], []
        self.defs = {}
        c = self.root.find("collection")
        if c is not None:
            self._collezione(c, "embed:/")
        pp = self.root.findall("diagram")
        self.pagine = [Pagina(i, d, len(pp)) for i, d in enumerate(pp)]
        self.simboli, self.fili, self.persi = {}, [], 0
        for p in self.pagine:
            per_id = {}
            for e in p.xml.findall("elements/element"):
                s = Simbolo(p, e, self.defs.get(e.get("type")))
                self.simboli[s.uuid] = s
                for k, t in enumerate(s.term):
                    per_id[t["id"]] = (s.uuid, k)
            for c in p.xml.findall("conductors/conductor"):
                a, b = self._capo(c, "1", per_id), self._capo(c, "2", per_id)
                if a is None or b is None:
                    self.persi += 1
                    continue
                self.fili.append((p, c.get("num") or "", a, b, c))
        self.fili_di = collections.defaultdict(list)
        for f in self.fili:
            self.fili_di[f[2]].append(f)
            self.fili_di[f[3]].append(f)
        self._canali_plc()

    def _canali_plc(self):
        """Nelle pagine PLC per QET 0.100 i canali non sono collegati al modulo (QET disegnerebbe i rimandi sopra il
        riepilogo): qui li lega la sigla, solo in memoria. self.canali_sciolti: modulo -> suoi canali."""
        self.canali_sciolti, per = collections.defaultdict(list), {}
        plc = [s for s in self.simboli.values() if s.sigla and SIMBOLO_PLC.search(s.tipo_file)]
        for s in plc:
            if s.tipo == "master":
                per.setdefault(s.sigla, s)
        for s in plc:
            if s.tipo == "slave" and not s.link and s.sigla in per:
                m = per[s.sigla]
                s.link.append(m.uuid)
                m.link.append(s.uuid)
                self.canali_sciolti[m.uuid].append(s)

    def _collezione(self, c, p):
        for x in c:
            q = p + "/" + (x.get("name") or "")
            if x.tag == "category":
                self._collezione(x, q)
            elif x.tag == "element":
                self.defs[q] = x.find("definition")

    def _capo(self, c, n, per_id):
        t, el = c.get("terminal" + n), c.get("element" + n)
        if el and el in self.simboli:
            for k, q in enumerate(self.simboli[el].term):
                if q["uuid"] == t:
                    return (el, k)
        return per_id.get(t)

    def segna(self, grav, gruppo, dove, cosa):
        self.esiti.append((grav, gruppo, dove, cosa))

    def proponi(self, gruppo, dove, cosa, prima, dopo, modifiche, scelta=False, nota=""):
        """modifiche(nuovo) -> lista di (elemento, tipo, nome, valore)."""
        self.proposte.append(dict(id=len(self.proposte), gruppo=gruppo, dove=dove, cosa=cosa, prima=prima,
                                  dopo=dopo, modifiche=modifiche, scelta=scelta, nota=nota))

    def _cambia_sigla(self, s):
        def f(nuovo):
            r, trovata = [v for q in self.canali_sciolti.get(s.uuid, ()) for v in self._cambia_sigla(q)(nuovo)], False
            for i in s.xml.iter("elementInformation"):
                if i.get("name") == "label" or (i.get("name") == "formula" and (i.text or "").strip() == s.sigla and s.sigla):
                    trovata |= i.get("name") == "label"
                    r.append((i, "testo", None, nuovo))
            if not trovata:
                r.append((s.xml, "sigla", None, nuovo))
            for d in s.xml.findall("dynamic_texts/dynamic_elmt_text"):
                if (d.findtext("info_name") == "label" or s.tipo == "slave" and SIMBOLO_PLC.search(s.tipo_file)) and (d.findtext("text") or "").strip() == s.sigla:
                    r.append((d.find("text"), "testo", None, nuovo))
            return r
        return f

    def capo(self, t):
        s = self.simboli[t[0]]
        n = s.term[t[1]]["nome"]
        return "%s%s in %s" % (s.sigla or s.nome, " morsetto " + n if n else "", s.pos)

    # ---------------- controlli ----------------
    def esegui(self):
        for f in (self.sigle, self.rimandi, self.scollegati, self.numeri,
                  self.morsettiere, self.plc, self.reti, self.taglie, self.motori_e_carichi, self.inverter, self.contattori,
                  self.potenziali_pulsantiere, self.distinta, self.ortografia, self.stile, self.pagine_e_copertina, self.standard, self.dati_progetto):
            e, p = len(self.esiti), len(self.proposte)
            f()
            if not REGOLE["controlli"].get(f.__name__, True):     # spento in controlli.csv: i dati servono, gli avvisi no
                del self.esiti[e:], self.proposte[p:]
        if self.persi:
            self.segna(ATT, "Fili non leggibili", "-", "%d fili hanno un capo che non riesco a "
                       "ricostruire: non sono stati controllati." % self.persi)

    def sigle(self):
        g = "Sigle ripetute"
        per = collections.defaultdict(list)
        for s in self.simboli.values():
            if s.sigla and s.tipo in ("simple", "master") and not TITOLI_ESCLUSI.search(s.pag.titolo):
                per[s.sigla.upper()].append(s)
        for k, v in sorted(per.items()):
            if len(v) < 2:
                continue
            dove = ", ".join(s.pos for s in v)
            stesso = len({s.tipo_file for s in v}) == 1
            vicini = len({s.pag.i for s in v}) == 1 and max(abs(a.x - b.x) + abs(a.y - b.y) for a in v for b in v) < 130
            if stesso and vicini:
                self.segna(INFO, g, dove, "%s compare %d volte affiancata: normale se sono più contatti dello stesso apparecchio." % (k, len(v)))
            elif any(s.sottotipo == "coil" for s in v) and any(s.tipo == "simple" for s in v):
                self.segna(ATT, g, dove, "%s è sia su una bobina sia su un simbolo semplice: se il secondo è un suo contatto, "
                           "va usato un simbolo di contatto collegabile, altrimenti il rimando non esiste." % k)
            else:
                self.segna(ERR, g, dove, "%s è usata su %d simboli diversi: %s." % (k, len(v), "; ".join(s.nome for s in v)))
        g = "Sigle mancanti"
        morsetti = collections.defaultdict(list)
        for s in self.simboli.values():
            if s.sigla or TITOLI_ESCLUSI.search(s.pag.titolo):
                continue
            if s.tipo == "terminal":
                morsetti[s.pag.i].append(s)
            elif s.tipo == "master" or (s.tipo == "simple" and s.vuole_sigla and not SENZA_SIGLA.search(s.tipo_file)):
                vicino = next((q for q in self.simboli.values() if q.sigla and q.pag is s.pag and q.tipo_file == s.tipo_file
                               and abs(q.x - s.x) + abs(q.y - s.y) < 130), None)
                if vicino:
                    self.segna(ATT, g, s.pos, "%s senza sigla: se è il secondo contatto di %s, dagli la stessa sigla." % (s.nome, vicino.sigla))
                    self.proponi(g, s.pos, "%s: stessa sigla del contatto vicino" % s.nome, "", vicino.sigla, self._cambia_sigla(s))
                else:
                    self.segna(ERR, g, s.pos, "%s senza sigla." % s.nome)
                    self.proponi(g, s.pos, "%s: scrivi la sigla" % s.nome, "", "", self._cambia_sigla(s))
        for v in morsetti.values():
            self.segna(ATT, g, ", ".join(sorted({s.pos for s in v})), "%d morsett%s senza il nome della morsettiera." % (len(v), "o" if len(v) == 1 else "i"))

    def rimandi(self):
        for s in self.simboli.values():
            vivi = [u for u in s.link if u in self.simboli]
            if len(vivi) < len(s.link):
                self.segna(ERR, "Bobine, contatti e rimandi", s.pos, "%s è collegato a un simbolo che non esiste più." % s.descr)
            elif vivi:
                continue
            elif s.tipo == "slave":
                self.segna(ERR, "Bobine, contatti e rimandi", s.pos, ("Canale PLC senza il suo modulo (%s)." if SIMBOLO_PLC.search(s.tipo_file) else "Contatto non collegato a nessuna bobina (%s).") % (s.sigla or s.nome))
            elif s.tipo in ("next_report", "previous_report"):
                fili = sorted({num(f[1]) for k in range(len(s.term)) for f in self.fili_di[(s.uuid, k)]})
                self.segna(ERR, "Bobine, contatti e rimandi", s.pos, "Freccia di rimando pagina non collegata (filo %s)." % (", ".join(fili) or "nessuno"))
            elif s.tipo == "master" and s.sottotipo == "coil":
                self.segna(ATT, "Bobine, contatti e rimandi", s.pos, "Bobina %s senza nessun contatto collegato." % s.sigla)

    def scollegati(self):
        g = "Morsetti dei simboli senza filo"
        punti = collections.defaultdict(list)
        for s in self.simboli.values():
            for k, t in enumerate(s.term):
                punti[(s.pag.i, t["x"], t["y"])].append((s.uuid, k))
        toccano, coppie = set(), set()
        for v in punti.values():
            liberi = [t for t in v if not self.fili_di.get(t)]
            if len({t[0] for t in v}) > 1 and liberi:
                toccano.update(liberi)
                coppie.add(tuple(sorted(v)))
        for v in sorted(coppie):
            a = self.simboli[v[0][0]]
            if not TITOLI_ESCLUSI.search(a.pag.titolo):
                self.segna(ATT, g, a.pos, "Simboli a contatto ma senza filo tra loro: %s." % " / ".join(self.capo(t) for t in v))
        capolinea, riserve = collections.defaultdict(list), collections.defaultdict(list)
        for s in self.simboli.values():
            if TITOLI_ESCLUSI.search(s.pag.titolo) or not s.term:
                continue
            lib = [t for k, t in enumerate(s.term) if not self.fili_di.get((s.uuid, k)) and (s.uuid, k) not in toccano]
            if not lib:
                continue
            nomi = [t["nome"] for t in lib if t["nome"]]
            coda = " (%s)" % ", ".join(nomi) if nomi else ""
            if s.tipo == "terminal" and len(lib) < len(s.term):
                capolinea[s.sigla or "senza nome"].append(s.pos)
            elif len(lib) == len(s.term) and s.riserva:
                riserve[s.sigla or "PLC"].append((s.indirizzi or [s.pos])[0])
            elif len(lib) == len(s.term):
                grav = INFO if len(s.term) > 4 or s.tipo == "simple" else ATT
                self.segna(grav, g, s.pos, "%s: nessun filo collegato." % s.descr)
            elif len(s.term) > 6:
                self.segna(INFO, g, s.pos, "%s: %d morsetti su %d liberi%s." % (s.descr, len(lib), len(s.term), coda))
            else:
                self.segna(ATT, g, s.pos, "%s: %d morsetti su %d senza filo%s." % (s.descr, len(lib), len(s.term), coda))

        for n, v in sorted(riserve.items()):
            self.segna(INFO, g, n, "%d canal%s di riserva: %s%s." % (len(v), "e" if len(v) == 1 else "i", ", ".join(v[:16]), " e altri %d" % (len(v) - 16) if len(v) > 16 else ""))
        for n, v in sorted(capolinea.items()):
            self.segna(INFO, g, ", ".join(sorted(set(v))), "Morsettiera %s: %d morsetti con filo da un solo lato." % (n, len(v)))

    def numeri(self):
        g = "Numeri dei fili"
        diretti, estesi = Unione(), Unione()
        for p, n, a, b, _ in self.fili:
            diretti.unisci(a, b)
            estesi.unisci(a, b)
            if num(n) in FILO_VUOTO:
                self.segna(ERR, g, self.simboli[a[0]].pos, "Filo senza numero tra %s e %s." % (self.capo(a), self.capo(b)))
        for s in self.simboli.values():
            if s.tipo == "terminal":
                for k in range(1, len(s.term)):
                    estesi.unisci((s.uuid, 0), (s.uuid, k))
            if s.tipo in ("next_report", "previous_report") and s.term:
                for u in s.link:
                    if u in self.simboli and self.simboli[u].term:
                        estesi.unisci((s.uuid, 0), (u, 0))

        def gruppi(un):
            r = collections.defaultdict(lambda: collections.defaultdict(list))
            for f in self.fili:
                if num(f[1]) not in FILO_VUOTO:
                    r[un.trova(f[2])][num(f[1])].append(f)
            return r

        def elenco(q):
            return "; ".join("%s in %s" % (n, ", ".join(sorted({self.simboli[f[2][0]].pos for f in ff})[:4])) for n, ff in q.items())

        gia = set()
        for q in gruppi(diretti).values():
            if len(q) > 1:
                gia.add(frozenset(q))
                f = next(iter(q.values()))[0]
                self.segna(ERR, g, self.simboli[f[2][0]].pos, "Stesso punto elettrico con numeri diversi: %s." % elenco(q))
        est = gruppi(estesi)
        for q in est.values():
            if len(q) > 1 and frozenset(q) not in gia:
                f = next(iter(q.values()))[0]
                self.segna(ATT, g, self.simboli[f[2][0]].pos, "Il numero cambia passando da un morsetto o da un rimando pagina: %s." % elenco(q))
        reti = collections.defaultdict(dict)
        for k, q in est.items():
            for n, ff in q.items():
                if not POTENZIALI_COMUNI.match(n):
                    reti[n][k] = ff
        for n, r in sorted(reti.items()):
            if len(r) > 1:
                pos = [self.simboli[ff[0][2][0]].pos for ff in r.values()]
                self.segna(ATT, g, ", ".join(pos), "Il numero %s è usato in %d punti che nello schema non risultano collegati tra loro." % (n, len(r)))
        sp = sorted({f[1] for f in self.fili if f[1] != f[1].strip()})
        for n in sp:
            ff = [f[4] for f in self.fili if f[1] == n]
            self.proponi(g, "%d fili" % len(ff), "Toglie lo spazio in fondo", n, n.strip(), lambda v, ff=ff, n=n: [
                (c, "attr", a, v) for c in ff for a in ("num", "formula") if c.get(a) == n], True)
        if sp:
            self.segna(INFO, g, "-", "Numeri con uno spazio di troppo in fondo: %s." % ", ".join(s.strip() for s in sp))

    def morsettiere(self):
        g = "Morsettiere"
        nello_schema = collections.defaultdict(lambda: collections.defaultdict(set))
        for s in self.simboli.values():
            if s.tipo == "terminal" and s.sigla:
                for k in range(len(s.term)):
                    for f in self.fili_di[(s.uuid, k)]:
                        if num(f[1]) not in FILO_VUOTO:
                            nello_schema[s.sigla.upper()][num(f[1])].add(s.pos)
        ripetuti = collections.defaultdict(collections.Counter)
        self.disegno = {}
        disegnate = {}      # nome morsettiera -> (pagina, numeri disegnati)
        for p in self.pagine:
            if not TITOLO_MORSETTIERE.search(p.titolo) or GENERATA.match(p.titolo):
                continue
            teste = []
            for i in p.xml.findall("inputs/input"):
                m = re.search(r"MORSETTIERA\s+(\S+)", testo_html(i.get("text")), re.I)
                if m:
                    teste.append((float(i.get("x")), float(i.get("y")), m.group(1).upper()))
                    disegnate.setdefault(m.group(1).upper(), (p, set()))
            for s in self.simboli.values():
                if s.pag is not p:
                    continue
                # il titolo di un morsetto è quello sopra di lui, il più vicino verso sinistra
                sopra = [t for t in teste if t[1] < s.y and t[0] <= s.x + 20]
                if sopra:
                    riga = max(t[1] for t in sopra)
                    nome = max(t for t in sopra if t[1] > riga - 60)[2]
                    v = {num(x) for k, x in s.info.items() if k.startswith("auxiliary")} | {num(t) for t in s.testi}
                    disegnate[nome][1].update(v - FILO_VUOTO)
                    ripetuti[nome].update(v - FILO_VUOTO)
                    self.disegno.setdefault(nome, (p, []))[1].append(s)
        # le pagine create da questo programma valgono solo dove non c'è un disegno fatto a mano
        a_mano = set(disegnate)
        for p in self.pagine:
            m = GENERATA.match(p.titolo)
            if m and m.group(1).upper() not in a_mano:
                n = m.group(1).upper()
                vista = disegnate.setdefault(n, (p, set()))[1]
                for i in p.xml.findall("inputs/input"):
                    t = html.unescape(testo_html(i.get("text"))).replace("|<", "").strip()
                    if (i.get("font") or "").split(",")[1:2] == ["7"] and t != "SCORTA":
                        vista |= {k for k in nello_schema.get(n, {}) if t.endswith("…") and k.startswith(t[:-1])} or {t}
        if not disegnate:
            return
        for n, (p, vista) in sorted(disegnate.items()):
            schema = nello_schema.get(n, {})
            for k, v in sorted(schema.items()):
                if k not in vista and not POTENZIALI_COMUNI.match(k):
                    altre = sorted(m for m, (_, w) in disegnate.items() if k in w)
                    self.segna(ATT, g, ", ".join(sorted(v)[:4]), "Il filo %s passa da %s, ma nel disegno di %s (pag. %s) non c'è%s." % (
                        k, n, n, p.folio, ": è disegnato in " + ", ".join(altre) if altre else ""))
            for k in sorted(vista - set(schema)):
                if not POTENZIALI_COMUNI.match(k):
                    altre = sorted(m for m, w in nello_schema.items() if k in w)
                    self.segna(ATT, g, "pag. " + p.folio, "%s è disegnato in %s, ma nello schema %s." % (
                        k, n, "passa da " + ", ".join(altre) if altre else "nessun filo %s passa da una morsettiera" % k))
        for m, v in sorted(ripetuti.items()):
            d = [k for k, n in v.items() if n > 1 and not POTENZIALI_COMUNI.match(k)]
            if d:
                self.segna(INFO, g, "pag. " + disegnate[m][0].folio, "In %s questi numeri compaiono su più morsetti: %s. Normale se sono ponticellati." % (m, ", ".join(sorted(d))))
        # disegnato in M ma nello schema, sulle pagine di M, quel filo è su un morsetto con altro nome
        for m, (p, vista) in sorted(disegnate.items()):
            pagine_m = {s.pag.i for s in self.simboli.values() if s.sigla.upper() == m and s.tipo == "terminal"}
            for k in sorted(vista - set(nello_schema.get(m, {}))):
                if POTENZIALI_COMUNI.match(k):
                    continue
                for s in self.simboli.values():
                    if s.tipo == "terminal" and s.pag.i in pagine_m and s.sigla.upper() != m and any(
                            num(f[1]) == k for j in range(len(s.term)) for f in self.fili_di[(s.uuid, j)]):
                        self.proponi(g, s.pos, "Morsetto del filo %s: %s lo disegna a pag. %s" % (k, m, p.folio), s.sigla, m, self._cambia_sigla(s))
        for n in sorted(set(nello_schema) - set(disegnate)):
            pos = sorted(set().union(*nello_schema[n].values()))
            self.segna(ATT, g, ", ".join(pos[:4]), "La morsettiera %s è usata nello schema ma non è disegnata." % n)

    def plc(self):
        g = "Indirizzi PLC"
        per = collections.defaultdict(list)
        for s in self.simboli.values():
            for t in s.indirizzi:
                per[t].append(s)
        for k, v in sorted(per.items()):
            canali = {s.uuid for s in v if s.tipo == "slave"}
            v = [s for s in v if not (s.tipo == "master" and canali & set(s.link))]     # il modulo ripete gli indirizzi dei suoi canali
            if len(v) > 1:
                self.segna(ERR, g, ", ".join(s.pos for s in v), "L'indirizzo %s è usato %d volte." % (k, len(v)))
        for s in self.simboli.values():
            u = [t for t in s.testi if re.match(r"^%?[QA]\d+\.[0-7]$", t)]
            d = [t for t in s.testi if re.match(r"^DI\b.*\d+\s*x", t)]
            if u and d:
                self.segna(ATT, g, s.pos, "Scheda con uscite %s-%s ma con la scritta da ingressi \"%s\"." % (min(u), max(u), d[0]))
                nodi = [t for t in s.xml.findall("dynamic_texts/dynamic_elmt_text/text") if (t.text or "").strip() == d[0]]
                self.proponi(g, s.pos, "Scritta della scheda di uscita", d[0], re.sub("^DI", "DQ", d[0]),
                             lambda v, nodi=nodi: [(t, "testo", None, v) for t in nodi])

    def dati_progetto(self):
        g = "Dati del progetto"
        nomi = {"plant": "impianto", "filename": "nome file", "author": "autore", "indexrev": "revisione"}
        nuovo = self.root.find("newdiagrams/inset")
        for a, it in nomi.items():
            v = collections.Counter((p.xml.get(a) or "").strip() for p in self.pagine)
            if len(v) > 1:
                self.segna(ATT, g, "cartiglio", "Il campo %s non è uguale su tutte le pagine: %s." % (it, "; ".join("%s (%d pag.)" % (k or "vuoto", n) for k, n in v.most_common())))
            if nuovo is not None and v and a != "indexrev":
                x = (nuovo.get(a) or "").strip()
                if x and x != v.most_common(1)[0][0]:
                    self.segna(ATT, g, "proprietà progetto", "Una pagina nuova nascerebbe con %s \"%s\", mentre le pagine hanno \"%s\"." % (it, x, v.most_common(1)[0][0]))
                    self.proponi(g, "pagine nuove", "Campo %s delle pagine nuove" % it, x, v.most_common(1)[0][0],
                                 lambda z, a=a: [(nuovo, "attr", a, z)])
        for k, n in collections.Counter(p.folio for p in self.pagine).items():
            if n > 1:
                self.segna(ERR, g, "pag. " + k, "Il numero di pagina %s è usato %d volte." % (k, n))

    # ---------------- fusibili e termiche ----------------
    @staticmethod
    def _ampere(testi):
        """(min, max, testo): taglia fissa se min == max, campo di taratura altrimenti."""
        for t in testi:
            if re.search(r"\d\s*mA\b", t) and not re.search(r"\d\s*A\b", t):
                continue
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:-|÷|\.\.+|/)\s*(\d+(?:[.,]\d+)?)\s*A\b", t)
            if m:
                a, b = (float(x.replace(",", ".")) for x in m.groups())
                if a < b:
                    return a, b, t
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*A\b", t)
            if m:
                a = float(m.group(1).replace(",", "."))
                return a, a, t
        return None

    def _testi_liberi(self, p):
        return [(float(i.get("x")), float(i.get("y")), testo_html(i.get("text"))) for i in p.xml.findall("inputs/input")]

    def _kw(self, s):
        def leggi(t):
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*KW\b", t, re.I)
            return float(m.group(1).replace(",", ".")) if m else None
        for t in s.testi + list(s.info.values()):
            if leggi(t):
                return leggi(t)
        v = [(math.dist((x, y), (s.x - 40, s.y + 50)), leggi(t)) for x, y, t in self._testi_liberi(s.pag) if leggi(t) and "MOTOR" in t.upper()]
        v = [k for k in v if k[0] < 90]
        return min(v)[1] if v else None

    def _sezione(self, s, coppie, lato):
        """Sezione dei fili a monte (0) o a valle (1): dal campo del filo, altrimenti dal testo più vicino."""
        def leggi(t):
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:mm|$)", t.strip())
            return float(m.group(1).replace(",", ".")) if m else None
        v = [leggi(f[4].get("conductor_section") or "") for c in coppie for f in self.fili_di.get((s.uuid, c[lato]), [])]
        v = [x for x in v if x]
        if v:
            return min(v), "campo del filo"
        asse = "y" if abs(s.term[coppie[0][0]]["y"] - s.term[coppie[0][1]]["y"]) > 1 else "x"
        k = 1 if asse == "y" else 0
        lim = (s.term[coppie[0][0]][asse] + s.term[coppie[0][1]][asse]) / 2
        c = []
        for x, y, t in self._testi_liberi(s.pag):
            m = re.search(r"\d\s*mm\b", t)
            if m and leggi(re.split(r"(?<=mm)", t)[0]) and ((x, y)[k] > lim if lato else (x, y)[k] < lim):
                c.append((math.dist((x, y), (s.x, s.y)), t))
        c = [z for z in c if z[0] < 135]
        if not c:
            return None, ""
        t = min(c)[1]
        return leggi(re.split(r"(?<=mm)", t)[0]), "testo \"%s\"" % t

    def _e_protezione(self, s):
        return s.sottotipo == "protection" or bool(re.search(r"fuses|magnetotermic|salvamotor", s.tipo_file, re.I))

    def _a_valle(self, s, coppie):
        """Segue i fili oltre contatti, morsetti e rimandi: (carichi, protezioni, apparecchi con taglia)."""
        carichi, prot, passanti, visti = {}, {}, {}, set()
        coda = [(s.uuid, c[1]) for c in coppie]
        while coda:
            r = self.estesi.trova(coda.pop())
            if r in visti:
                continue
            visti.add(r)
            if any(re.match(r"^(PE|.*N|[-+].*)$", num(f[1])) for f in self.fili_rete[r]):
                continue
            for t in self.punti_rete[r]:
                q = self.simboli[t[0]]
                if q is s or q.tipo in ("terminal", "next_report", "previous_report"):
                    continue
                g = q.gruppi
                su = {a: b for a, b in g}
                if self._e_protezione(q):
                    if t[1] in su:
                        prot[q.uuid] = q
                elif (q.tipo == "slave" and q.sottotipo == "power") or re.search("filtro", q.tipo_file, re.I):
                    coppia = su.get(t[1])
                    if coppia is None:
                        # il filtro ha anche il morsetto di terra: cerca l'uscita sulla stessa colonna
                        sotto = [k for k, z in enumerate(q.term) if abs(z["x"] - q.term[t[1]]["x"]) < 1 and z["y"] > q.term[t[1]]["y"]]
                        coppia = sotto[0] if sotto else None
                    if coppia is not None:
                        coda.append((q.uuid, coppia))
                        passanti[q.uuid] = q
                elif q.tipo == "simple":
                    carichi[q.uuid] = q
        return list(carichi.values()), list(prot.values()), list(passanti.values())

    def _corrente(self, q, visti=()):
        """Corrente stimata di un carico (A) dalla potenza scritta; None se non c'è."""
        if "inverter" in q.tipo_file.lower():
            m = self._motori_di(q)
            v = [self._kw(z) for z in m]
            return sum(v) if v and all(v) else None
        return self._kw(q) if "engines" in q.tipo_file else None

    def reti(self):
        self.estesi = Unione()
        for p, n, a, b, _ in self.fili:
            self.estesi.unisci(a, b)
        for s in self.simboli.values():
            if s.tipo == "terminal":
                for k in range(1, len(s.term)):
                    self.estesi.unisci((s.uuid, 0), (s.uuid, k))
            if s.tipo in ("next_report", "previous_report") and s.term:
                for u in s.link:
                    if u in self.simboli and self.simboli[u].term:
                        self.estesi.unisci((s.uuid, 0), (u, 0))
        self.fili_rete, self.punti_rete = collections.defaultdict(list), collections.defaultdict(set)
        for f in self.fili:
            r = self.estesi.trova(f[2])
            self.fili_rete[r].append(f)
            self.punti_rete[r].update((f[2], f[3]))

    def taglie(self):
        g = "Fusibili e termiche"
        self.tabella = []
        prot = [s for s in self.simboli.values() if self._e_protezione(s) and not TITOLI_ESCLUSI.search(s.pag.titolo)]
        for s in sorted(prot, key=lambda s: (s.pag.i, s.sigla)):
            nome, taglia, avvisi = s.sigla or s.nome, self._ampere(s.testi), []
            nodi = [] if not taglia else [t for t in s.xml.findall("dynamic_texts/dynamic_elmt_text/text") if (t.text or "").strip() == taglia[2]]
            coppie = s.gruppi
            if not taglia:
                self.segna(ATT, g, s.pos, "%s: manca la taglia, non posso verificarla." % nome)
                self.tabella.append((nome, "manca", "-", "-", "-", "non verificabile", s.pos))
                continue
            i1, i2, scritto = taglia
            sez, fonte = self._sezione(s, coppie, 1) if coppie else (None, "")
            carichi, prot_v, passanti = self._a_valle(s, coppie) if coppie else ([], [], [])
            massimo, minimo = None, 0
            iz = PORTATA.get(sez)
            if iz:
                massimo = iz
                if i2 > iz:
                    avvisi.append((ATT, "%g A su fili da %g mm² (%s): portata indicativa %g A. Vanno verificati la posa e il raggruppamento." % (i2, sez, fonte, iz)))
            for q in passanti:
                a = self._ampere(q.testi)
                if a and a[1] < i2 and q.tipo == "simple":
                    massimo = min(massimo or a[1], a[1])
                    avvisi.append((ATT, "%g A a monte di %s che è da %g A." % (i2, q.sigla or q.nome, a[1])))
            for q in prot_v:
                a = self._ampere(q.testi)
                if REGOLE["controlli"]["selettivita"] and a and a[0] == a[1] and i1 == i2 and a[1] >= i1:
                    avvisi.append((ATT, "%g A, ma a valle c'è %s da %g A: la selettività non è garantita, e quello a valle di solito si può togliere." % (i2, q.sigla or q.nome, a[1])))
            kw = [(q, self._corrente(q)) for q in carichi]
            noti = [k for _, k in kw if k]
            mono = len(coppie) < 3
            ib = sum(noti) * REGOLE["ampere_per_kW_monofase" if mono else "ampere_per_kW_trifase"]
            tab = self._da_tabella(s, carichi, taglia)
            if noti:
                minimo = ib
                det = "%g kW, circa %.1f A stimati" % (sum(noti), ib)
                if tab:
                    pass        # c'e' la riga in tabella: vale quella, la stima in A/kW sui motori piccoli sbaglia
                elif i2 < ib:
                    avvisi.append((ERR, "%s è troppo piccola per il carico a valle: %s." % (scritto.replace("\n", " "), det)))
                elif i1 < i2 and ib < i1:
                    avvisi.append((ATT, "Campo di taratura %s troppo alto per il carico a valle: %s." % (scritto, det)))
            for grav, t in avvisi:
                self.segna(grav, g, s.pos, "%s: %s" % (nome, t))
            if tab and (abs(tab[0] - i1) > 0.1 * tab[0] or abs(tab[1] - i2) > 0.1 * tab[1]):
                atteso = "%g A" % tab[1] if tab[0] == tab[1] else "%g-%g A" % tab[:2]
                avvisi.append((ATT, "%s, ma la tua tabella per %s indica %s." % (scritto.replace("\n", " "), tab[2], atteso)))
                self.segna(ATT, g, s.pos, "%s: %s" % (nome, avvisi[-1][1]))
            else:
                atteso = ""
            if avvisi:
                ok = [t for t in TAGLIE if t >= minimo and (massimo is None or t <= massimo)]
                if i1 < i2:
                    sugg = "scegli il campo che contiene la corrente di targa del motore"
                elif ok and massimo:
                    sugg = "fino a %g A con i fili e gli apparecchi letti, oppure lascia la taglia e aumenta la sezione; controlla anche spunto e manuale" % ok[-1]
                elif ok:
                    sugg = "da %g A in su per la corrente stimata; controlla anche spunto e manuale" % ok[0]
                else:
                    sugg = "nessuna taglia rispetta insieme carico e fili: rivedi la sezione"
                if atteso:
                    sugg = "valore della tua tabella per %s; controlla anche spunto, manuale e sezione dei fili" % tab[2]
                self.proponi(g, s.pos, "%s: scrivi la taglia giusta" % nome, scritto, atteso.replace(" ", "").replace(".", ","),
                             lambda v, nodi=nodi: [(t, "testo", None, v) for t in nodi], nota=sugg)
            manca = [q.sigla or q.nome for q, k in kw if not k]
            carico = ("%g kW" % sum(noti) if noti else "potenza non scritta") if kw else (
                "altre protezioni" if prot_v else "non ricostruito")
            if noti and manca:
                carico += " + altri senza potenza"
            verificato = [x for x, y in (("fili", iz), ("carico", noti), ("tabella", tab)) if y]
            self.tabella.append((nome, scritto.replace("\n", " "), "%g mm²" % sez if sez else "non trovata", carico,
                                 "%.1f A" % ib if noti else "-", "da verificare" if avvisi else
                                 ("nessun problema su: " + ", ".join(verificato) if verificato else "non verificabile"), s.pos))

    # ---------------- motori e carico sulle fasi ----------------
    def _rete_esclusa(self, r):
        return any(re.match(r"^(PE|GND|\d*N|[-+].*)$", num(f[1])) for f in self.fili_rete[r])

    def _fase(self, r):
        for f in self.fili_rete[r]:
            m = re.match(r"^[\dA-Z.]*L([123])$", num(f[1])) or re.match(r"^\d*([RST])$", num(f[1]))
            if m:
                return {"R": "L1", "S": "L2", "T": "L3"}.get(m.group(1), "L" + m.group(1))
        return None

    @staticmethod
    def _e_comando(q):
        """Termostati, selettori e simili disegnati in serie al carico."""
        return q.tipo == "simple" and len(q.term) == 2 and bool(re.search(r"temperatur|termost|interrutt|selett|commutat|pressost", q.nome + q.tipo_file, re.I))

    def _a_monte(self, partenza, salta=()):
        """Risale da un gruppo di morsetti verso l'alimentazione: fase, protezioni, teleruttori, inverter, morsettiere."""
        o = dict(fase=None, prot=[], km=[], inv=[], mors=[])
        coda, visti = [self.estesi.trova(t) for t in partenza], set()
        while coda:
            r = coda.pop(0)
            if r in visti or self._rete_esclusa(r):
                continue
            visti.add(r)
            o["fase"] = self._fase(r) or o["fase"]      # conta la fase più a monte
            for t in sorted(self.punti_rete[r]):
                q = self.simboli[t[0]]
                if q.uuid in salta:
                    continue
                if q.tipo == "terminal":
                    if q.sigla and q.sigla not in o["mors"] and not o["prot"]:
                        o["mors"].append(q.sigla)
                    continue
                if "inverter" in q.tipo_file.lower() and q.tipo == "simple":
                    if q not in o["inv"]:
                        o["inv"].append(q)
                    continue
                prot = self._e_protezione(q)
                km = (q.tipo == "slave" and q.sottotipo == "power") or self._e_comando(q)
                if km and q.tipo == "simple":
                    altro = [k for g in q.gruppi for k in g if k != t[1]]
                    if q not in o["km"]:
                        o["km"].append(q)
                    coda += [self.estesi.trova((q.uuid, k)) for k in altro]
                    continue
                if not (prot or km or re.search("filtro", q.tipo_file, re.I)):
                    continue
                su = {b: a for a, b in q.gruppi}.get(t[1])
                if su is None and not prot and not km:
                    sopra = [k for k, z in enumerate(q.term) if abs(z["x"] - q.term[t[1]]["x"]) < 1 and z["y"] < q.term[t[1]]["y"]]
                    su = sopra[0] if sopra else None
                if su is None:
                    continue
                voce, dove = (q, o["prot"]) if prot else (self._maestro(q) or q, o["km"])
                if (prot or km) and voce not in dove:
                    dove.append(voce)
                coda.append(self.estesi.trova((q.uuid, su)))
        return o

    def _alimentazione(self, q):
        """Risalita di ogni morsetto di un carico: tiene solo quelli che arrivano a una fase."""
        r = [self._a_monte([(q.uuid, k)], (q.uuid,)) for k in range(len(q.term)) if self.fili_di.get((q.uuid, k))]
        return [o for o in r if o["fase"]]

    def _motori_di(self, inv):
        m = []
        for k in range(len(inv.term)):
            r = self.estesi.trova((inv.uuid, k))
            if not self._rete_esclusa(r) and not self._fase(r):
                for t in sorted(self.punti_rete[r]):
                    q = self.simboli[t[0]]
                    if "engines" in q.tipo_file and q not in m:
                        m.append(q)
        return m

    def _potenza(self, q):
        """(kW assorbiti, tipo, è un motore) dalle scritte; kW None se manca."""
        if "inverter" in q.tipo_file.lower():
            return self._corrente(q), "inverter", True
        if "engines" in q.tipo_file:
            return self._kw(q), "motore", True
        t = " ".join(q.testi + [q.nome] + list(q.info.values()))
        m = re.search(r"/\s*(\d+)\s*V\s*dc\D*?(\d+(?:[.,]\d+)?)\s*A\b", t, re.I | re.S)
        if m:
            return float(m.group(1)) * float(m.group(2).replace(",", ".")) / 1000 / REGOLE["rendimento_alimentatori"], "alimentatore a pieno carico", False
        for parola, unita, tipo in (("TRASFORM", "VA", "trasformatore"), ("CONDIZION", "W", "condizionatore")):
            m = re.search(r"(\d+)\s*%s\b" % unita, t)
            if m and re.search(parola, t, re.I):
                return float(m.group(1)) / 1000 * (REGOLE["cos_fi"] if unita == "VA" else 1), tipo, False
        return None, "", False

    @staticmethod
    def corrente_per_fase(kw, fasi, motore):
        """Stesse regole del calcolatore quadri: 400 V trifase e bifase, 230 V monofase."""
        c = REGOLE
        va = kw * 1000 / c["cos_fi"]
        if fasi == 3:
            if motore and kw < c["termica_sotto_kW"]:
                r = [x for x in REGOLE["motori"] if x[0] >= kw - 1e-6 and x[3] == "diretto" and not x[4]]
                if r:
                    return min(r)[2]
            return va / (1.732 * c["tensione_trifase"])
        return va / c["tensione_trifase" if fasi == 2 else "tensione_monofase"]

    def motori_e_carichi(self):
        g = "Motori"
        self.catena, self.carichi, self.non_stimati = [], [], []
        utili = [s for s in self.simboli.values() if s.tipo == "simple" and not TITOLI_ESCLUSI.search(s.pag.titolo) and s.term]
        sotto_inverter = set()
        for s in utili:
            if "inverter" in s.tipo_file.lower():
                sotto_inverter |= {m.uuid for m in self._motori_di(s)}
        usi = collections.Counter()
        ordine = {}
        visti = set()
        for s in utili:
            if self._e_protezione(s) or self._e_comando(s) or re.search("filtro|terre|earth|network_supplies|sorgente", s.tipo_file + s.nome, re.I) or s.uuid in sotto_inverter:
                continue
            al = self._alimentazione(s)
            if not al:
                continue
            chiave = s.sigla.upper() or s.uuid
            if chiave in visti:
                continue
            visti.add(chiave)
            fasi = sorted({o["fase"] for o in al})
            kw, tipo, motore = self._potenza(s)
            prot = []
            for o in al:
                for i, p in enumerate(o["prot"]):
                    if p not in prot:
                        prot.append(p)
                    ordine[p.uuid] = max(ordine.get(p.uuid, 0), i)
            if not kw:
                self.non_stimati.append((s.sigla or s.nome, s.pos, "-".join(fasi)))
                continue
            for p in prot:
                usi[p.uuid] += 1
            self.carichi.append(dict(sigla=s.sigla or s.nome, pos=s.pos, tipo=tipo, kw=kw, fasi=fasi, i=self.corrente_per_fase(kw, len(fasi), motore)))
        for p in self.simboli.values():
            if self._e_protezione(p):
                for a, b in p.gruppi:
                    x, y = (self._fase(self.estesi.trova((p.uuid, k))) for k in (a, b))
                    if x and y and x != y:
                        n = [next((num(f[1]) for f in self.fili_di.get((p.uuid, k), [])), "?") for k in (a, b)]
                        self.segna(ERR, "Numeri dei fili", p.pos, "La fase cambia nome attraversando %s: entra %s ed esce %s." % (p.sigla or p.nome, n[0], n[1]))
        # catena: una riga per motore
        for m in utili:
            if "engines" not in m.tipo_file:
                continue
            if not any(self.fili_di.get((m.uuid, k)) for k in range(len(m.term))):
                self.catena.append((m.sigla or m.nome, m.pos) + ("-",) * 6 + ("nessun filo collegato",))
                continue
            o = self._a_monte([(m.uuid, k) for k in range(len(m.term))], (m.uuid,))
            inv = o["inv"][0] if o["inv"] else None
            prot, km, fase = list(o["prot"]), list(o["km"]), o["fase"]
            if inv:
                for z in self._alimentazione(inv):
                    fase = fase or z["fase"]
                    prot += [p for p in z["prot"][:1] if p not in prot]
                    km += [k for k in z["km"] if k not in km]
            kw = self._kw(m)
            sez = next((f[4].get("conductor_section") for k in range(len(m.term)) for f in self.fili_di.get((m.uuid, k), []) if f[4].get("conductor_section")), "")
            if not sez:
                v = [(math.dist((x, y), (m.x, m.y)), t) for x, y, t in self._testi_liberi(m.pag) if re.search(r"\d\s*mm\b", t)]
                v = [z for z in v if z[0] < 200]
                sez = min(v)[1] if v else ""
            nome, manca = m.sigla or m.nome, []
            if not (fase or prot or km or inv):
                manca.append("collegamento verso la potenza")
                self.segna(ATT, g, m.pos, "%s: non riesco a risalire all'alimentazione. Controlla i fili e i rimandi." % nome)
            else:
                if not prot:
                    manca.append("protezione")
                    self.segna(ERR, g, m.pos, "%s: risalendo i fili non trovo nessuna protezione." % nome)
                if not inv and not km:
                    manca.append("comando")
                    self.segna(ATT, g, m.pos, "%s: tra la protezione e il motore non trovo né un teleruttore né un inverter." % nome)
                a = self._ampere(prot[0].testi) if prot else None
                if not inv and len({z["fase"] for z in self._alimentazione(m)}) == 3 and a and a[0] == a[1] and not any((self._ampere(p.testi) or (0, 0))[0] < (self._ampere(p.testi) or (0, 0))[1] for p in prot):
                    manca.append("termica")
                    self.segna(ATT, g, m.pos, "%s: a monte c'è solo una protezione a taglia fissa (%s da %g A). Senza inverter serve una termica o un salvamotore." % (nome, prot[0].sigla or prot[0].nome, a[1]))
            if not kw:
                manca.append("kW")
                self.segna(INFO, g, m.pos, "%s: potenza non scritta, il motore resta fuori dai calcoli." % nome)
            pr = ["%s %s" % (p.sigla or p.nome, (self._ampere(p.testi) or ("", "", "(senza taglia)"))[2].replace("\n", " ")) for p in prot[:1]]
            self.catena.append((nome, m.pos, "%g kW" % kw if kw else "-", ", ".join(pr) or "-", ", ".join(k.sigla or k.nome for k in km) or "-",
                                (inv.sigla or inv.nome) if inv else "-", ", ".join(o["mors"]) or "-", sez or "-", ", ".join(manca) or "completa"))
        # carico sulle fasi
        g = "Carico sulle fasi"
        c = REGOLE
        fasi = {k: sum(z["i"] for z in self.carichi if k in z["fasi"]) for k in ("L1", "L2", "L3")}
        self.fasi, self.kw_totali, self.generale = fasi, sum(z["kw"] for z in self.carichi), None
        massimo = max(fasi.values())
        if not self.carichi:
            return

        def squilibrio(v):
            m = sum(v.values()) / 3
            return max(abs(x - m) for x in v.values()) / m * 100 if m else 0
        serve = massimo * (1 + c["riserva_generale_percento"] / 100)
        self.serve = next((t for t in TAGLIE if t >= max(serve, 6) - 1e-9), None)
        if usi:
            piu = max(usi.values())
            gen = max((u for u in usi if usi[u] == piu), key=lambda u: ordine[u])
            a = self._ampere(self.simboli[gen].testi)
            if piu >= 2 and a:
                p = self.simboli[gen]
                self.generale = (p.sigla or p.nome, a[1], piu)
                if a[1] < massimo:
                    self.segna(ERR, g, p.pos, "%s da %g A è sotto la corrente stimata della fase più carica (%.1f A), con tutto acceso." % (self.generale[0], a[1], massimo))
                elif a[1] < serve:
                    self.segna(ATT, g, p.pos, "%s da %g A lascia meno del %g%% di riserva sulla corrente stimata (%.1f A)." % (self.generale[0], a[1], c["riserva_generale_percento"], massimo))
        self.squilibrio = squilibrio(fasi)
        if self.squilibrio > c["squilibrio_massimo_percento"]:
            migliore = None
            for z in self.carichi:
                n = len(z["fasi"])
                if n == 3:
                    continue
                for nuove in ([["L1"], ["L2"], ["L3"]] if n == 1 else [["L1", "L2"], ["L2", "L3"], ["L1", "L3"]]):
                    v = dict(fasi)
                    for k in z["fasi"]:
                        v[k] -= z["i"]
                    for k in nuove:
                        v[k] += z["i"]
                    u = squilibrio(v)
                    if u < self.squilibrio - 1 and (not migliore or u < migliore[0] - 1e-6):
                        migliore = u, z, nuove
            self.segna(ATT, g, "-", "Fasi squilibrate: %.0f%% (L1 %.1f A, L2 %.1f A, L3 %.1f A).%s" % (
                self.squilibrio, fasi["L1"], fasi["L2"], fasi["L3"], " Spostando %s da %s a %s scende al %.0f%%." % (
                    migliore[1]["sigla"], "-".join(migliore[1]["fasi"]), "-".join(migliore[2]), migliore[0]) if migliore else ""))

    # ---------------- testi: accesso comune ----------------
    def _campi(self):
        """(elemento, attributo o None, testo, è html, dove) di tutti i testi scritti a mano."""
        if hasattr(self, "_campi_v"):
            return self._campi_v
        campi = [(self.root, "title", self.root.get("title") or "", False, "progetto")]
        for p in self.pagine:
            if GENERATA.match(p.titolo):
                continue
            campi.append((p.xml, "title", p.xml.get("title") or "", False, "titolo pag. " + p.folio))
            for i in p.xml.findall("inputs/input"):
                r, c = int((float(i.get("y")) - 25) // p.hr), int((float(i.get("x")) - 25) // p.wc)
                t = i.get("text") or ""
                campi.append((i, "text", t, "<html" in t.lower() or "<!doctype" in t.lower(), "%s-%s%d" % (p.folio, chr(65 + max(0, min(25, r))), max(0, c))))
        for s in self.simboli.values():
            for d in s.xml.findall("dynamic_texts/dynamic_elmt_text"):
                if d.get("text_from") == "UserText" and d.find("text") is not None:
                    campi.append((d.find("text"), None, d.findtext("text") or "", False, s.pos))
            for i in s.xml.iter("elementInformation"):
                if i.get("name") in ("description", "manufacturer", "comment", "function", "supplier", "location"):
                    campi.append((i, None, i.text or "", False, s.pos))
        self._campi_v = campi
        return campi

    @staticmethod
    def _pezzi(t, h):
        """Intervalli di testo visibile, fuori da tag e fogli di stile."""
        if not h:
            return [(0, len(t))]
        r, pos = [], 0
        for m in re.finditer(r"<style.*?</style>|<[^>]+>|&\w+;", t, re.S | re.I):
            r.append((pos, m.start()))
            pos = m.end()
        return r + [(pos, len(t))]

    def _cerca(self, regola):
        """{testo trovato: [(campo, inizio, fine)]} per un'espressione regolare."""
        r = collections.OrderedDict()
        for k, (e, a, t, h, dove) in enumerate(self._campi()):
            for i, j in self._pezzi(t, h):
                if "://" not in t[i:j]:
                    for m in regola.finditer(t, i, j):
                        r.setdefault(m.group(), []).append((k, m.start(), m.end()))
        return r

    def _dove(self, usi):
        pos = []
        for k, _, _ in usi:
            if self._campi()[k][4] not in pos:
                pos.append(self._campi()[k][4])
        return ", ".join(pos[:4]) + (" e altri %d" % (len(pos) - 4) if len(pos) > 4 else "")

    def _sostituisci(self, usi, w):
        return [(self._campi()[k][0], self._campi()[k][1], i, j, w) for k, i, j in usi]

    # ---------------- regole ricavate dai controlli già fatti ----------------
    def stile(self):
        g = "Testi da uniformare"
        def tocca(regola, nuovo, cosa, grav=INFO):
            for w, v in self._cerca(regola).items():
                n = nuovo(w)
                if n != w:
                    self.segna(grav, g, self._dove(v), "\"%s\": %s" % (w, cosa(n)))
                    self.proponi(g, self._dove(v), "Testo", w, n, self._sostituisci(v, w))
        def come(n, w):
            return n if w == w.upper() else n.lower()
        for sbagliata, giusta in REGOLE["frasi_sbagliate"]:
            tocca(re.compile(r"(?<!\w)" + re.escape(sbagliata).replace(r"\ ", r"\s+") + r"(?!\w)", re.I),
                  lambda w, giusta=giusta: come(giusta, w), lambda n: "va scritto \"%s\"." % n, ATT)
        tocca(re.compile(r"(?:(?<=\d)|(?<=\d\s)|(?<=\())(?:KW|Kw)\b"), lambda w: "kW", lambda n: "l'unità si scrive kW.")
        accenti = {"A": "À", "E": "È", "I": "Ì", "O": "Ò", "U": "Ù"}
        tocca(re.compile(r"\b(?:RELE|[A-Z]{3,}(?:ITA|TU|PIU))'(?!\w)"), lambda w: w[:-2] + accenti[w[-2]], lambda n: "con l'accento è \"%s\"." % n)
        tutto = [testo_html(t).upper() if h else t.upper() for _, _, t, h, _ in self._campi()]
        for gruppo in REGOLE["sinonimi_da_uniformare"]:
            n = [(w, sum(len(re.findall(r"\b%s\b" % re.escape(w), t)) for t in tutto)) for w in gruppo]
            n = [x for x in n if x[1]]
            if len(n) > 1:
                self.segna(INFO, g, "-", "Termini diversi forse per la stessa cosa: %s." % ", ".join("%s (%d)" % x for x in n))
        # due testi uguali uno sull'altro
        for p in self.pagine:
            if GENERATA.match(p.titolo):
                continue
            visti = {}
            for i in p.xml.findall("inputs/input"):
                t = testo_html(i.get("text"))
                x, y = float(i.get("x")), float(i.get("y"))
                for a, b in visti.get(t, []):
                    if len(t) > 3 and abs(a - x) < 12 and abs(b - y) < 8:
                        self.segna(ATT, g, "pag. " + p.folio, "\"%s\" è scritto due volte nello stesso punto." % t[:60])
                visti.setdefault(t, []).append((x, y))

    def pagine_e_copertina(self):
        g = "Pagine e copertina"
        titoli = collections.defaultdict(list)
        for p in self.pagine:
            titoli[p.titolo.upper()].append(p.folio)
            if not any(p.xml.findall(k) for k in ("elements/element", "inputs/input", "images/image", "shapes/shape")):
                self.segna(ATT, g, "pag. " + p.folio, "Pagina vuota (%s)." % (p.titolo or "senza titolo"))
        for t, v in titoli.items():
            if not t:
                self.segna(ATT, g, "pag. " + ", ".join(v), "Titolo mancante.")
            elif len(v) > 1:
                self.segna(INFO, g, "pag. " + ", ".join(v), "Stesso titolo su %d pagine: %s." % (len(v), t))
        doppi = collections.Counter((s.pag.i, s.x, s.y, s.giri, s.tipo_file) for s in self.simboli.values())
        for (i, x, y, _, t), n in doppi.items():
            if n > 1:
                s = next(q for q in self.simboli.values() if (q.pag.i, q.x, q.y, q.tipo_file) == (i, x, y, t))
                self.segna(ERR, g, s.pos, "%d simboli identici uno sopra l'altro: %s." % (n, s.descr))
        if self.pagine and self.pagine[0].xml.find("inputs") is not None:
            self._copertina(g)

    def _copertina(self, g):
        """Campi della copertina (dati/pagine.csv, Tipo copertina) vuoti: segnala e, per potenza e corrente, propone il valore calcolato.
        Il valore può stare nella stessa scritta ("Potenza (kW): 12") o in una scritta a destra sulla stessa riga."""
        ins = self.pagine[0].xml.findall("inputs/input")
        def righe(i):
            t = i.get("text") or ""
            return testo_html(re.sub(r"</p>|<br\s*/?>", " ¶ ", t)) if "<" in t else t.replace("\n", " ¶ ")
        def vuoto(v, unita):
            return re.sub(r"[-\s./x¶]", "", re.sub(r"\b%s\b" % re.escape(unita), "", v, flags=re.I) if unita else v) == ""
        etichetta = re.compile(r":\s*(¶|$)")
        dove = "pag. " + self.pagine[0].folio
        for campo, unita in REGOLE["copertina"]:
            r = re.compile(re.escape(campo) + r"\s*(?:\([^)]*\))?\s*:?\s*([^¶\n]*)", re.I)
            i = next((i for i in ins if r.search(righe(i))), None)
            if i is None:
                continue
            m = r.search(righe(i))
            bersaglio = None
            if vuoto(m.group(1), unita):
                x, y = float(i.get("x")), float(i.get("y"))
                vicini = [j for j in ins if j is not i and 0 < float(j.get("x")) - x < 500 and abs(float(j.get("y")) - y) <= 10
                          and not etichetta.search(righe(j))]
                v = min(vicini, key=lambda j: float(j.get("x"))) if vicini else None
                if v is not None and not vuoto(righe(v), unita):
                    continue
                bersaglio = v if v is not None else (i if "<" not in (i.get("text") or "") else None)
            else:
                continue
            calcolo = None
            if self.carichi and campo.lower().startswith("potenza"):
                calcolo, extra = self.kw_totali, " I carichi letti sommano %.1f kW" % self.kw_totali
            elif self.carichi and campo.lower().startswith("corrente nominale"):
                calcolo, extra = max(self.fasi.values()), " Stima sulla fase più carica: %.1f A" % max(self.fasi.values())
            if calcolo is None:
                self.segna(ATT, g, dove, "In copertina manca: %s." % campo)
                continue
            manca = " (mancano %d carichi senza potenza scritta)" % len(self.non_stimati) if self.non_stimati else ""
            self.segna(ATT, g, dove, "In copertina manca: %s.%s%s." % (campo, extra, manca))
            if bersaglio is None:
                continue
            n = ("%.1f" % calcolo).replace(".", ",")
            t = bersaglio.get("text") or ""
            if bersaglio is i:
                k = re.search(re.escape(campo) + r"\s*(?:\([^)]*\))?\s*:?[ \t]*", t, re.I).end()
                fine = re.search(r"\n|$", t[k:]).start() + k
                dopo, nuovo = t[:k] + n + (" " + unita if unita else "") + t[fine:], lambda w, k=k, fine=fine, t=t: t[:k] + w + t[fine:]
                n = n + (" " + unita if unita else "")
            else:
                nuovo = lambda w: w
            self.proponi("Copertina", dove, campo, t, n,
                         lambda w, e=bersaglio, f=nuovo: [(e, "attr", "text", f(w))], True,
                         "calcolato dai carichi letti nello schema%s: correggilo se serve" % manca)

    def _maestro(self, s):
        return next((self.simboli[u] for u in s.link if u in self.simboli), None)

    def _contatti_verso(self, bobina):
        """Contatti in serie alla bobina, seguendo i fili ma non i potenziali comuni."""
        trovati, visti, coda = {}, set(), [(bobina.uuid, k) for k in range(len(bobina.term))]
        while coda:
            r = self.estesi.trova(coda.pop())
            if r in visti:
                continue
            visti.add(r)
            if any(POTENZIALI_COMUNI.match(num(f[1])) for f in self.fili_rete[r]):
                continue
            for t in self.punti_rete[r]:
                q = self.simboli[t[0]]
                if q.tipo == "slave" and q.uuid not in trovati:
                    trovati[q.uuid] = q
                    coda += [(q.uuid, k) for k in range(len(q.term))]
        return trovati.values()

    def contattori(self):
        g = "Teleruttori"
        poli = []
        for s in self.simboli.values():
            m = self._maestro(s)
            if s.tipo == "slave" and s.sottotipo == "power" and m and len(s.gruppi) > 1:
                poli.append((s, m, {self.estesi.trova((s.uuid, b)): self.estesi.trova((s.uuid, a)) for a, b in s.gruppi},
                             {self.estesi.trova((s.uuid, a)): self.estesi.trova((s.uuid, b)) for a, b in s.gruppi}))
        for i, (s, m, va, vb) in enumerate(poli):
            for s2, m2, wa, wb in poli[i + 1:]:
                if m is m2 or set(va) != set(wa) or set(vb) != set(wb):
                    continue
                dove = "%s, %s" % (s.pos, s2.pos)
                if va == wa:
                    self.segna(ERR, g, dove, "%s e %s portano le fasi allo stesso modo allo stesso carico: se sono i due sensi di marcia, l'inversione non funziona." % (m.sigla, m2.sigla))
                    continue
                for a, b in ((m, m2), (m2, m)):
                    if not any(q.stato == "NC" and self._maestro(q) is b for q in self._contatti_verso(a)):
                        self.segna(ERR, g, a.pos, "Inversione %s/%s: in serie alla bobina di %s manca il contatto NC di %s. Se si eccitano insieme fanno corto tra le fasi." % (m.sigla, m2.sigla, a.sigla, b.sigla))
        sicurezza = {s.pag.i for s in self.simboli.values() if re.search(r"/sicurezza/", s.tipo_file, re.I) and len(s.term) >= 8}
        for m in self.simboli.values():
            if m.tipo != "master" or m.sottotipo != "coil":
                continue
            c = [self.simboli[u] for u in m.link if u in self.simboli]
            aus = [q for q in c if q.sottotipo != "power"]
            if any(q.sottotipo == "power" for q in c):
                if len(aus) > REGOLE["contatti_ausiliari_max"]:
                    self.segna(ATT, g, m.pos, "%s usa %d contatti ausiliari: verifica che il blocco ausiliario li abbia." % (m.sigla, len(aus)))
                if m.pag.i in sicurezza and not any(q.stato == "NC" for q in aus):
                    self.segna(ATT, g, m.pos, "%s è comandato nella pagina della centralina di sicurezza ma non ha un contatto NC di retroazione: un contatto saldato non verrebbe rilevato." % m.sigla)
        for s in self.simboli.values():
            if self._e_protezione(s):
                a = self._ampere(s.testi)
                if REGOLE["controlli"]["ausiliario_salvamotore"] and a and a[0] < a[1] and not s.link:
                    self.segna(ATT, g, s.pos, "%s è un salvamotore senza contatto ausiliario collegato: servono il NC in ingresso al PLC e il NO che toglie il comando." % (s.sigla or s.nome))
                if REGOLE["controlli"]["fusibile_neutro"] and "fuses" in s.tipo_file and not re.search(r"\+\s*N|neutre", s.nome + s.tipo_file, re.I) and any(
                        re.match(r"^\d*N$", num(f[1])) for k in range(len(s.term)) for f in self.fili_di.get((s.uuid, k), [])):
                    self.segna(ATT, g, s.pos, "%s ha un fusibile sul neutro: meglio un 1P+N con neutro solo sezionato." % (s.sigla or s.nome))

    def inverter(self):
        g = "Inverter"
        inv = [s for s in self.simboli.values() if "inverter" in s.tipo_file.lower() and len(s.term) > 8]
        for s in inv:
            p, m = self._kw_inverter(s), self._corrente(s)
            if p and m and p / m >= REGOLE["inverter_troppo_grande_rapporto"]:
                self.segna(ATT, g, s.pos, "%s è da %g kW ma il motore collegato è da %g kW: verifica la targa e la corrente motore impostata nei parametri." % (s.sigla, p, m))
            elif p and m and m > p:
                self.segna(ERR, g, s.pos, "%s è da %g kW ma il motore collegato è da %g kW." % (s.sigla, p, m))

    def _modello(self, s):
        return next((" ".join(t.split()) for t in sorted(s.testi, key=len, reverse=True) if re.search(r"\d", t) and re.search(r"[A-Z]{2,}.*-|J1000|V20|G120|GD\d|VF", t)), "")

    def _kw_inverter(self, s):
        for t in s.testi + [s.info.get(k, "") for k in ("description", "designation")]:
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*KW\b", t, re.I)
            if m:
                return float(m.group(1).replace(",", "."))
        mod = self._modello(s)
        for q in self.simboli.values():     # stesso modello, potenza scritta su un altro esemplare
            if mod and q is not s and "inverter" in q.tipo_file.lower() and self._modello(q) == mod:
                for t in q.testi + [q.info.get("description", "")]:
                    m = re.search(r"(\d+(?:[.,]\d+)?)\s*KW\b", t, re.I)
                    if m:
                        return float(m.group(1).replace(",", "."))
        return None

    def _da_tabella(self, s, carichi, taglia):
        """(min, max, spiegazione) previsti da protezioni_motore.csv e fusibili.csv, o None."""
        def fus(tipo, v, unita, volt=None):
            r = [x for x in REGOLE["fusibili"] if x[0] == tipo and x[3] == unita and x[2] >= v - 1e-6 and (x[1] is None or x[1] == volt)]
            return min(r, key=lambda x: x[2])[4] if r else None
        if len(carichi) != 1:
            return None
        q = carichi[0]
        if "inverter" in q.tipo_file.lower():
            p = self._kw_inverter(q)
            a = p and fus("inverter", p, "kW")
            return (a, a, "inverter da %g kW" % p) if a else None
        if "engines" in q.tipo_file:
            p = self._kw(q)
            if p and len(s.gruppi) == 3 and taglia[0] < taglia[1]:
                vicino = " ".join(t for x, y, t in self._testi_liberi(q.pag) if math.dist((x, y), (q.x, q.y)) < 120)
                r = [x for x in REGOLE["motori"] if x[4] and x[0] >= p - 1e-6 and p >= 0.75 * x[0] and re.search(re.escape(x[4]), vicino, re.I)]
                if r:
                    x = min(r)
                    return x[1], x[2], "motore da %g kW con la scritta %s" % (p, x[4])
                # la riga stella-triangolo non si usa da sola: dallo schema non so l'avviamento
                r = [x for x in REGOLE["motori"] if not x[4] and x[3] == "diretto" and p - 1e-6 <= x[0] <= p * REGOLE["salto_massimo_tabella_motori"]]
                return (min(r)[1], min(r)[2], "motore da %g kW" % p) if r else None
            return None
        t = " ".join(q.testi + [q.nome] + list(q.info.values()))
        m = re.search(r"(\d{3})\s*V?ac?\s*/\s*24\s*V.*?(\d+(?:[.,]\d+)?)\s*A\b", t, re.I | re.S)
        if m:
            a = fus("alimentatore", numero(m.group(2)), "A", float(m.group(1)))
            return (a, a, "alimentatore %s V / 24 V da %s A" % (m.group(1), m.group(2))) if a else None
        for tipo in dict.fromkeys(x[0] for x in REGOLE["fusibili"] if x[0] not in ("inverter", "alimentatore")):
            if re.search(re.escape(tipo[:-1] if len(tipo) > 5 else tipo), t, re.I):     # senza l'ultima lettera: vale anche il plurale
                for unita in dict.fromkeys(x[3] for x in REGOLE["fusibili"] if x[0] == tipo):
                    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%s\b" % unita, t, 0 if unita == "A" else re.I)
                    a = m and fus(tipo, numero(m.group(1)), unita)
                    if a:
                        return a, a, "%s da %s %s" % (tipo, m.group(1), unita)
        return None

    def potenziali_pulsantiere(self):
        g = "Potenziali"
        nomi = set()
        for p in self.pagine:
            for i in p.xml.findall("inputs/input"):
                t = testo_html(i.get("text"))
                m = re.search(r"MORSETTIERA\s+(\S+)", t, re.I)
                if m and re.search(r"PULSANTIER|REMOTAT|CONSOLL", t, re.I):
                    nomi.add(m.group(1).upper())
        for n in sorted(nomi):
            pot = collections.defaultdict(set)
            for s in self.simboli.values():
                if s.tipo == "terminal" and s.sigla.upper() == n:
                    for k in range(len(s.term)):
                        for f in self.fili_di.get((s.uuid, k), []):
                            if num(f[1]).startswith("+"):
                                pot[num(f[1])].add(s.pos)
            if len(pot) > 1:
                self.segna(ATT, g, ", ".join(sorted(set().union(*[sorted(v)[:2] for v in pot.values()]))[:5]), "Sulla pulsantiera %s ci sono positivi diversi: %s. Meglio non mischiarli." % (n, ", ".join(sorted(pot))))

    def standard(self):
        """Regole dello standard aziendale: solo su richiesta, perché alcuni clienti ne hanno uno proprio."""
        if not self.con_standard:
            return
        g = "Standard aziendale"
        for s in self.simboli.values():
            if TITOLI_ESCLUSI.search(s.pag.titolo) or not s.sigla:
                continue
            for simbolo, minimo, regola, sigla, testo in REGOLE["sigle_standard"]:
                x = s.sigla.upper()
                if re.search(simbolo, s.tipo_file, re.I) and len(s.term) >= minimo and not (x.startswith(sigla) if regola == "inizia con" else sigla in x):
                    self.segna(ATT, g, s.pos, "%s: %s." % (s.sigla, testo))
        ordine, ultimo, dove, fuori = REGOLE["standard_ordine_pagine"], -1, "", []
        for p in self.pagine:
            k = next((i for i in reversed(range(len(ordine))) if re.search(ordine[i], p.titolo, re.I)), None)
            if k is None:
                continue
            if k < ultimo:
                fuori.append("%s (pag. %s, dopo %s)" % (p.titolo, p.folio, dove))
            else:
                ultimo, dove = k, p.titolo
        if fuori:
            self.segna(INFO, g, "-", "Ordine delle pagine diverso dallo standard: %s." % "; ".join(fuori))

    # ---------------- ortografia ----------------
    def ortografia(self):
        g = "Ortografia"
        qui = Path(__file__).resolve().parent
        voc = {}
        try:
            with gzip.open(qui / "dizionario_it_en.txt.gz", "rt", encoding="utf-8") as f:
                for riga in f:
                    a, _, b = riga.rstrip("\n").partition(" ")
                    voc[a] = int(b or 0)
        except (OSError, ValueError):
            self.note.append("Controllo ortografico saltato: manca dizionario_it_en.txt.gz accanto al programma.")
            return
        for w in PAROLE_TECNICHE | {m.lower() for m in REGOLE["marche"]}:
            voc.setdefault(w, 6)
        giuste = set()      # accettate con "È giusta": mai più segnalate, comunque siano scritte
        try:
            for w in file_personale("parole_personali.txt").read_text(encoding="utf-8").split():
                giuste.add(w.lower())
                voc.setdefault(w.lower(), 6)
        except OSError:
            pass
        # nomi propri e sigle del progetto non sono errori
        propri = " ".join(p.xml.get(a) or "" for p in self.pagine for a in ("plant", "author", "filename", "locmach"))
        for w in re.findall(r"[^\W\d_]{4,}", propri + " " + " ".join(s.sigla for s in self.simboli.values())):
            voc.setdefault(w.lower(), 0)
        ordinate = sorted(voc)
        campi = self._campi()
        parola = re.compile(r"(?<![\w/.@%])[^\W\d_]{4,}(?:…(?=\s+\w)|(?![\w@]))")

        pezzi = self._pezzi
        progetto = collections.Counter()
        usi = collections.defaultdict(list)
        for k, (e, a, t, h, dove) in enumerate(campi):
            for i, j in pezzi(t, h):
                if "://" in t[i:j]:
                    continue
                for m in parola.finditer(t, i, j):
                    w = m.group()
                    progetto[w.lower()] += 1
                    usi[w].append((k, m.start(), m.end()))
        errate = {}
        for w, v in usi.items():
            if w.lower() in giuste:
                continue
            b = w.rstrip("…").lower()
            misto = w != w.upper() and w != w.lower() and w != w.capitalize()
            if b in voc and w[-1] != "…":
                if misto:
                    errate[w] = b
                continue
            if w[-1] == "…":
                x = [b + z for z in "àèéìòù" if b + z in voc]
                if x:
                    errate[w] = max(x, key=voc.get)
                    continue
                if b in voc:
                    continue
            seguito = [campi[k][2][j:j + 1] for k, _, j in v]
            if all(z == "." for z in seguito):
                q = bisect.bisect_left(ordinate, b)
                if q < len(ordinate) and ordinate[q].startswith(b):
                    continue        # abbreviazione, es. DESIGNAZ.
            if all(z == "'" for z in seguito) and any(b[:-1] + z in voc for z in {"a": "à", "e": "èé", "i": "ì", "o": "ò", "u": "ù"}.get(b[-1], "")):
                continue            # accento scritto con l'apostrofo, es. MODALITA'
            taglio = [(b[:i], b[i:]) for i in range(4, len(b) - 3) if b[:i] in voc and b[i:] in voc]
            errate[w] = self._suggerisci(b, voc, progetto) or (" ".join(max(taglio, key=lambda x: min(voc[x[0]], voc[x[1]]))) if taglio else None)
        for w, nuovo in sorted(errate.items()):
            nuovo = nuovo or ""
            if w == w.upper() or sum(c.isupper() for c in w) > len(w) / 2:
                nuovo = nuovo.upper()
            elif w[0].isupper():
                nuovo = nuovo.capitalize()
            pos = []
            for k, _, _ in usi[w]:
                if campi[k][4] not in pos:
                    pos.append(campi[k][4])
            dove = ", ".join(pos[:4]) + (" e altri %d" % (len(pos) - 4) if len(pos) > 4 else "")
            self.segna(ATT, g, dove, "\"%s\"%s" % (w, ": forse \"%s\"?" % nuovo if nuovo else " non è nel dizionario."))

            self.proponi(g, dove, "Parola", w, nuovo, [(campi[k][0], campi[k][1], i, j, w) for k, i, j in usi[w]])

    @staticmethod
    def _suggerisci(w, voc, progetto):
        lettere = "abcdefghijklmnopqrstuvwxyzàèéìòù"

        def uno(w):
            d = [(w[:i], w[i:]) for i in range(len(w) + 1)]
            r = {a + b[1:] for a, b in d if b} | {a + b[1] + b[0] + b[2:] for a, b in d if len(b) > 1}
            r |= {a + c + b[1:] for a, b in d if b for c in lettere} | {a + c + b for a, b in d for c in lettere}
            return r

        def meglio(v):
            v = [x for x in v if x in voc and len(x) > 2]
            # prima le parole già usate nel progetto, poi le più comuni
            return max(v, key=lambda x: (x in PAROLE_PREFERITE, min(progetto[x], 1), sorted(x) == sorted(w), voc[x], x)) if v else None
        a = uno(w)
        return meglio(a) or (meglio({y for x in a for y in uno(x)}) if 6 <= len(w) <= 16 else None)

    # ---------------- editor delle morsettiere ----------------
    def _indirizzo(self, q, k):
        """Indirizzo PLC (es. I64.3) scritto accanto a un morsetto della scheda."""
        testi = [(float(d.get("x")), float(d.get("y")), (d.findtext("text") or "").strip()) for d in q.xml.findall("dynamic_texts/dynamic_elmt_text")]
        testi = [t for t in testi if q.e_indirizzo(t[2])]
        t = q.xml.findall("terminals/terminal")
        if len(testi) < 2:
            return ""
        a = 0 if max(x[0] for x in testi) - min(x[0] for x in testi) > max(x[1] for x in testi) - min(x[1] for x in testi) else 1
        testi.sort(key=lambda x: x[a])
        v = float(t[k].get("xy"[a]))
        con_filo = sorted(float(z.get("xy"[a])) for z in t)
        if len(con_filo) == len(testi):         # un morsetto per canale: vale l'ordine
            return testi[con_filo.index(v)][2]
        d, passo = min((abs(x[a] - v), x[2]) for x in testi), (testi[-1][a] - testi[0][a]) / (len(testi) - 1)
        return d[1] if d[0] < passo / 2 else ""

    CAMPI_DISTINTA = ("designation", "description", "manufacturer", "supplier", "quantity")

    def componenti(self):
        """Componenti per la distinta: uno per sigla, con i campi che legge la nomenclatura di QET."""
        gruppi = collections.OrderedDict()
        for s in self.simboli.values():
            if s.tipo not in ("simple", "master") or TITOLI_ESCLUSI.search(s.pag.titolo):
                continue
            pieni = any(s.info.get(k, "").strip() for k in self.CAMPI_DISTINTA)
            if not s.sigla and not pieni and not any(re.match(r"^6(ES|GK|AV|SL)\d", t) for t in s.testi):
                continue
            gruppi.setdefault(s.sigla.upper() or s.uuid, []).append(s)
        r = []
        for v in gruppi.values():
            v.sort(key=lambda s: -sum(bool(s.info.get(k, "").strip()) for k in self.CAMPI_DISTINTA))
            s = v[0]
            testi = [re.sub(r"(?<=[A-Z0-9-])\s*\n\s*(?=\d)", "", t) if t.startswith("6ES7") else " ".join(t.split()) for t in s.testi]
            testi = [t for t in testi if t.upper() != s.sigla.upper() and re.search(r"[A-Z]", t) and re.search(r"\d", t) and len(t) > 1
                     and not re.match(r"^([A-Z]{0,2}\d|[A-Z]\d+[+-]?|%?[IQ]\d+\.\d|[IQ]\d{3,5}|A[IQO]\d+|\d+ \S+|(SLOT|RAC|Pin)\b.*)$", t)]
            r.append(dict(u=s.uuid, sigla=s.sigla, nome=s.nome, tipo=s.tipo_file.split("import/")[-1].replace("/", " ").replace("_", " "), pos=", ".join(sorted({q.pos for q in v})), testo=" · ".join(sorted(set(testi), key=len, reverse=True)[:2])[:70],
                          campi={k: s.info.get(k, "").strip() for k in self.CAMPI_DISTINTA}))
        return r

    def distinta(self):
        g = "Distinta materiali"
        v = self.componenti()
        senza = [c for c in v if not c["campi"]["designation"]]
        if senza:
            self.segna(INFO, g, "-", "%d componenti su %d non hanno il numero dell'articolo: nella tabella di QET risultano vuoti. Si compilano nella scheda Distinta." % (len(senza), len(v)))
        voci = collections.defaultdict(list)
        for x in catalogo():
            voci[x["designation"].lower()].append(x)
        ignoti = []
        for c in v if voci else ():
            k = c["campi"]["designation"]
            x = voci.get(k.lower())
            if k and not x:
                ignoti.append("%s (%s)" % (k, c["sigla"] or c["pos"]))
            elif k and not any(adatto(z["simbolo"], c["nome"] + " " + c["tipo"]) for z in x):
                self.segna(ATT, g, c["pos"], "%s: il codice %s nel catalogo è \"%s\", ma il simbolo è \"%s\"." % (c["sigla"] or c["nome"], k, x[0]["simbolo"], c["nome"]))
            if k and x and c["campi"]["manufacturer"] and not any(z["manufacturer"].lower() == c["campi"]["manufacturer"].lower() for z in x if z["manufacturer"]) and any(z["manufacturer"] for z in x):
                self.segna(ATT, g, c["pos"], "%s: il codice %s nel catalogo è di %s, non di %s." % (c["sigla"] or c["nome"], k, x[0]["manufacturer"], c["campi"]["manufacturer"]))
        if ignoti:
            self.segna(INFO, g, "-", "Codici che non sono nel catalogo: %s." % ", ".join(ignoti[:15]))
        for c in v:
            m = c["campi"]["manufacturer"]
            scritte = [b for b in REGOLE["marche"] if re.search(r"\b%s\b" % b, c["nome"] + " " + c["testo"], re.I)]
            if m.upper() in REGOLE["marche"] and scritte and m.upper() not in scritte:
                self.segna(ATT, g, c["pos"], "%s: il produttore compilato è %s, ma il simbolo è %s." % (c["sigla"] or c["nome"], m, scritte[0]))
                i = next(z for z in self.simboli[c["u"]].xml.iter("elementInformation") if z.get("name") == "manufacturer")
                self.proponi(g, c["pos"], "Costruttore di %s" % (c["sigla"] or c["nome"]), m, scritte[0], lambda t, i=i: [(i, "testo", None, t)])
        per = collections.defaultdict(list)
        for c in v:
            if c["campi"]["designation"] and not c["sigla"]:
                per[c["campi"]["designation"]].append(c["pos"])
        for k, n in per.items():
            if len(n) > 1:
                self.segna(ATT, g, ", ".join(n), "Il codice %s è su %d simboli senza sigla: se è lo stesso pezzo disegnato più volte, in distinta viene contato %d volte." % (k, len(n), len(n)))

    def posizione(self, s):
        """Campo Posizione del componente, scritto come +Q1. I contatti prendono quella della bobina."""
        if s.tipo == "slave" and self._maestro(s):
            s = self._maestro(s)
        v = s.info.get("location", "").strip().upper()
        return "+" + v.lstrip("+") if v.lstrip("+") else ""

    @staticmethod
    def in_quadro(p):
        """La posizione p (+Q1) è tra quelle dell'impostazione posizioni_quadro?"""
        return any(re.fullmatch(re.escape(x.upper().lstrip("+")).replace(r"\*", ".*"), p[1:]) for x in REGOLE["posizioni_quadro"].split())

    def posizioni(self):
        """Posizioni usate nello schema: [[posizione, quanti componenti, in quadro per l'impostazione]]"""
        n = collections.Counter(self.posizione(s) for s in self.simboli.values() if s.sigla and s.tipo != "slave")
        return [[p, k, self.in_quadro(p)] for p, k in sorted(n.items()) if p]

    def _esterno(self, q, casa):
        """Il componente q è fuori dal quadro della morsettiera? casa: posizione della morsettiera. None = non si sa."""
        p = self.posizione(q)
        if p:
            return p != casa if casa else not self.in_quadro(p)
        return True if q.tipo == "simple" and re.match(r"-?M\d", q.sigla) and not self._e_protezione(q) else None

    def _destinazioni(self, s, k, visti=(), casa=""):
        """Dove vanno i fili di un morsetto, attraversando i rimandi di pagina: [(sigla e riferimento, esterno, posizione)]"""
        r = []
        for f in self.fili_di.get((s.uuid, k), []):
            t = f[3] if f[2] == (s.uuid, k) else f[2]
            q = self.simboli[t[0]]
            if q.tipo in ("next_report", "previous_report"):
                p = next((self.simboli[u] for u in q.link if u in self.simboli), None)
                if p and p.uuid not in visti:
                    r += self._destinazioni(p, 0, tuple(visti) + (q.uuid, p.uuid), casa) or [("pag. " + p.pag.folio, None, "")]
                elif not p:
                    r.append(("rimando non collegato", None, ""))
                continue
            m = q.term[t[1]]["nome"]
            if q.tipo == "terminal" and not q.sigla:
                r.append(("morsetto senza nome (%s)" % q.pos, self._esterno(q, casa), self.posizione(q)))
                continue
            nome = q.sigla or self._indirizzo(q, t[1]) or (self._maestro(q).sigla if q.tipo == "slave" and self._maestro(q) else "") or q.nome
            est, p = self._esterno(q, casa), self.posizione(q)
            r.append(("%s%s%s (%s)" % (nome, ":" + m if m else "", " " + p if est and p else "", q.pos), est, p))
        return list(dict.fromkeys(r))

    def punti_morsettiera(self, mors=()):
        """Ogni simbolo di morsetto nello schema è un punto: numero di filo e destinazioni sui due lati.
        mors: morsettiere con le scelte fatte nella pagina; "sopra" è la posizione da tenere sul lato alto."""
        r, sopra = {}, {}
        for m in mors:
            if m.get("sopra"):
                sopra.update({u: m["sopra"] for b in m["blocchi"] for l in b for u in l["p"]})
        for s in self.simboli.values():
            if s.tipo != "terminal" or TITOLI_ESCLUSI.search(s.pag.titolo) or not s.term:
                continue
            ordine = sorted(range(len(s.term)), key=lambda k: (s.term[k]["y"], s.term[k]["x"]))
            n = collections.Counter(num(f[1]) for k in ordine for f in self.fili_di.get((s.uuid, k), []) if num(f[1]) not in FILO_VUOTO)
            meta = max(1, len(ordine) // 2)
            lati = [list(dict.fromkeys(d for k in parte for d in self._destinazioni(s, k, (s.uuid,), sopra.get(s.uuid) or self.posizione(s)))) for parte in (ordine[:meta], ordine[meta:])]
            fuori, dentro = ([any(d[1] is x for d in v) for v in lati] for x in (True, False))
            if not fuori[1] and (fuori[0] or dentro[1] and not dentro[0]):      # quadro sopra e campo sotto, comunque sia girato il morsetto
                lati.reverse()
            nota = "due lati esterni" if all(fuori) else "due lati interni" if all(dentro) and not any(fuori) else ""
            z = next((d[2] for d in lati[1] if d[1] and d[2]), "")
            lati = [[d[0] for d in v] for v in lati]
            r[s.uuid] = dict(n=n.most_common(1)[0][0] if n else "", pos=s.pos, a=lati[0], b=lati[1], m=s.sigla.upper() or SENZA_NOME, z=z, av=nota, casa=self.posizione(s))
        return r

    def morsettiere_iniziali(self, salvato=None):
        """[{nome, doppia, pag, blocchi: [[{n, p, x}, ...], ...]}] dal disegno esistente, dallo schema e dal lavoro salvato."""
        salvato = salvato or {}
        punti = self.punti = self.punti_morsettiera(salvato.values())
        gia = {u for m in salvato.values() for b in m["blocchi"] for l in b for u in l["p"]}
        nomi = sorted({p["m"] for p in punti.values()} | set(self.disegno) | set(salvato))
        r = []
        for nome in nomi:
            pag, simboli = self.disegno.get(nome, (None, []))
            if nome in salvato:
                doppia = bool(salvato[nome]["doppia"])
                blocchi = [[dict(n=l["n"], p=[u for u in l["p"] if u in punti], x=0, d=l.get("d", 0)) for l in b] for b in salvato[nome]["blocchi"]]
            else:
                blocchi = []
                for s in sorted(simboli, key=lambda s: (round(s.y / 60), s.x)):
                    a = [num(s.info.get("auxiliary%d" % i, "")) for i in (1, 2)]
                    if any(a):
                        if not a[1] and "-" in s.testi:
                            a[1] = "-"
                        blocchi.append([dict(n=z, p=[], x=0, d=1 if i and re.search("diod", s.tipo_file + s.nome, re.I) else 0) for i, z in enumerate(a)])
                    else:
                        t = next((num(t) for t in s.testi if num(t)), "")
                        if t:
                            blocchi.append([dict(n=t, p=[], x=0)])
                # senza disegno si parte da morsetti singoli
                doppia = sum(len(b) > 1 for b in blocchi) * 2 > len(blocchi)
            liberi = collections.defaultdict(list)
            for u, p in punti.items():
                if p["m"] == nome and u not in gia:
                    liberi[p["n"]].append(u)
            nuovi = []
            for n, v in liberi.items():
                posti = [l for b in blocchi for l in b if l["n"] == n]
                if not posti:
                    posti = [dict(n=n, p=[], x=1 if pag else 0)]
                    nuovi += posti
                for i, u in enumerate(v):
                    posti[i if len(v) <= len(posti) else i * len(posti) // len(v)]["p"].append(u)
            passo = 2 if doppia else 1
            blocchi += [nuovi[i:i + passo] for i in range(0, len(nuovi), passo)]
            for b in blocchi[len(blocchi) - len(range(0, len(nuovi), passo)):] if nuovi else ():
                while len(b) < passo:
                    b.append(dict(n="", p=[], x=0))
            r.append(dict(nome=nome, doppia=doppia, pag=pag.folio if pag else None, blocchi=blocchi, rif=salvato.get(nome, {}).get("rif", True), sopra=salvato.get(nome, {}).get("sopra", "")))
        return r

    def disegna_morsettiera(self, m):
        """Pagine di primitive: ("r", x1, y1, x2, y2) e ("t", x, y, rotazione, punti, testo)."""
        passo, su, giu = 24, 262, 382
        per_pag = 39
        def corto(t, n):
            return t if len(t) <= n else t[:n - 1] + "…"
        def largo(t, pt):
            return len(t) * pt * 4 / 3 * 0.602
        pagine = []
        blocchi = [b for b in m["blocchi"]]
        for i in range(0, max(1, len(blocchi)), per_pag):
            o = [("t", 40, 28, 0, 11, "MORSETTIERA " + m["nome"])]
            for j, b in enumerate(blocchi[i:i + per_pag]):
                x, doppia = 50 + j * passo, len(b) > 1
                o.append(("r", x, su, x + passo, giu))
                meta = (su + giu) / 2
                if doppia:
                    o.append(("r", x, su, x + passo, meta))
                for z, l in enumerate(b[:2]):
                    punti = [self.punti[u] for u in l["p"] if u in self.punti]
                    n = corto(" ".join(dict.fromkeys(p["n"] for p in punti if p["n"])) or l["n"] or ("" if doppia and z else "SCORTA"), 9 if doppia else 19) + ("|<" if l.get("d") else "")
                    alto, basso = (su, meta) if doppia and not z else (meta, giu) if doppia else (su, giu)
                    if n:
                        o.append(("t", x + 3, (alto + basso) / 2 + largo(n, 7) / 2 + 4, 270, 7, n))
                    dx = (z * 11 - 2) if doppia else 4
                    for lato, chiave in ((0, "a"), (1, "b")):
                        t = corto(" + ".join(dict.fromkeys(d if m.get("rif", True) else re.sub(r" \([^()]*\)$", "", d) for p in punti for d in p[chiave])), 38)
                        if t:
                            o.append(("t", x + dx, su + 1 if not lato else giu + 7 + largo(t, 6), 270, 6, t))
            pagine.append(o)
        return pagine

    def svg_morsettiera(self, m):
        r = []
        for o in self.disegna_morsettiera(m):
            n = sum(1 for z in o if z[0] == "r" and z[4] == 382)
            largh = max(520, 70 + n * 24)
            h = ["<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 %d 600\" width=\"%d\" height=\"600\" font-family=\"monospace\"><rect width=\"100%%\" height=\"100%%\" fill=\"#fff\"/>" % (largh, largh)]
            for z in o:
                if z[0] == "r":
                    h.append("<rect x=\"%g\" y=\"%g\" width=\"%g\" height=\"%g\" fill=\"none\" stroke=\"#000\"/>" % (z[1], z[2], z[3] - z[1], z[4] - z[2]))
                else:
                    _, x, y, g, pt, t = z
                    px = pt * 4 / 3
                    h.append("<text transform=\"translate(%g,%g) rotate(%g)\" x=\"4\" y=\"%g\" font-size=\"%g\">%s</text>" % (x, y, -90 if g == 270 else 0, 4 + px * .93, px, html.escape(t)))
            r.append("".join(h) + "</svg>")
        return r

    def aggiungi_pagine(self, dati, lista):
        """Aggiunge in fondo allo schema le pagine con il disegno delle morsettiere, copiando cartiglio e formato."""
        lista = [m for m in lista if m["nome"] != SENZA_NOME]
        nomi = {m["nome"] for m in lista}
        # toglie le pagine generate in precedenza per le stesse morsettiere
        def generata(v, a):
            m = GENERATA.match(" ".join(a.get("title", "").split())) if v[-1] == "diagram" else None
            return m and m.group(1).upper() in nomi
        dati = togli_elementi(dati, generata)
        restano = ET.fromstring(dati).findall("diagram")
        modello = next((p for p in self.pagine if TITOLO_MORSETTIERE.search(p.titolo)), self.pagine[-1])
        numeri = [int(d.get("folio")) for d in restano if (d.get("folio") or "").isdigit()]
        folio, ordine = max(numeri or [len(restano)]), len(restano)
        fatte = []
        for m in lista:
            pagine = self.disegna_morsettiera(m)
            for i, o in enumerate(pagine):
                folio, ordine = folio + 1, ordine + 1
                d = ET.Element("diagram", dict(modello.xml.attrib))
                d.set("title", "MORSETTIERA %s%s - GENERATA" % (m["nome"], " (%d/%d)" % (i + 1, len(pagine)) if len(pagine) > 1 else ""))
                d.set("folio", str(folio) if (modello.xml.get("folio") or "").isdigit() else modello.xml.get("folio") or "")
                d.set("order", str(ordine))
                if modello.xml.find("defaultconductor") is not None:
                    d.append(modello.xml.find("defaultconductor"))
                testi, forme = ET.SubElement(d, "inputs"), ET.SubElement(d, "shapes")
                for z in o:
                    if z[0] == "r":
                        f = ET.SubElement(forme, "shape", type="Rectangle", x1="%g" % z[1], y1="%g" % z[2], x2="%g" % z[3], y2="%g" % z[4], rx="0", ry="0", closed="0", z="0", is_movable="1")
                        ET.SubElement(f, "pen", style="SolidLine", widthF="1", color="#000000")
                        ET.SubElement(f, "brush", style="NoBrush", color="#000000")
                    else:
                        ET.SubElement(testi, "input", x="%g" % z[1], y="%g" % z[2], rotation=str(z[3]), font="Monospace,%d,-1,5,50,0,0,0,0,0" % z[4], text=html.escape(z[5]))
                fatte.append(ET.tostring(d, encoding="utf-8"))
        k = dati.rfind(b"<collection")
        if k < 0:
            k = dati.rfind(b"</project>")
        nuovo = dati[:k] + b"\n    ".join(fatte) + b"\n    " + dati[k:]
        a, b = ET.fromstring(dati), ET.fromstring(nuovo)
        if len(b.findall("diagram")) != len(a.findall("diagram")) + len(fatte) or len(list(b)) != len(list(a)) + len(fatte):
            raise ValueError("verifica delle pagine nuove fallita, copia non scritta")
        return nuovo, len(fatte)

    # ---------------- pagine PLC dentro lo schema ----------------
    def pagine_plc(self):
        """(pagine PLC create dal programma e mai toccate, sigle e indirizzi PLC disegnati nelle altre pagine).

        Una pagina modificata a mano, o collegata a simboli di altre pagine, non si può rifare senza perdere lavoro:
        resta com'è, e con lei le altre pagine degli stessi moduli."""
        di = collections.defaultdict(list)
        for s in self.simboli.values():
            di[s.pag.i].append(s)
        sigle = {i: {s.sigla for s in v if s.sigla and SIMBOLO_PLC.search(s.tipo_file)} for i, v in di.items()}
        nostre = {p.i for p in self.pagine if sigle.get(p.i) and all(PAGINA_PLC.search(s.tipo_file) for s in di[p.i])
                  and not any(len(p.xml.findall(k)) for k in ("shapes/*", "images/*", "tables/*"))}
        while True:
            fisse = set().union(*(sigle.get(p.i, set()) for p in self.pagine if p.i not in nostre))
            via = {i for i in nostre if sigle[i] & fisse or any(
                u in self.simboli and self.simboli[u].pag.i not in nostre and s.tipo not in RIMANDI for s in di[i] for u in s.link)}
            if not via:
                break
            nostre -= via
        altri = [s for s in self.simboli.values() if s.pag.i not in nostre]
        return nostre, altri

    def inserisci_plc(self, moduli, crea):
        """Mette in fondo allo schema le pagine dei moduli PLC. moduli: {sigla: gruppi} di genera_plc.prepara;
        crea: funzione che dai moduli scelti fa il progetto. Restituisce (byte, resoconto)."""
        nostre, altri = self.pagine_plc()
        gia, usate = collections.OrderedDict(), collections.OrderedDict()
        plc = [s for s in altri if s.e_plc or s.indirizzi]
        for nome, g in moduli.items():
            ind = {c["ad"].lstrip("%") for b in g.values() for c in b["can"]}
            v = [s for s in plc if s.sigla.lstrip("-") == nome.lstrip("-") or ind & set(s.indirizzi)]
            if v:
                gia[nome] = sorted({s.pag.i for s in v})
            else:
                v = [s for s in altri if s.sigla and s.sigla.lstrip("-") == nome.lstrip("-")]
                if v:
                    usate[nome] = sorted({s.pag.i for s in v})
        scelti = collections.OrderedDict((k, v) for k, v in moduli.items() if k not in gia)
        pag = lambda v: ", ".join(self.pagine[i].folio for i in v[:6]) + (" e altre" if len(v) > 6 else "")
        fermi = ["%s (pag. %s)" % (k, pag(v)) for k, v in gia.items()]
        if not scelti:
            raise ValueError("Questi moduli sono già disegnati in pagine fatte a mano, modificate o collegate al resto dello schema: %s.\nNon li tocco e non c'è altro da inserire." % "; ".join(fermi))
        if re.match(rb"\s*<\?xml[^>]*encoding=[\"'](?!utf-?8)", self.dati, re.I):
            raise ValueError("il file non è in UTF-8")
        conta = [-1]

        def vecchia(v, a):
            if v == ["project", "diagram"]:
                conta[0] += 1
                return conta[0] in nostre
            return False
        dati = togli_elementi(self.dati, vecchia)
        # definizioni dei simboli rimaste senza pagine; quelle ancora usate restano, le nuove prendono un altro nome
        libera = lambda n: b"embed://import/" + n.encode("utf-8") + b"/" not in dati
        cat = ["project", "collection", "category", "category"]
        dentro = [x.get("name", "") for x in ET.fromstring(dati).findall("collection/category[@name='import']/category")]
        orfane = {n for n in dentro if CATEGORIA_PLC.match(n) and libera(n)}
        liv = {}

        def orfana(v, a):
            liv[len(v)] = a.get("name")
            return v == cat and liv[3] == "import" and a.get("name") in orfane
        dati = togli_elementi(dati, orfana)
        nome = next(n for n in ["plc"] + ["plc_%d" % k for k in range(2, len(dentro) + 3)] if n not in set(dentro) - orfane)
        # frecce di rimando: quelle dello schema già collegate alle pagine rifatte, poi quelle libere con lo stesso filo
        filo = lambda s: next((num(f[1]) for f in self.fili_di.get((s.uuid, 0), []) if num(f[1])), "")
        vecchie = {s.uuid: s for s in self.simboli.values() if s.pag.i in nostre and s.tipo in RIMANDI}
        fuori = [s for s in altri if s.tipo in RIMANDI]
        unite, libere = {}, collections.defaultdict(list)       # (filo, tipo della freccia dello schema) -> freccia
        for s in fuori:
            v = [vecchie[u] for u in s.link if u in vecchie]
            if v:
                unite[(filo(v[0]), s.tipo)] = s
            elif not any(u in self.simboli for u in s.link) and filo(s):
                libere[(filo(s), s.tipo)].append(s)
        for k, v in libere.items():
            if len(v) == 1:
                unite.setdefault(k, v[0])
        resta = ET.fromstring(dati)
        vere = [p for p in self.pagine if p.i not in nostre] or self.pagine
        modello = vere[-1].xml
        prima_ = len(resta.findall("diagram"))
        numeri = [int(m.group()) for m in (re.match(r"\d+", d.get("folio") or "") for d in resta.findall("diagram")) if m]
        folio = max(numeri or [prima_])

        def etichetta(k):
            """Numero di pagina da scrivere nel cartiglio della k-esima pagina nuova."""
            f = modello.get("folio") or ""
            return f if "%" in f or not numeri else str(folio + k)

        def numero(k):
            """Lo stesso numero come si legge, per la colonna Pagina del riepilogo."""
            return Pagina(prima_ + k - 1, ET.Element("diagram", dict(modello.attrib, folio=etichetta(k)))).folio
        testo = crea(scelti, {f for f, t in unite if t == "previous_report"}, numero).xml()
        nuovo = ET.fromstring(testo.replace("embed://import/plc/", "embed://import/%s/" % nome))
        categoria = nuovo.find("collection/category/category")
        categoria.set("name", nome)
        base = 1 + max([int(x.get("id")) for x in resta.iter("terminal") if (x.get("id") or "").isdigit()] or [0])
        ordine = max([int(d.get("order")) for d in resta.findall("diagram") if (d.get("order") or "").isdigit()] + [len(resta.findall("diagram"))])
        fatte = []
        for k, d in enumerate(nuovo.findall("diagram"), 1):
            for a, v in modello.attrib.items():
                if a not in FORMATO_PAGINA:
                    d.set(a, v)
            d.set("order", str(ordine + k))
            d.set("folio", etichetta(k))
            if modello.find("properties") is not None:
                d.insert(0, modello.find("properties"))
            for x in d.findall("elements/element/terminals/terminal"):
                x.set("id", str(base + int(x.get("id"))))
        # collega le frecce delle pagine nuove a quelle dello schema e scrive i riferimenti con le pagine vere
        dove = {e.get("uuid"): (n, float(e.get("x")), float(e.get("y"))) for n, d in enumerate(resta.findall("diagram") + nuovo.findall("diagram"), 1) for e in d.iter("element") if e.get("uuid")}
        legami, usati = {}, set()
        for d in nuovo.findall("diagram"):
            fili = {c.get("element" + k): num(c.get("num")) for c in d.iter("conductor") for k in "12"}
            for e in d.findall("elements/element"):
                n = e.get("type").rsplit("/", 1)[-1][:-5]
                if n not in genera_plc.FRECCE:
                    continue
                lk = e.find("links_uuids")
                k = (fili.get(e.get("uuid"), ""), "next_report" if n == genera_plc.ARRIVA else "previous_report")
                if not len(lk) and k in unite and k not in usati:
                    usati.add(k)
                    ET.SubElement(lk, "link_uuid", uuid=unite[k].uuid)
                    legami[unite[k].uuid] = e.get("uuid")
                t = genera_plc.riferimento(*dove[lk[0].get("uuid")]) if len(lk) else ""
                z = e.find("dynamic_texts/dynamic_elmt_text")
                z.set("x", str(genera_plc.x_scritta(n, t)))
                z.find("text").text = t
        persi = sorted({s.pos for s in fuori if s.uuid not in legami and any(u in vecchie for u in s.link)})
        toccate = {s.uuid for s in fuori if s.uuid in legami or any(u in vecchie for u in s.link)}
        for d in nuovo.findall("diagram"):
            fatte.append(ET.tostring(d, encoding="utf-8"))
        ora = [None]

        def vecchio_legame(v, a):
            if v[-1] == "element" and a.get("uuid"):
                ora[0] = a.get("uuid")
            return v[-1] == "link_uuid" and ora[0] in toccate and a.get("uuid") in vecchie
        if toccate:
            dati = togli_elementi(dati, vecchio_legame)
        for s, n in legami.items():
            def suo(v, a, s=s):
                if v[-1] == "element" and a.get("uuid"):
                    ora[0] = a.get("uuid")
                return v[-1] == "links_uuids" and ora[0] == s
            pezzo = ('<link_uuid uuid="%s"/>' % n).encode()
            dati = (aggiungi_dentro(dati, suo, pezzo)
                    or aggiungi_dentro(dati, lambda v, a, s=s: v[-1] == "element" and a.get("uuid") == s, b"<links_uuids>" + pezzo + b"</links_uuids>"))
            if self.simboli[s].tipo_file.endswith("/%s.elmt" % genera_plc.ARRIVA):       # QET non riallinea a destra la scritta che era vuota
                scritta = genera_plc.riferimento(*dove[n])

                def sua(v, a, s=s):
                    if v[-1] == "element" and a.get("uuid"):
                        ora[0] = a.get("uuid")
                    return v[-1] == "dynamic_elmt_text" and ora[0] == s and a.get("text_from") == "ElementInfo"
                for i, j, _ in posizioni(dati, sua)[:1]:
                    z = re.sub(rb'(<dynamic_elmt_text\b[^>]*?\sx=")[^"]*', lambda m: m.group(1) + str(genera_plc.x_scritta(genera_plc.ARRIVA, scritta)).encode(), dati[i:j], count=1)
                    z = re.sub(rb"<text ?/>|<text>[^<]*</text>", b"<text>" + scritta.encode() + b"</text>", z, count=1)
                    dati = dati[:i] + z + dati[j:]
        pagine = b"\n    " + b"\n    ".join(fatte)
        k = [j for _, j, _ in posizioni(dati, lambda v, a: v == ["project", "diagram"])]
        k = k or [i for i, _, _ in posizioni(dati, lambda v, a: v == cat[:2])]      # erano tutte pagine PLC: prima dei simboli
        dati = dati[:k[-1]] + pagine + dati[k[-1]:] if k else aggiungi_dentro(dati, lambda v, a: v == cat[:1], pagine)
        c = ET.tostring(categoria, encoding="utf-8")
        imp = b'<category name="import"><names><name lang="it">Importati</name></names>' + c + b"</category>"
        dati = (aggiungi_dentro(dati, lambda v, a: v == cat[:3] and a.get("name") == "import", c)
                or aggiungi_dentro(dati, lambda v, a: v == cat[:2], imp)
                or aggiungi_dentro(dati, lambda v, a: v == cat[:1], b"<collection>" + imp + b"</collection>"))
        # riprova: pagine giuste, le altre identiche, ogni simbolo nuovo con la sua definizione
        fine = ET.fromstring(dati)
        def senza_legami(d):
            d = copy.deepcopy(d)
            for e in d.iter("element"):
                for k in ("links_uuids", "dynamic_texts") if e.get("uuid") in toccate else ():
                    if e.find(k) is not None:
                        e.remove(e.find(k))
            return ET.tostring(d)
        prima = [senza_legami(p.xml) for p in self.pagine if p.i not in nostre]
        dopo = fine.findall("diagram")
        def_ = {"embed://import/%s/%s" % (x.get("name"), e.get("name")) for x in fine.findall("collection/category[@name='import']/category") for e in x.findall("element")}
        if (len(dopo) != len(prima) + len(fatte) or [senza_legami(d).strip() for d in dopo[:len(prima)]] != [x.strip() for x in prima]
                or any(e.get("type") not in def_ for d in dopo[len(prima):] for e in d.findall("elements/element"))):
            raise ValueError("verifica delle pagine PLC fallita, copia non scritta")
        for s, n in legami.items():
            if not any(e.get("uuid") == s and [x.get("uuid") for x in e.iter("link_uuid")] == [n] for d in dopo for e in d.iter("element")):
                raise ValueError("verifica dei rimandi delle pagine PLC fallita, copia non scritta")
        return dati, dict(nuove=len(fatte), collegate=len(legami), persi=persi, moduli=len(scelti), sostituite=len(nostre), fermi=fermi,
                          usate=["%s (pag. %s)" % (k, pag(v)) for k, v in usate.items()])

    # ---------------- scrittura delle correzioni ----------------
    def correggi(self, scelte, spostati=None, campi=None):
        """scelte: {id: nuovo testo}. Restituisce i byte del file corretto, cambiando solo i punti scelti."""
        mod, parole = {}, collections.defaultdict(list)
        for p in self.proposte:
            if p["id"] not in scelte:
                continue
            nuovo = scelte[p["id"]]
            if callable(p["modifiche"]):
                for e, tipo, nome, v in p["modifiche"](nuovo):
                    mod[(e, tipo, nome)] = v
            else:
                for e, a, i, j, w in p["modifiche"]:
                    parole[(e, a)].append((i, j, nuovo))
        for (e, a), v in parole.items():
            chiave = (e, "attr" if a else "testo", a)
            t = (e.get(a) if a else e.text) or ""
            if chiave in mod:
                raise ValueError("due correzioni diverse sullo stesso testo: applicale una alla volta")
            esc = "<!doctype" in t.lower() or "<html" in t.lower()
            v.sort(reverse=True)
            if any(v[k + 1][1] > v[k][0] for k in range(len(v) - 1)):
                raise ValueError("due correzioni scelte toccano la stessa parola: togline una")
            for i, j, n in v:
                t = t[:i] + (html.escape(n, quote=False) if esc else n) + t[j:]
            mod[chiave] = t
        for u, nome in (spostati or {}).items():
            for e, tipo, z, v in self._cambia_sigla(self.simboli[u])(nome):
                mod[(e, tipo, z)] = v
        for u, v in (campi or {}).items():
            e = self.simboli[u].xml
            esistenti = {i.get("name"): i for i in e.iter("elementInformation")}
            for k, t in v.items():
                if k not in self.CAMPI_DISTINTA:
                    raise ValueError("campo sconosciuto: " + k)
                if k in esistenti:
                    mod[(esistenti[k], "testo", None)] = t.strip()
                elif t.strip():
                    mod[(e, "info", k)] = t.strip()
        return self._scrivi(mod)

    def _scrivi(self, mod):
        """mod: {(elemento, "attr" | "testo" | "sigla" | "info", nome): valore} -> byte del file con solo quei punti cambiati"""
        if not mod:
            return self.dati
        dati = self.dati
        if re.match(rb"\s*<\?xml[^>]*encoding=[\"'](?!utf-?8)", dati, re.I):
            raise ValueError("il file non è in UTF-8")
        inizi, par = [], xml.parsers.expat.ParserCreate()
        par.StartElementHandler = lambda *_: inizi.append(par.CurrentByteIndex)
        par.Parse(dati, True)
        ordine = {e: k for k, e in enumerate(self.root.iter())}

        def x(v, attr=False):
            v = v.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\r", "&#xd;")
            if attr:
                v = v.replace('"', "&quot;").replace("\n", "&#xa;").replace("\t", "&#x9;")
            return v.encode("utf-8")
        tagli = []
        nuove = collections.OrderedDict()
        for (e, tipo, nome), v in mod.items():
            if tipo in ("sigla", "info"):
                nuove.setdefault(e, []).append(b'<elementInformation name="' + (b"label" if tipo == "sigla" else nome.encode()) + b'" show="1">' + x(v) + b"</elementInformation>")
                continue
            m = TAG_XML.match(dati, inizi[ordine[e]])
            if tipo == "attr":
                a = re.search(rb"\s" + re.escape(nome.encode()) + rb"\s*=\s*(\"[^\"]*\"|'[^']*')", m.group())
                if a:
                    tagli.append((m.start() + a.start(1), m.start() + a.end(1), b'"' + x(v, True) + b'"'))
                else:
                    k = m.start() + 1 + len(e.tag.encode())
                    tagli.append((k, k, b" " + nome.encode() + b'="' + x(v, True) + b'"'))
            elif tipo == "testo":
                n = e.tag.encode()
                if m.group(1):
                    tagli.append((m.start(), m.end(), re.sub(rb"\s*/>$", b">", m.group()) + x(v) + b"</" + n + b">"))
                else:
                    tagli.append((m.end(), dati.index(b"</" + n, m.end()), x(v)))
        for e, righe in nuove.items():      # campi da aggiungere a un simbolo che non li ha
            riga = b"".join(righe)
            f = e.find("elementInformations")
            if f is None:
                k = inizi[ordine[e.find("dynamic_texts")]]
                tagli.append((k, k, b"<elementInformations>" + riga + b"</elementInformations>"))
            else:
                k = TAG_XML.match(dati, inizi[ordine[f]])
                if k.group(1):
                    tagli.append((k.start(), k.end(), b"<elementInformations>" + riga + b"</elementInformations>"))
                else:
                    tagli.append((k.end(), k.end(), riga))
        pezzi, k = [], 0
        for i, j, v in sorted(tagli):
            pezzi += [dati[k:i], v]
            k = j
        dati = b"".join(pezzi) + dati[k:]
        self._verifica(dati, mod)
        return dati

    def _verifica(self, dati, mod):
        """Rilegge il risultato e controlla che sia cambiato solo quanto richiesto."""
        nuovo = [e for e in ET.fromstring(dati).iter()]
        nuove_sigle = {e for (e, tipo, _) in mod if tipo in ("sigla", "info")}
        attesi = list(self.root.iter())
        attr = collections.defaultdict(dict)
        for (e, tipo, nome), v in mod.items():
            if tipo == "attr":
                attr[e][nome] = v
        i = 0
        padre_sigla = {}
        for e in nuove_sigle:
            f = e.find("elementInformations")
            padre_sigla[f if f is not None else e] = True
        for e in attesi:
            n = nuovo[i] if i < len(nuovo) else None
            while n is not None and n.tag != e.tag and n.tag in ("elementInformations", "elementInformation"):
                i += 1
                n = nuovo[i]
            while n is not None and e.tag == "elementInformation" and n.tag == e.tag and n.get("name") != e.get("name"):
                i += 1
                n = nuovo[i]
            if n is None or n.tag != e.tag:
                raise ValueError("verifica fallita: struttura cambiata, copia non scritta")
            a = dict(e.attrib, **attr.get(e, {}))
            t = mod.get((e, "testo", None), e.text)
            if n.attrib != a or (n.text or "").strip() != (t or "").strip() and e not in padre_sigla:
                raise ValueError("verifica fallita su <%s>, copia non scritta" % e.tag)
            i += 1
        if i != len(nuovo):
            raise ValueError("verifica fallita: elementi in più, copia non scritta")


CSS = """:root{--f:#fff;--t:#1d2329;--s:#5c6670;--b:#d9dee3;--e:#b3261e;--a:#8a5a00;--i:#2f5f8a}
@media(prefers-color-scheme:dark){:root{--f:#15181b;--t:#e8ebee;--s:#9aa4ae;--b:#343a41;--e:#ff8a80;--a:#f0b849;--i:#8fbfe8}}
body{background:var(--f);color:var(--t);font:16px/1.5 system-ui,sans-serif;max-width:980px;margin:0 auto;padding:24px 16px}
h1{font-size:1.5rem;margin:0}h2{font-size:1.1rem;margin:32px 0 8px}p{margin:6px 0;color:var(--s)}
table{border-collapse:collapse;width:100%}td,th{text-align:left;vertical-align:top;padding:7px 10px 7px 0;border-bottom:1px solid var(--b)}
th{color:var(--s);font-weight:500;font-size:.875rem}td.d{width:22%}td.g{width:6.5rem;font-weight:600}td{overflow-wrap:anywhere}
.errore{color:var(--e)}.attenzione{color:var(--a)}.info{color:var(--i)}
fieldset{border:0;padding:0;margin:16px 0;display:flex;gap:20px;flex-wrap:wrap}label{cursor:pointer}
body.no-errore tr.r-errore,body.no-attenzione tr.r-attenzione,body.no-info tr.r-info{display:none}
@media print{fieldset{display:none}body{font-size:11pt}tr{break-inside:avoid}}"""


CSS += """
section.c{border-top:2px solid var(--t);margin-top:28px;padding-top:4px}
td.s{width:1.5rem}input[type=checkbox]{width:18px;height:18px;margin:2px 0 0;vertical-align:middle}
input[type=text]{font:inherit;color:inherit;background:transparent;border:1px solid var(--s);border-radius:4px;padding:4px 8px;width:100%;box-sizing:border-box;min-width:9rem}
button{font:inherit;padding:8px 16px;border-radius:6px;border:1px solid var(--s);background:transparent;color:inherit;cursor:pointer}
button.p{background:var(--i);color:var(--f);border-color:var(--i);font-weight:600}button.m{padding:3px 8px;font-size:.875rem}
button:disabled{opacity:.5;cursor:default}:focus-visible{outline:2px solid var(--i);outline-offset:2px}
.barra{z-index:5;position:sticky;bottom:0;background:var(--f);border-top:1px solid var(--b);padding:12px 0;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
.barra p{flex:1;min-width:14rem;margin:0;color:var(--t)}code{overflow-wrap:anywhere}small{color:var(--s);display:block}
.largo{overflow-x:auto}@media print{section.c,.barra{display:none}}"""

JS = """
var M;const T=%s;const q=(s,e=document)=>[...e.querySelectorAll(s)];
const righe=()=>q('tr[data-id]');
function conta(){const n=righe().filter(r=>q('.k',r)[0].checked).length;
 const c=!M?0:cambiati(),b=document.getElementById('ap');b.disabled=!(n||c);
 const v=[];if(n)v.push(n+(n==1?' correzione':' correzioni'));if(c)v.push(c+(c==1?' campo di distinta':' campi di distinta'));b.textContent='Applica'+(v.length?': '+v.join(', '):'');}
righe().forEach(r=>{const k=q('.k',r)[0],t=q('.t',r)[0];
 t.addEventListener('input',()=>{k.checked=t.value.trim()!=='';conta()});
 k.addEventListener('change',()=>{if(k.checked&&!t.value.trim()){k.checked=false;t.focus()}conta()});});
q('.tutte').forEach(b=>b.onclick=()=>{const v=q('tr[data-id]',b.closest('section')).filter(r=>r.dataset.g===b.dataset.g&&q('.t',r)[0].value.trim());
 const on=v.some(r=>!q('.k',r)[0].checked);v.forEach(r=>q('.k',r)[0].checked=on);conta()});
async function invia(p,d){const r=await fetch('/'+T+'/'+p,{method:'POST',headers:{'Content-Type':'application/json','X-Versione':M?D.v:''},body:JSON.stringify(d)});return r.json()}
q('.diz').forEach(b=>b.onclick=async()=>{const r=b.closest('tr');const x=await invia('parola',{parola:r.dataset.w});if(x.ok){r.remove();conta()}else document.getElementById('msg').textContent=x.errore});
document.body.classList.add('app');
const dimmi=x=>{document.getElementById('msg').textContent=x};
const chiave=r=>[1,2].map(i=>r.cells[i].textContent).join('|');
// dopo una modifica la pagina si ricarica sullo schema aggiornato: messaggio e spunte non ancora applicate restano
function rifatto(x,applicate){try{sessionStorage.msg=[x.messaggio,...(x.avvisi||[])].join('\\n');
 sessionStorage.spunte=applicate?'':JSON.stringify(righe().map(r=>[chiave(r),q('.k',r)[0].checked,q('.t',r)[0].value]))}catch(_){}
 location.reload()}
try{if(sessionStorage.msg)dimmi(sessionStorage.msg);if(sessionStorage.spunte){const S=new Map(JSON.parse(sessionStorage.spunte).map(x=>[x[0],x]));righe().forEach(r=>{const x=S.get(chiave(r));if(x){q('.k',r)[0].checked=x[1];q('.t',r)[0].value=x[2]}})}
 sessionStorage.removeItem('msg');sessionStorage.removeItem('spunte')}catch(_){}
async function applica(d,applicate){dimmi('Aggiorno la copia...');let x;try{x=await invia('applica',d)}catch(e){return dimmi('Il programma non risponde: riavvialo.')}
 if(x.ok)rifatto(x,applicate);else dimmi('Non ho scritto nulla: '+x.errore)}
document.getElementById('ap').onclick=()=>{const s={};righe().forEach(r=>{if(q('.k',r)[0].checked)s[r.dataset.id]=q('.t',r)[0].value});applica({scelte:s,campi:CM},true)};
for(const [i,p,t] of [['cp_ann','annulla',''],['cp_rip','riparti',"Torno all'originale? Le modifiche fatte sulla copia, anche quelle fatte in QET, vengono tolte."]]){const b=document.getElementById(i);
 if(b)b.onclick=async()=>{if(t&&!confirm(t))return;const x=await invia(p,{});if(x.ok)rifatto(x);else dimmi(x.errore)}}
setInterval(()=>fetch('/'+T+'/vivo',{method:'POST'}).catch(()=>{}),20000);
"""


CSS += """
.schede{display:flex;gap:4px;border-bottom:1px solid var(--b);margin:20px 0 0}.schede button{border:0;border-bottom:3px solid transparent;border-radius:0;padding:10px 14px}
.schede button[aria-selected=true]{border-color:var(--i);font-weight:600}.nomi{display:flex;flex-wrap:wrap;gap:6px;margin:16px 0}
.nomi button[aria-pressed=true]{border-color:var(--i);color:var(--i);font-weight:600}.nomi button.sopra,.liv.sopra,.bl.sopra{outline:2px dashed var(--i);outline-offset:1px}
.att{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:12px 0}.att select{font:inherit;padding:7px;border-radius:6px;border:1px solid var(--s);background:var(--f);color:inherit}
.bl{display:grid;grid-template-columns:52px 1fr 64px;margin:0 0 4px;align-items:stretch}.bl .man{cursor:grab;color:var(--s);display:flex;align-items:center;gap:6px;font-variant-numeric:tabular-nums}
.liv{display:grid;grid-template-columns:minmax(0,1fr) 11rem minmax(0,1fr);border:1px solid var(--s);border-bottom-width:0;min-height:36px}.liv:last-child{border-bottom-width:1px}
.liv>div{padding:5px 10px;overflow-wrap:anywhere;font-size:.9rem}.liv .l{text-align:right}.liv .c{border:solid var(--s);border-width:0 1px;text-align:center;background:color-mix(in srgb,var(--s) 10%,transparent)}
.liv .c b{display:block;font-size:1rem}.pt{cursor:grab;display:inline-block;border:1px solid var(--s);border-radius:4px;padding:1px 7px;margin:2px;font-size:.8rem;background:var(--f);color:inherit}
.pt[aria-pressed=true]{background:var(--i);color:var(--f);border-color:var(--i)}.liv.corto .c{color:var(--e)}.liv.vuoto .c b{color:var(--s);font-weight:400}
.largo td,.largo th{overflow-wrap:normal}.largo td:first-child,.largo td .m{white-space:nowrap}#tdi td:first-child,#tdi th:first-child{position:sticky;left:0;background:var(--f);z-index:1;min-width:6rem}#tdi td:first-child small{white-space:normal}#tdi td:nth-child(3) input{min-width:9rem}#tdi td:nth-child(4) input{min-width:8rem}#tdi td:last-child .m{display:block;margin:0 0 4px}
body.app{max-width:1280px}.man{flex-wrap:wrap;align-content:center}
.op{display:flex;flex-direction:column;justify-content:center;gap:2px;padding-left:6px}.op button{padding:0 8px;font-size:.8rem;line-height:1.5}.nota{font-size:.75rem;display:block}
#dis{overflow-x:auto;margin:12px 0}#dis svg{border:1px solid var(--b);display:block;margin-bottom:12px}
@media print{.schede,.nomi,.att,.op,#vc,#vd{display:none!important}.pt{border:0}.bl{break-inside:avoid;grid-template-columns:36px 1fr 0}}"""

# Ogni scheda ha la stessa forma: descrizione, azioni principali (.azioni), messaggi, scelta della sezione (.nomi), contenuto
CSS += """
.azioni{position:sticky;top:0;z-index:6;background:var(--f);margin:0;padding:10px 0}
.nomi{align-items:center;border-top:1px solid var(--b);padding-top:12px;margin:8px 0 12px}.nomi::before{content:attr(aria-label)":";color:var(--s);font-size:.9rem;margin-right:4px}
.nomi button.m{border-color:transparent;border-radius:999px;padding:6px 13px;font-size:.9rem;background:color-mix(in srgb,var(--s) 13%,transparent)}
.nomi button.m[aria-pressed=true]{border-color:var(--i);background:color-mix(in srgb,var(--i) 14%,transparent)}
.barra:has(#msg:empty){display:none}
#gde dl{display:grid;grid-template-columns:max-content 1fr;gap:5px 16px;margin:10px 0}#gde dt{font-weight:600}#gde dd{margin:0;color:var(--s)}#gt th[title]:not([title=""]){cursor:help}"""

HTML_MORS = """<div id=vm hidden>
<p>Metti in ordine i morsetti, poi inserisci il disegno in fondo alla copia dello schema. Se l'avevi già inserito da qui viene sostituito; le morsettiere disegnate a mano restano.</p>
<div class="att azioni"><button class=p id=mi1>Inserisci</button><button class=p id=mit>Inserisci tutte le morsettiere</button><button id=mis hidden>Applica solo i fili spostati</button><button id=ved aria-expanded=false>Vedi disegno</button></div>
<div class=nomi id=nomi role=group aria-label="Morsettiere"></div><p id=rie></p><p id=mpo></p>
<div class=att><label>Tieni sopra la posizione <select id=sop></select></label><button class=m id=sopt>Usa per tutte le morsettiere</button><button class=m id=sopq hidden>Usa sempre per tutti gli schemi</button></div>
<div class=att><label>Ordina <select id=ord><option value="">scegli...</option><option value=n>per numero di filo</option><option value=p>per pagina dello schema</option><option value=u>per posizione e utenza</option></select></label>
<label>Tipo di morsetti <select id=dop><option value="">scegli...</option><option value=1>tutti singoli</option><option value=2>tutti doppi (due piani)</option></select></label><button class=m id=ann>Annulla</button><label><input type=checkbox id=rif> Riferimento di pagina</label></div>
<details><summary>Come si sposta a mano, scorte, stampa</summary>
<p>Ogni riga è un morsetto. Trascina la riga per cambiarle posto. Il pulsante 1/2 a destra lo fa singolo o doppio.</p>
<p>Le etichette (es. 20-D2) sono i punti dello schema collegati a quel morsetto. Trascinane una su un'altra riga, o sul nome di un'altra morsettiera, per spostare il filo. Senza trascinare: clicca l'etichetta e poi "Metti qui".</p>
<div class=att><button class=m id=sc1>+ Scorta singola</button><button class=m id=sc2>+ Scorta doppia</button><button class=m id=rip>Rimetti l'ordine dello schema</button><button class=m id=sv>Scarica SVG</button><button class=m id=cs>Scarica CSV</button><button class=m id=st>Stampa</button></div></details>
<div id=dis hidden></div><div id=mor></div>
<details><summary>Come decide cosa va sopra e cosa sotto</summary><p>Ogni componente ha in QET il campo Posizione. I componenti nella posizione scelta in "Tieni sopra" stanno sopra, quelli in un'altra posizione stanno sotto. Con "automatica" il programma decide così:</p>
<ul><li>se anche la morsettiera ha una posizione, è quadro quello che ha la stessa posizione e campo tutto il resto;</li><li>se la morsettiera non ce l'ha, sono quadro solo le posizioni scritte in Dati, Impostazioni, voce <b>posizioni_quadro</b>: adesso c'è scritto <b>__QUADRO__</b>;</li><li>i motori senza posizione sono campo; gli altri componenti senza posizione non contano.</li></ul>
<p>In posizioni_quadro si scrive la posizione senza il +. Vale solo quella esatta: Q1 non comprende Q1.P1. Più posizioni si separano con uno spazio; con l'asterisco, Q* vale per tutte quelle che iniziano per Q.</p></details>
</div>"""

HTML_DIST = """<div id=vd hidden>
<p>Compila i dati dei componenti, poi premi "Applica": finiscono nella copia dello schema. In QET la tabella si crea dal menu Progetto, "Aggiungi una nomenclatura".</p>
<div class="att azioni" data-ap><button id=c1>Scarica elenco CSV</button><button id=c2>Scarica distinta raggruppata CSV</button><button id=c3>Apri il catalogo</button></div>
<div class=att><label>Cerca <input type=text id=ce style="width:12rem"></label><label><input type=checkbox id=sm> Solo quelli senza codice</label></div>
<p id=rd></p><div class=due><aside><h2>Catalogo</h2><p id=cn></p><input type=text id=cq placeholder="Cerca codice, marca, descrizione" aria-label="Cerca nel catalogo"><div id=cv></div>
<p><button class=m id=ca>Aggiungi al catalogo i codici compilati</button></p></aside><div class=largo><table id=tdi></table></div></div></div>"""

CSS += """
#gt td{padding:3px 6px 3px 0;vertical-align:middle}#gt select{font:inherit;padding:4px;border:1px solid var(--s);border-radius:4px;background:var(--f);color:inherit}@media print{#vg{display:none!important}}"""

HTML_DATI = """<div id=vg hidden>
<p>Tabelle e regole usate dal programma. Le modifiche finiscono nella cartella <b>personale</b> e valgono per tutti gli schemi; i valori di partenza nella cartella <b>dati</b> non cambiano.</p>
<div class="att azioni"><button class=p id=gs>Salva</button><button class=p id=gp>+ Riga</button><button id=gr>Torna ai valori di partenza</button><button id=ga>Apri la cartella</button></div>
<p id=gm role=status></p><div class=nomi id=gn role=group aria-label="Tabelle"></div>
<details id=gd open><summary>A cosa serve e come si compila</summary><div id=gde></div></details>
<div class=att><label>Cerca <input type=text id=gc style="width:12rem"></label></div>
<div class=largo><table id=gt></table></div></div>"""

CSS += """
.plc td{padding:3px 6px 3px 0;vertical-align:middle}.plc td:first-child{white-space:nowrap;font-variant-numeric:tabular-nums;font-weight:600}.plc tr.ris td:first-child{font-weight:400;color:var(--s)}
.plc th:nth-child(1){width:6rem}.plc th:nth-child(2){width:4.5rem}.plc th:nth-child(3){width:46%}#vp h2 input{width:8rem;font-weight:400;font-size:1rem}#pl_e{margin:8px 0;padding:0 0 0 1.2rem}
@media print{#vp{display:none!important}}"""

HTML_PLC = """<div id=vp hidden>
<p>Aggiungi i moduli e compila ingressi e uscite, qui o in Excel; poi inserisci le pagine nella copia dello schema. I canali lasciati vuoti diventano RISERVA.</p>
<div class="att azioni"><button class=p id=pl_xe>Esporta in Excel</button><button class=p id=pl_xl>Importa da Excel</button><button class=p id=pl_ins>Inserisci nello schema</button><button id=pl_crea>Crea file a parte</button><label>Per <select id=pl_v><option value=1>QET 0.100 (stabile)</option><option value="">QET 0.200 o successivo</option></select></label></div>
<p id=pl_m role=status></p><ul id=pl_e class=errore></ul><details id=pl_x hidden><summary>Elenco delle modifiche importate</summary><div class=largo><table id=pl_xt></table></div></details>
<div class=att><label>Codice <input type=text id=pl_cod list=pl_lista style="width:15rem" placeholder="es. NX-ID5442"></label><datalist id=pl_lista></datalist><button class=m id=pl_agg>+ Aggiungi modulo</button>
<button class=m id=pl_salva>Salva tabella</button><button class=m id=pl_apri>Apri tabella CSV</button><input type=file id=pl_file accept=".csv,.txt,.tsv" hidden><button class=m id=pl_scar>Scarica CSV</button></div>
<div class=nomi id=pl_nomi role=group aria-label="Moduli PLC"></div><div id=pl_t></div></div>"""

JS_PLC = r"""
(()=>{let S=D.plc.moduli,i=0,mod=false,xb=null,tc,giro=0;const K=D.plc.codici,CO=D.plc.comuni,CA=[['des','Descrizione'],['campo','Apparecchio'],['mors','Morsettiera'],['com','Comune']],
 TI={DI:'Ingressi',DO:'Uscite',AI:'Ingressi analogici',AO:'Uscite analogiche'};
const dico=(t,e)=>{el('pl_m').textContent=t||'';el('pl_e').innerHTML=(e||[]).map(x=>'<li>'+esc(x)).join('')};
const pieno=c=>CA.some(([k])=>c[k]),col=g=>/^A/.test(g.tipo)?CA.slice(0,1):CA;
const tipi=m=>(K.find(k=>k.c===m.codice)||K.find(k=>k.c.endsWith('*')&&m.codice.startsWith(k.c.slice(0,-1)))||{t:[]}).t;
el('pl_lista').innerHTML=K.map(k=>`<option value="${esc(k.c)}">${esc(k.d+(k.mio?' (nel tuo catalogo)':''))}</option>`).join('');
function nomi(){el('pl_nomi').innerHTML=S.map((m,n)=>`<button class=m data-i=${n} aria-pressed=${n===i}>${esc(m.sigla||'senza sigla')} ${esc(m.codice)} (${m.gruppi.reduce((a,g)=>a+g.canali.filter(pieno).length,0)}/${m.gruppi.reduce((a,g)=>a+g.canali.length,0)})</button>`).join('')}
function mostra(){i=Math.max(0,Math.min(i,S.length-1));nomi();const m=S[i];el('pl_ins').disabled=el('pl_crea').disabled=el('pl_salva').disabled=el('pl_scar').disabled=el('pl_xe').disabled=el('pl_xl').disabled=!m;
 if(!m){el('pl_t').innerHTML='<p>Nessun modulo: scrivi un codice e premi "Aggiungi modulo", oppure apri una tabella.</p>';return}
 el('pl_t').innerHTML=`<div class=att><label>Sigla <input type=text id=pl_sig value="${esc(m.sigla)}" style="width:7rem"></label><span>${esc(m.codice)}</span>${tipi(m).filter(t=>!m.gruppi.some(g=>g.tipo===t)).map(t=>`<button class=m data-piu=${t}>+ ${TI[t]}</button>`).join('')}<button class=m data-via=1>Togli modulo</button></div>`+
 m.gruppi.map((g,n)=>`<h2>${TI[g.tipo]}, dal primo indirizzo <input type=text data-p=${n} aria-label="Primo indirizzo, ${TI[g.tipo]}" value="${esc(g.partenza)}"></h2><div class=largo><table class=plc><tr><th>Indirizzo<th>Pin${col(g).map(c=>'<th>'+c[1]).join('')}</tr>${g.canali.map((c,k)=>`<tr data-g=${n} data-k=${k} class="${pieno(c)?'':'ris'}"><td>${esc(c.ad)}<td>${esc(c.pin)}${col(g).map(([x,t])=>`<td><input type=text data-c=${x} aria-label="${t} ${esc(c.ad)}" value="${esc(c[x])}" placeholder="${x==='des'?'riserva':x==='com'?esc(CO[g.tipo]||''):''}">`).join('')}</tr>`).join('')}</table></div>`).join('')}
async function chiedi(p,d){try{return await invia(p,d)}catch(e){return{ok:false,errore:'Il programma non risponde: riavvialo.'}}}
async function controlla(){const n=++giro,r=await chiedi('plc_controlla',{m:S});if(n!==giro)return;if(!r.ok)return dico('',[r.errore]);
 if(r.moduli){r.moduli.forEach((m,a)=>m.gruppi.forEach((g,b)=>g.canali.forEach((c,k)=>S[a].gruppi[b].canali[k].ad=c.ad)));q('tr[data-k]',el('pl_t')).forEach(t=>{t.cells[0].textContent=S[i].gruppi[t.dataset.g].canali[t.dataset.k].ad})}
 dico(mod?'Modifiche da salvare.':'',r.errori)}
function tocca(){mod=true;clearTimeout(tc);tc=setTimeout(controlla,300)}
el('pl_nomi').onclick=e=>{const b=e.target.closest('button');if(b){i=+b.dataset.i;mostra()}};
el('pl_agg').onclick=async()=>{const c=el('pl_cod').value.trim();if(!c)return el('pl_cod').focus();
 const r=await chiedi('plc_nuovo',{m:S,codice:c});if(!r.ok)return dico('',[r.errore]);S.push(r.modulo);i=S.length-1;el('pl_cod').value='';mostra();tocca()};
el('pl_cod').onkeydown=e=>{if(e.key==='Enter')el('pl_agg').click()};
el('pl_t').onclick=async e=>{const b=e.target.closest('button');if(!b)return;const m=S[i];
 if(b.dataset.via){if(m.gruppi.some(g=>g.canali.some(pieno))&&!confirm('Tolgo '+(m.sigla||m.codice)+' con i canali compilati?'))return;S.splice(i,1);mostra();tocca()}
 else if(b.dataset.piu){const r=await chiedi('plc_nuovo',{m:S,codice:m.codice,sigla:m.sigla,tipi:[b.dataset.piu]});if(!r.ok)return dico('',[r.errore]);m.gruppi.push(...r.modulo.gruppi);mostra();tocca()}};
el('pl_t').oninput=e=>{const x=e.target,m=S[i],r=x.closest('tr');if(x.id==='pl_sig')m.sigla=x.value.trim();else if(x.dataset.p)m.gruppi[x.dataset.p].partenza=x.value.trim();
 else{const c=m.gruppi[r.dataset.g].canali[r.dataset.k];c[x.dataset.c]=x.value;r.className=pieno(c)?'':'ris'}nomi();tocca()};
el('pl_t').onkeydown=e=>{const r=e.target.closest('tr');if(e.key!=='Enter'||!r||!e.target.dataset.c)return;const n=e.shiftKey?r.previousElementSibling:r.nextElementSibling,z=n&&q(`[data-c=${e.target.dataset.c}]`,n)[0];if(z)z.focus()};
el('pl_t').addEventListener('paste',e=>{const r=e.target.closest('tr'),t=e.clipboardData.getData('text').replace(/\r/g,'').replace(/\n$/,'');if(!r||!e.target.dataset.c||!/[\n\t]/.test(t))return;e.preventDefault();
 const g=S[i].gruppi[r.dataset.g],C=col(g).map(c=>c[0]),da=C.indexOf(e.target.dataset.c),k=+r.dataset.k,R=t.split('\n');
 R.forEach((l,a)=>l.split('\t').forEach((v,b)=>{if(g.canali[k+a]&&C[da+b])g.canali[k+a][C[da+b]]=v.trim()}));mostra();tocca();if(k+R.length>g.canali.length)alert(`Incollate ${g.canali.length-k} righe su ${R.length}: il modulo non ha altri canali.`)});
el('pl_apri').onclick=()=>{if(!mod||confirm('Hai modifiche non salvate nella tabella PLC. Le perdi?'))el('pl_file').click()};
el('pl_file').onchange=async e=>{const f=e.target.files[0];e.target.value='';if(!f)return;const b=await f.arrayBuffer();let t;try{t=new TextDecoder('utf-8',{fatal:true}).decode(b)}catch(_){t=new TextDecoder('windows-1252').decode(b)}
 const r=await chiedi('plc_leggi',{testo:t});if(!r.ok)return dico('Tabella non caricata: '+f.name,r.errore.split('\n'));S=r.moduli;i=0;mostra();mod=true;dico('Caricata '+f.name+'. Modifiche da salvare.')};
const manda=async p=>{clearTimeout(tc);giro++;const r=await chiedi(p,{m:S,base:xb,stabile:!!el('pl_v').value});if(r.ok){if(p!=='plc_testo')mod=false;dico(r.messaggio,r.avvisi)}else dico('Non ho scritto nulla.',r.errore.split('\n'));return r};
el('pl_salva').onclick=()=>manda('plc_salva');el('pl_crea').onclick=()=>manda('plc_crea');
el('pl_ins').onclick=async()=>{const b=el('pl_ins');b.disabled=true;dico('Aggiorno la copia e la controllo...');const r=await manda('plc_inserisci');b.disabled=!S.length;if(r.ok)rifatto(r)};
el('pl_scar').onclick=async()=>{const r=await manda('plc_testo');if(r.ok)scarica('\ufeff'+r.testo,'tabella_io.csv','text/csv')};
el('pl_xe').onclick=async()=>{clearTimeout(tc);giro++;el('pl_x').hidden=true;let r=await chiedi('plc_excel',{m:S,base:xb});if(r.chiedi){if(!confirm(r.chiedi))return;r=await chiedi('plc_excel',{m:S,base:xb,forza:true})}
 if(r.ok){mod=false;xb=null;dico(r.messaggio)}else dico('Tabella non esportata.',r.errore.split('\n'))};
el('pl_xl').onclick=async()=>{clearTimeout(tc);giro++;el('pl_x').hidden=true;dico('Leggo...');const r=await chiedi('plc_excel_leggi',{m:S,base:xb});if(!r.ok)return dico('Non ho cambiato nulla. Correggi questi punti nella tabella e importala di nuovo:',r.errore.split('\n'));
 xb=r.base;S=r.moduli;mostra();if(r.quanti){mod=true;el('pl_x').hidden=false;el('pl_xt').innerHTML='<tr><th>Canale<th>Cosa cambia</tr>'+r.righe.map(x=>`<tr><td>${esc(x.dove)}<td>${esc(x.cosa)}</tr>`).join('')}
 dico((r.quanti?`Modifiche importate: ${r.quanti}. Sono già nei canali qui sotto: ora premi "Inserisci nello schema" oppure "Salva tabella".`:'Nessuna modifica trovata: hai salvato la tabella in Excel?')+` (${r.file}, salvata alle ${r.ora})`,r.avvisi)};
addEventListener('beforeunload',e=>{if(mod)e.preventDefault()});mostra();if(D.plc.errore)dico('Tabella non caricata: '+D.plc.file,D.plc.errore.split('\n'))})();
"""

CSS += """
.par{border:1px solid var(--b);border-radius:6px;padding:4px 12px 8px;margin:12px 0}.par select,#vm select{font:inherit;padding:4px;border:1px solid var(--s);border-radius:4px;background:var(--f);color:inherit}.par input{width:12rem}
.copia{border-left:3px solid var(--i);padding:2px 12px;margin:14px 0}summary{cursor:pointer;color:var(--i);margin:6px 0}#msg{white-space:pre-line}[hidden]{display:none!important}#mor{max-height:55vh;overflow-y:auto}@media print{.copia,#vm h2,#vm details{display:none}#mor{max-height:none;overflow:visible}}
@media print{#vb{display:none!important}}"""

HTML_BLOCCO = """<div id=vb hidden>
<p>Cambia i parametri dello schema: uno per uno in Excel, oppure lo stesso valore su molti elementi qui sotto. In Excel si scrive nelle colonne con il titolo blu.</p>
<div class="att azioni"><button class=p id=x_esp>Esporta in Excel</button><button class=p id=x_leg>Importa da Excel</button></div>
<div class=att><p id=x_m role=status></p><button class=p id=x_ok hidden>Applica allo schema</button></div><ul id=x_e class=attenzione></ul><div class=largo><table id=x_t></table></div>
<h2>Lo stesso valore su molti elementi</h2>
<p>Una riga = una modifica. Simboli, morsetti e percorso dei fili restano dove sono.</p>
<div class=att><button class=p id=b_ok disabled>Applica</button><button id=b_piu>+ Altra modifica</button></div><p id=b_m role=status></p>
<div id=bt></div><ul id=b_e class=attenzione></ul>
<div class=largo><table id=b_t></table></div>
<details><summary>Cosa non si può cambiare da qui</summary><p>I numeri di pagina e linea che QET scrive da solo sotto contatti e bobine: hanno una grandezza fissa dentro QET. Le scritte che fanno parte del disegno del simbolo (es. 1/L1 su certi contatti): si cambiano nell'editor dei simboli. Il programma non controlla se i testi ingranditi si toccano tra loro: guarda la copia in QET.</p></details></div>"""

JS_BLOCCO = r"""
(()=>{const G=D.testi.par,O=D.testi.ora,B=el('bt');let tc,giro=0;
const AIUTO={pt:'6 = tutti a 6 punti; +1 o -1; +20% o -10%',dx:'pixel: 10 = un passo di griglia, col meno a sinistra',dy:'pixel: 10 = un passo di griglia, col meno in alto',font:'es. Liberation Sans',color:'es. rosso, blu, #ff0000',text_color:'es. rosso, blu, #ff0000',condsize:'1 = normale',displaytext:'sì oppure no',date:'giorno/mese/anno, oppure oggi',conductor_section:'es. 1,5'};
const opz=(v,t)=>`<option value="${esc(v)}">${esc(t)}</option>`;
function riga(){const r=document.createElement('div');r.className='par';r.innerHTML=`<div class=att><label>Cosa <select data-k=tipo>${opz('','scegli...')}${Object.entries(G).map(([k,g])=>opz(k,g[0])).join('')}</select></label><label>Parametro <select data-k=par disabled></select></label><label>Nuovo valore <input type=text data-k=val list=b_col disabled></label><button class=m data-via=1>Togli</button></div><p data-n></p>
<details><summary>Solo su alcuni</summary><div class=att><label>Pagine <input type=text data-k=pagine placeholder="tutte, es. 3, 5-8"></label><label data-f=sigle><span>Sigle</span> <input type=text data-k=sigle></label><label data-f=simbolo>Simbolo <input type=text data-k=simbolo placeholder="tutti, es. fusibile"></label><label data-f=ora>Dove adesso è <input type=text data-k=ora placeholder="qualsiasi valore"></label></div></details>`;B.append(r)}
const c=(r,k)=>q(`[data-k=${k}]`,r)[0];
function parametri(r){const t=c(r,'tipo').value,p=c(r,'par');p.innerHTML=t?Object.entries(G[t][1]).map(([k,n])=>opz(k,n)).join(''):'';p.disabled=c(r,'val').disabled=!t;
 const f=(k,si)=>{const x=q(`[data-f=${k}]`,r)[0];x.hidden=!si;if(!si)c(r,k).value=''};const filo=t==='fili';f('sigle',!['liberi','pagine'].includes(t));f('simbolo',!['liberi','pagine','fili'].includes(t));
 q('[data-f=sigle] span',r)[0].textContent=filo?'Numeri dei fili':'Sigle';c(r,'sigle').placeholder=filo?'tutti, es. L1, 24*':'tutte, es. KM, FU3';aiuto(r)}
function aiuto(r){const t=c(r,'tipo').value,p=c(r,'par').value,v=t&&O[t][p];c(r,'val').placeholder='';c(r,'val').setAttribute('list',/color$/.test(p)&&p!=='conductor_color'?'b_col':'');
 q('[data-n]',r)[0].textContent=!t?'':[AIUTO[p]||(p?'Scrivi "vuoto" per cancellare':''),v&&v.length?'Adesso: '+v.map(([x,n])=>`${x} (${n})`).join(', '):v?'Adesso: nessuno':''].filter(Boolean).join('. ')}
const regole=()=>[...B.children].map(r=>Object.fromEntries(q('[data-k]',r).map(i=>[i.dataset.k,i.value.trim()]))).filter(x=>x.tipo&&x.val);
const dico=(t,e)=>{el('b_m').textContent=t||'';el('b_e').innerHTML=(e||[]).map(x=>'<li>'+esc(x)).join('')};
async function chiedi(p){try{return await invia(p,{r:regole()})}catch(e){return{ok:false,errore:'Il programma non risponde: riavvialo.'}}}
async function prova(){const n=++giro;el('b_ok').disabled=true;if(!regole().length){dico('');el('b_t').innerHTML='';return}
 const r=await chiedi('blocco_prova');if(n!==giro)return;if(!r.ok){dico('',[r.errore]);el('b_t').innerHTML='';return}
 el('b_ok').disabled=!r.quanti;dico(r.quanti?`Modifiche: ${r.quanti}.`+(r.quanti>r.righe.length?` Qui sotto le prime ${r.righe.length}.`:' Controllale qui sotto.'):'',r.avvisi);
 el('b_t').innerHTML=r.quanti?'<tr><th>Dove<th>Tipo<th>Elemento<th>Cosa cambia</tr>'+r.righe.map(x=>`<tr><td>${esc(x.dove)}<td>${esc(x.nome)}<td>${esc(x.testo.slice(0,80))}<td>${esc(x.cosa)}</tr>`).join(''):''}
const tocca=()=>{giro++;el('b_ok').disabled=true;clearTimeout(tc);tc=setTimeout(prova,300)};
B.addEventListener('input',e=>{const r=e.target.closest('.par'),k=e.target.dataset.k;if(k==='tipo')parametri(r);else if(k==='par')aiuto(r);tocca()});
B.onclick=e=>{if(e.target.dataset.via){e.target.closest('.par').remove();if(!B.children.length)riga();tocca()}};
el('b_piu').onclick=riga;
// tabella Excel
let letto='';const xd=(t,e)=>{el('x_m').textContent=t||'';el('x_e').innerHTML=(e||[]).map(x=>'<li>'+esc(x)).join('')},xt=v=>{el('x_t').innerHTML=v&&v.length?'<tr><th>Dove<th>Foglio<th>Elemento<th>Cosa cambia</tr>'+v.map(x=>`<tr><td>${esc(x.dove)}<td>${esc(x.nome)}<td>${esc(x.testo)}<td>${esc(x.cosa)}</tr>`).join(''):''};
const xc=async(p,d)=>{try{return await invia(p,d)}catch(e){return{ok:false,errore:'Il programma non risponde: riavvialo.'}}};
el('x_esp').onclick=async()=>{el('x_ok').hidden=true;xt();let r=await xc('excel_esporta',{});if(r.chiedi){if(!confirm(r.chiedi))return;r=await xc('excel_esporta',{forza:true})}xd(r.ok?r.messaggio:'',r.ok?[]:[r.errore])};
el('x_leg').onclick=async()=>{el('x_ok').hidden=true;xd('Leggo...');const r=await xc('excel_leggi',{});if(!r.ok){xt();return xd('Niente da applicare finché non correggi questi punti nella tabella:',r.errore.split('\n'))}
 letto=r.letto;xt(r.righe);el('x_ok').hidden=!r.quanti;xd((r.quanti?`Modifiche: ${r.quanti}.`+(r.quanti>r.righe.length?` Qui sotto le prime ${r.righe.length}.`:''):'Nessuna modifica trovata: hai salvato la tabella?')+` (${r.file}, salvata alle ${r.ora})`,r.avvisi)};
el('x_ok').onclick=async()=>{el('x_ok').hidden=true;xd('Aggiorno la copia...');const r=await xc('excel_scrivi',{letto});if(r.ok)rifatto({messaggio:r.messaggio});else xd('Non ho scritto nulla.',r.errore.split('\n'))};
el('b_ok').onclick=async()=>{clearTimeout(tc);giro++;const b=el('b_ok');b.disabled=true;dico('Aggiorno la copia...');const r=await chiedi('blocco_scrivi');if(r.ok)rifatto(r);else{dico('Non ho scritto nulla.',[r.errore]);b.disabled=false}};
B.insertAdjacentHTML('afterend','<datalist id=b_col>'+D.testi.colori.map(x=>`<option value=${x}>`).join('')+'</datalist>');riga()})();
"""

JS_MORS = r"""
const D=__DATI__,P=D.punti;M=D.m;let cur=0,sel=null,storia=[],mosso=false;const el=i=>document.getElementById(i);
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const copia=()=>JSON.stringify(M);
function prima(){storia.push(copia());if(storia.length>60)storia.shift()}
let ts;function dopo(){mosso=true;disegna();conta();clearTimeout(ts);ts=setTimeout(()=>invia('stato',{m:M,campi:CM}).catch(()=>{}),400)}
const numeri=l=>[...new Set(l.p.map(u=>P[u].n).filter(Boolean))];
const spostati=()=>M.reduce((a,m)=>a+m.blocchi.flat().reduce((b,l)=>b+l.p.filter(u=>P[u].m!==m.nome).length,0),0);
const elenco=v=>v.length>5?`<span title="${esc(v.join(', '))}">${v.slice(0,4).map(esc).join(', ')} e altri ${v.length-4}</span>`:v.map(esc).join(', ');
function lv(l,bi,li){const n=numeri(l),righe=k=>l.p.map(u=>elenco(P[u][k])||'<span class=nota>libero</span>').map(x=>'<div>'+x+'</div>').join('');
 let nota='';if(n.length>1)nota='numeri diversi sullo stesso morsetto';else if(!l.p.length&&l.n)nota='nel disegno, ma senza filo';else if(l.x)nota='non è nel disegno';
 const av=[...new Set(l.p.map(u=>P[u].av).filter(Boolean))].join(', ');if(av)nota+=(nota?', ':'')+av;
 return `<div class="liv${n.length>1?' corto':''}${l.p.length?'':' vuoto'}" data-b=${bi} data-l=${li}><div class=l>${righe('a')}</div><div class=c><b>${esc(n.join(' / ')||l.n||'scorta')}</b>${l.p.map(u=>`<button class=pt draggable=true data-u="${esc(u)}" aria-pressed=${sel===u}>${esc(P[u].pos)}${P[u].m!==M[cur].nome?' (da '+esc(P[u].m)+')':''}</button>`).join('')}${nota?`<span class=nota>${nota}</span>`:''}${sel&&!l.p.includes(sel)?'<button class="m qui">Metti qui</button>':''}</div><div>${righe('b')}</div></div>`}
function disegna(){const m=M[cur];if(!m)return;
 el('nomi').innerHTML=M.map((x,i)=>`<button class=m data-i=${i} aria-pressed=${i===cur}>${esc(x.nome)} (${x.blocchi.flat().reduce((a,l)=>a+l.p.length,0)})</button>`).join('');
 el('ann').disabled=!storia.length;el('rif').checked=m.rif!==false;
 const L=m.blocchi.flat(),s=spostati();
 el('rie').textContent=`${m.nome}: ${m.blocchi.filter(b=>b.length<2).length} morsetti singoli e ${m.blocchi.filter(b=>b.length>1).length} doppi, ${L.reduce((a,l)=>a+l.p.length,0)} punti nello schema.`+(m.pag?` Ordine iniziale preso dal disegno di pag. ${m.pag}.`:' Non ha un disegno nello schema.')+(s?` Fili passati a un'altra morsettiera: ${s}.`:'');
 el('mor').innerHTML='<div class=bl aria-hidden=true><span></span><div class=liv style="border:0;min-height:0"><div class=l>Sopra</div><div style="text-align:center">Filo</div><div>Sotto</div></div><span></span></div>'+m.blocchi.map((b,i)=>`<div class=bl data-b=${i}><div class=man draggable=true title="Trascina per spostare">⠿ ${i+1}<span class=nota>${b.length>1?'dop.':'sing.'}</span></div><div>${b.map((l,j)=>lv(l,i,j)).join('')}</div><div class=op><button data-op=su aria-label="Sposta su" ${i?'':'disabled'}>↑</button><button data-op=giu aria-label="Sposta giù" ${i<m.blocchi.length-1?'':'disabled'}>↓</button><button data-op=tipo aria-label="${b.length>1?'Trasforma in singolo':'Trasforma in doppio'}">${b.length>1?'2→1':'1→2'}</button>${b.every(l=>!l.p.length)?'<button data-op=via aria-label="Togli morsetto vuoto">✕</button>':''}</div></div>`).join('');
 const sua=(L.flatMap(l=>l.p).map(u=>P[u].casa).find(Boolean))||'',casa=m.sopra||sua,dq=D.pos.filter(x=>casa?x[0]===casa:x[2]),dc=D.pos.filter(x=>!dq.includes(x)),el_=v=>v.map(x=>`${x[0]} (${x[1]})`).join(', ')||'nessuna';
 el('mpo').textContent=D.pos.length?`Sopra: ${el_(dq)}. Sotto: ${el_(dc)}.`:'Nessun componente ha il campo Posizione compilato: i lati restano come nello schema, tranne i motori che vanno in campo.';
 const au=sua?[sua]:D.pos.filter(x=>x[2]).map(x=>x[0]),pp=[...new Set(D.pos.map(x=>x[0]).concat(m.sopra||[]))];
 el('sop').innerHTML=`<option value="">automatica${au.length?': '+esc(au.join(', ')):''}</option>`+pp.map(x=>`<option${x===m.sopra?' selected':''}>${esc(x)}</option>`).join('');
 const pq=(m.sopra||'').replace(/^\+/,'');el('sopq').hidden=!pq||/[\s*]/.test(pq)||pq.toUpperCase()===D.quadro.toUpperCase();el('sopq').title='Scrive '+pq+' in Dati, Impostazioni, voce posizioni_quadro. Adesso: '+(D.quadro||'niente');
 el('mi1').textContent='Inserisci '+m.nome+' nello schema';el('mi1').disabled=m.nome===D.senza;el('mit').hidden=M.filter(x=>x.nome!==D.senza).length<2;
 el('mis').hidden=!s;el('mis').textContent=s===1?'Applica solo il filo spostato':`Applica solo i ${s} fili spostati`;
 if(!el('dis').hidden)anteprima()}
function toglie(u){for(const m of M)for(const l of m.blocchi.flat()){const k=l.p.indexOf(u);if(k>=0)l.p.splice(k,1)}}
function metti(u,bi,li){prima();toglie(u);const l=M[cur].blocchi[bi][li];l.p.push(u);l.n=P[u].n;sel=null;dopo()}
function passa(u,i){if(M[i].blocchi.flat().some(l=>l.p.includes(u)))return;if(M[i].nome===D.senza){el('msg').textContent='Scegli una morsettiera con un nome.';return}
 prima();toglie(u);const m=M[i];let l=m.blocchi.flat().find(l=>l.n===P[u].n)||m.blocchi.flat().find(l=>!l.p.length&&!l.n);
 if(!l){l={n:P[u].n,p:[],x:1};m.blocchi.push(m.doppia?[l,vuoto()]:[l])}l.p.push(u);l.n=P[u].n;sel=null;dopo()}
const vuoto=()=>({n:'',p:[],x:0,d:0}),pieno=l=>l.p.length||l.n;
const singoli=b=>{const v=b.filter(pieno);v.forEach(l=>l.d=0);return v.length?v.map(l=>[l]):[[vuoto()]]};
el('nomi').onclick=e=>{const b=e.target.closest('button');if(!b)return;if(sel)passa(sel,+b.dataset.i);cur=+b.dataset.i;disegna()};
el('mor').onclick=e=>{const t=e.target,m=M[cur];if(t.classList.contains('pt')){sel=sel===t.dataset.u?null:t.dataset.u;disegna()}
 else if(t.classList.contains('qui')){const l=t.closest('.liv');metti(sel,+l.dataset.b,+l.dataset.l)}
 else if(t.dataset.op){const i=+t.closest('.bl').dataset.b;prima();if(t.dataset.op==='via')m.blocchi.splice(i,1);else if(t.dataset.op==='tipo')m.blocchi.splice(i,1,...(m.blocchi[i].length>1?singoli(m.blocchi[i]):[[m.blocchi[i][0],vuoto()]]));else{const j=t.dataset.op==='su'?i-1:i+1;[m.blocchi[i],m.blocchi[j]]=[m.blocchi[j],m.blocchi[i]]}dopo();
  }};
let tr=null;const via=()=>q('.sopra').forEach(x=>x.classList.remove('sopra'));
el('mor').addEventListener('dragstart',e=>{const p=e.target.closest('.pt'),h=e.target.closest('.man');tr=p?{u:p.dataset.u}:h?{b:+h.parentNode.dataset.b}:null;if(tr)e.dataTransfer.setData('text/plain','x')});
const sopra=e=>{if(!tr)return null;return tr.u?e.target.closest('.liv[data-b],#nomi button'):e.target.closest('.bl[data-b]')};
document.addEventListener('dragover',e=>{const z=sopra(e);via();if(z){e.preventDefault();z.classList.add('sopra')}});
document.addEventListener('dragend',()=>{tr=null;via()});
document.addEventListener('drop',e=>{const z=sopra(e);if(!z)return;e.preventDefault();const t=tr;tr=null;via();
 if(t.u){if(z.dataset.i!==undefined)passa(t.u,+z.dataset.i);else metti(t.u,+z.dataset.b,+z.dataset.l)}
 else{const j=+z.dataset.b;if(j===t.b)return;prima();const B=M[cur].blocchi,[x]=B.splice(t.b,1);B.splice(j,0,x);dopo()}});
const cmp=(a,b)=>a.localeCompare(b,'it',{numeric:true});
el('ord').onchange=e=>{const v=e.target.value,m=M[cur];e.target.value='';if(!v)return;prima();
 const pot=n=>/^[+]/.test(n)?0:/^-/.test(n)?1:/^PE$/i.test(n)?2:3,nn=l=>numeri(l)[0]||l.n||'';
 const kp=l=>l.p.map(u=>P[u].pos).sort(cmp)[0]||'~',kz=l=>l.p.map(u=>P[u].z).filter(Boolean).sort(cmp)[0]||'~',ku=l=>l.p.flatMap(u=>P[u].b).sort(cmp)[0]||'~',capo=b=>b.find(pieno);
 const B=m.blocchi.filter(capo),sc=m.blocchi.filter(b=>!capo(b));// i doppi restano accoppiati: conta il piano sopra
 B.sort((x,y)=>{const a=capo(x),b=capo(y);return v==='n'?pot(nn(a))-pot(nn(b))||cmp(nn(a),nn(b)):v==='p'?cmp(kp(a),kp(b)):cmp(kz(a),kz(b))||cmp(ku(a),ku(b))});m.blocchi=B.concat(sc);dopo()};
el('dop').onchange=e=>{const v=e.target.value,m=M[cur];e.target.value='';if(!v)return;prima();m.doppia=v==='2';
 if(v==='1')m.blocchi=m.blocchi.flatMap(b=>b.length>1?singoli(b):[b]);
 else{const R=[];let a=null;for(const b of m.blocchi){if(b.length>1){R.push(b);continue}if(a){a.push(b[0]);a=null}else{a=[b[0]];R.push(a)}}if(a)a.push(vuoto());m.blocchi=R}dopo()};
const scorta=k=>{prima();M[cur].blocchi.push(k>1?[vuoto(),vuoto()]:[vuoto()]);dopo()};el('sc1').onclick=()=>scorta(1);el('sc2').onclick=()=>scorta(2);
el('ann').onclick=()=>{if(storia.length){M=JSON.parse(storia.pop());dopo();ripunta()}};
const ripunta=async()=>{try{const r=await invia('punti',{m:M});if(r.ok){Object.assign(P,r.punti);disegna()}}catch(_){}};
el('sop').onchange=e=>{prima();M[cur].sopra=e.target.value;dopo();ripunta()};
el('sopt').onclick=()=>{prima();M.forEach(m=>m.sopra=M[cur].sopra||'');dopo();ripunta()};
el('sopq').onclick=async()=>{await invia('stato',{m:M,campi:CM});const r=await invia('posizione_quadro',{p:M[cur].sopra});if(r.ok)rifatto(r);else dimmi('Non ho scritto nulla: '+r.errore)};
el('rif').onchange=e=>{prima();M.forEach(m=>m.rif=e.target.checked);dopo()};
el('rip').onclick=()=>{prima();M=JSON.parse(JSON.stringify(D.zero));cur=Math.min(cur,M.length-1);sel=null;dopo();ripunta()};
async function svg(){return (await invia('disegno',{m:M[cur]})).svg}
async function anteprima(){const n=cur,s=await svg();if(n===cur)el('dis').innerHTML=s.join('')}
el('ved').onclick=()=>{const d=el('dis');d.hidden=!d.hidden;el('ved').textContent=d.hidden?'Vedi disegno':'Nascondi disegno';el('ved').setAttribute('aria-expanded',!d.hidden);if(!d.hidden)anteprima()};
function scarica(t,n,tipo){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{type:tipo}));a.download=n;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5e3)}
const nf=()=>'Morsettiera '+M[cur].nome.replace(/[^\w -]/g,'');
el('sv').onclick=async()=>(await svg()).forEach((s,i,a)=>scarica(s,nf()+(a.length>1?' '+(i+1):'')+'.svg','image/svg+xml'));
el('cs').onclick=()=>{const c=x=>'"'+String(/^[=@]/.test(x)?"'"+x:x).replace(/"/g,'""')+'"',R=[['Morsettiera','Morsetto','Tipo','Piano','Filo','Punto nello schema','Lato alto','Lato basso']];
 M[cur].blocchi.forEach((b,i)=>b.forEach((l,j)=>(l.p.length?l.p:[null]).forEach(u=>R.push([M[cur].nome,i+1,b.length>1?'doppio':'singolo',j+1,u?P[u].n:l.n||'scorta',u?P[u].pos:'',u?P[u].a.join(' + '):'',u?P[u].b.join(' + '):'']))));
 scarica('\ufeff'+R.map(r=>r.map(c).join(';')).join('\r\n'),nf()+'.csv','text/csv')};
el('st').onclick=()=>print();const inserisci=n=>applica({scelte:{},m:M,disegna:n});
el('mi1').onclick=()=>inserisci([M[cur].nome]);el('mit').onclick=()=>inserisci(M.map(x=>x.nome).filter(x=>x!==D.senza));el('mis').onclick=()=>inserisci([]);
// dati
const GD=D.dati;let gi=Object.keys(GD)[0],gx=false;
const gmsg=t=>{el('gm').textContent=t};
function gtab(){const g=GD[gi];
 el('gn').innerHTML=Object.keys(GD).map(k=>`<button class=m data-k="${k}" aria-pressed=${k===gi}>${esc(GD[k].titolo)}${GD[k].mio?' *':''}</button>`).join('');
 el('gt').innerHTML='<tr>'+g.colonne.map(c=>`<th title="${esc(g.spiega.colonne[c]||'')}">${esc(c)}`).join('')+'<th></tr>'+g.righe.map((x,i)=>`<tr data-i=${i}>`+g.colonne.map(c=>{const o=g.scelte[c],a=`data-c="${esc(c)}" aria-label="${esc(c)}"`;
  return '<td>'+(o?`<select ${a}>${(o.includes(x[c])?o:[x[c],...o]).map(v=>`<option${v===x[c]?' selected':''}>${esc(v)}</option>`).join('')}</select>`:g.fisse.includes(c)?esc(x[c]):`<input type=text ${a} value="${esc(x[c])}">`)}).join('')+(g.fisse.length?'<td>':'<td><button class="m gd" aria-label="Elimina riga">×</button>')+'</tr>').join('');
 el('gde').innerHTML=g.spiega.testo.slice(0,1).map(x=>`<p>${esc(x)}</p>`).join('')+'<dl>'+g.colonne.filter(c=>g.spiega.colonne[c]).map(c=>`<dt>${esc(c)}<dd>${esc(g.spiega.colonne[c])}`).join('')+'</dl>'+g.spiega.testo.slice(1).map(x=>`<p>${esc(x)}</p>`).join('');
 el('gp').hidden=g.fisse.length>0;el('gr').disabled=!g.mio;gmsg(g.mio?'Stai usando la tua versione (*).':'Stai usando i valori di partenza.');el('gc').value=''}
function gfil(){const t=el('gc').value.toLowerCase();q('tr[data-i]',el('gt')).forEach(r=>r.hidden=t&&!Object.values(GD[gi].righe[r.dataset.i]).join(' ').toLowerCase().includes(t))}
el('gc').oninput=gfil;
el('gn').onclick=e=>{const b=e.target.closest('button');if(!b)return;if(gx&&!confirm('Hai modifiche non salvate in questa tabella. Le perdi?'))return;if(gx)return location.reload();gi=b.dataset.k;try{sessionStorage.gi=gi}catch(_){}gtab()};
el('gt').oninput=e=>{const c=e.target.dataset.c;if(!c)return;GD[gi].righe[e.target.closest('tr').dataset.i][c]=e.target.value;gx=true;gmsg('Modifiche da salvare.')};
el('gt').onclick=e=>{if(e.target.classList.contains('gd')){GD[gi].righe.splice(e.target.closest('tr').dataset.i,1);gx=true;gtab();gmsg('Riga tolta: premi Salva.')}};
el('gp').onclick=()=>{const g=GD[gi];g.righe.push(Object.fromEntries(g.colonne.map(c=>[c,g.scelte[c]?g.scelte[c][0]:''])));gx=true;gtab();gmsg('Riga aggiunta in fondo: compilala e premi Salva.');const v=q('tr[data-i] input',el('gt'));v.length&&q('input',q('tr[data-i]',el('gt')).pop())[0].focus()};
const gfatto=r=>{if(!r.ok){gmsg(r.errore);return}gx=false;history.replaceState(null,'','#dati');location.reload()};
el('gs').onclick=async()=>gfatto(await invia('salva_dati',{nome:gi,righe:GD[gi].righe}));
el('gr').onclick=async()=>{if(confirm('Rimetto i valori di partenza di questa tabella? La tua versione resta come file .bak.'))gfatto(await invia('ripristina_dati',{nome:gi}))};
el('ga').onclick=async()=>{const r=await invia('apri_dati',{});gmsg(r.ok?'Cartella: '+r.cartella:r.errore)};
addEventListener('beforeunload',e=>{if(gx)e.preventDefault()});
try{if(GD[sessionStorage.gi])gi=sessionStorage.gi}catch(_){}
gtab();
// distinta
let VO=[],vs=null,vt=null;const adatto=(v,c)=>{const p=(v.simbolo||'').toLowerCase().split(',').map(x=>x.trim()).filter(Boolean);return!p.length||p.some(x=>(c.nome+' '+c.tipo).toLowerCase().includes(x))};
async function cerca(){const t=el('cq').value,r=await invia('cerca',{t});if(t!==el('cq').value)return;VO=r.voci||[];vs=null;
 el('cn').textContent=r.totale?(r.trovate>VO.length?`Prime ${VO.length} voci su ${r.trovate}: restringi la ricerca.`:`${r.trovate} ${r.trovate===1?'voce':'voci'}.`)+' Trascina una voce sul componente, oppure cliccala e poi premi "Metti qui".'+(r.esempio?' Questo è il catalogo di esempio: il tuo nasce quando aggiungi i codici o salvi dalla pagina del catalogo.':''):'Il catalogo è vuoto. Compila i codici e aggiungili con il pulsante qui sotto, oppure metti un file catalogo.csv nella cartella personale.';mostraV()}
function mostraV(){el('cv').innerHTML=VO.map((v,i)=>`<button class=voce draggable=true data-v=${i} aria-pressed=${vs===i}><b>${esc(v.designation)}</b> ${esc(v.manufacturer)}<small>${esc(v.description)}${v.simbolo?' ['+esc(v.simbolo)+']':''}</small></button>`).join('')}
function assegna(v,c){for(const k of ['designation','description','manufacturer','supplier'])if(v[k])setta(c,k,v[k]);
 el('msg').textContent=adatto(v,c)?`${v.designation} messo su ${c.sigla||c.nome}.`:`Attenzione: ${v.designation} nel catalogo è "${v.simbolo}", ma ${c.sigla||c.nome} è "${c.nome}".`;vs=null;mostraV();tabella();salva()}
el('c3').onclick=()=>open('catalogo');addEventListener('focus',()=>{if(!el('vd').hidden&&vs===null)cerca()});
el('cq').oninput=()=>{clearTimeout(vt);vt=setTimeout(cerca,200)};
el('cv').onclick=e=>{const b=e.target.closest('.voce');if(b){vs=vs===+b.dataset.v?null:+b.dataset.v;mostraV();tabella()}};
let vd_=null;el('cv').addEventListener('dragstart',e=>{const b=e.target.closest('.voce');if(b){vd_=+b.dataset.v;e.dataTransfer.setData('text/plain','x')}});
el('tdi').addEventListener('dragover',e=>{const z=vd_===null?null:e.target.closest('tr[data-i]');via();if(z){e.preventDefault();z.classList.add('sopra')}});
el('tdi').addEventListener('drop',e=>{const z=e.target.closest('tr[data-i]');if(vd_===null||!z)return;e.preventDefault();const v=VO[vd_];vd_=null;via();assegna(v,DI[z.dataset.i])});
document.addEventListener('dragend',()=>{vd_=null});
el('ca').onclick=async()=>{const R=DI.filter(c=>val(c,'designation')).map(c=>({designation:val(c,'designation'),description:val(c,'description'),manufacturer:val(c,'manufacturer'),supplier:val(c,'supplier'),simbolo:c.nome.replace(/,/g,' ')}));
 const r=await invia('cataloga',{righe:R});el('msg').textContent=r.ok?`Aggiunte ${r.aggiunte} voci al catalogo.`:r.errore;cerca()};
const CD=[['designation',"Numero dell'articolo"],['description','Descrizione testuale'],['manufacturer','Costruttore'],['supplier','Fornitore'],['quantity','Q.tà']],DI=D.dist,CM=D.campi||{};
const val=(c,k)=>CM[c.u]&&k in CM[c.u]?CM[c.u][k]:c.campi[k];
const cambiati=()=>Object.values(CM).reduce((a,v)=>a+Object.keys(v).length,0);
function setta(c,k,v){if(v.trim()===c.campi[k]){if(CM[c.u]){delete CM[c.u][k];if(!Object.keys(CM[c.u]).length)delete CM[c.u]}}else(CM[c.u]=CM[c.u]||{})[k]=v.trim()}
const uguali=c=>DI.filter(x=>x!==c&&x.nome===c.nome&&x.testo===c.testo);
let td;function salva(){conta();clearTimeout(td);td=setTimeout(()=>invia('stato',{m:M,campi:CM}).catch(()=>{}),400)}
function riepilogo(){const n=DI.filter(c=>!val(c,'designation')).length;el('rd').textContent=`${DI.length} componenti, ${n} senza numero dell'articolo.`+(cambiati()?` Campi modificati: ${cambiati()}.`:'')}
function tabella(){const t=el('ce').value.toLowerCase(),so=el('sm').checked;
 el('tdi').innerHTML='<tr><th>Etichetta<th>Componente'+CD.map(x=>'<th>'+x[1]).join('')+'<th></tr>'+DI.map((c,i)=>({c,i})).filter(({c})=>(!so||!val(c,'designation'))&&(!t||(c.sigla+c.nome+c.testo+CD.map(x=>val(c,x[0])).join(' ')).toLowerCase().includes(t))).map(({c,i})=>`<tr data-i=${i}><td><b>${esc(c.sigla||'senza sigla')}</b><small>${esc(c.pos)}</small><td>${esc(c.nome)}<small>${esc(c.testo)}</small>${CD.map(([k,n])=>`<td><input type=text data-k=${k} aria-label="${n} di ${esc(c.sigla||c.nome)}" value="${esc(val(c,k))}" ${k==='quantity'?'placeholder=1 style="min-width:3rem;width:3.5rem"':''}>`).join('')}<td>${vs!==null?'<button class="m me">Metti qui</button> ':''}${/[A-Z]{2,}.*\d|\d.*[A-Z]{2,}/.test(c.testo)&&!/^[\d,.]+ ?KW$/i.test(c.testo)?'<button class="m us" title="Mette il testo del simbolo nel codice">Usa testo</button> ':''}${uguali(c).length?`<button class="m cp">Copia su ${uguali(c).length} simili</button>`:''}</tr>`).join('');riepilogo()}
el('tdi').oninput=e=>{const r=e.target.closest('tr');setta(DI[r.dataset.i],e.target.dataset.k,e.target.value);riepilogo();salva()};
el('tdi').onclick=e=>{const b=e.target.closest('button');if(!b)return;const c=DI[b.closest('tr').dataset.i];
 if(b.classList.contains('me'))return assegna(VO[vs],c);if(b.classList.contains('us'))setta(c,'designation',c.testo.split(' · ')[0]);else for(const x of uguali(c))for(const [k] of CD)if(val(c,k))setta(x,k,val(c,k));tabella();salva()};
el('sm').onchange=tabella;el('ce').oninput=tabella;
const csv=R=>'\ufeff'+R.map(r=>r.map(x=>{x=String(x);if(/^[=@]/.test(x))x="'"+x;return'"'+x.replace(/"/g,'""')+'"'}).join(';')).join('\r\n');
el('c1').onclick=()=>scarica(csv([['Etichetta','Dove','Componente','Testo sul simbolo',...CD.map(x=>x[1])],...DI.map(c=>[c.sigla,c.pos,c.nome,c.testo,...CD.map(x=>val(c,x[0])||(x[0]==='quantity'?'1':''))])]),'Elenco componenti.csv','text/csv');
el('c2').onclick=()=>{const G=new Map();for(const c of DI){const k=val(c,'designation')||c.nome+'|'+c.testo,g=G.get(k)||{c,q:0,s:[]};g.q+=parseFloat((val(c,'quantity')||'1').replace(',','.'))||1;if(c.sigla)g.s.push(c.sigla);G.set(k,g)}
 const R=[["Numero dell'articolo",'Descrizione testuale','Costruttore','Fornitore','Quantità','Etichette']];for(const {c,q:n,s} of G.values())R.push([val(c,'designation'),val(c,'description')||c.nome+(c.testo?' - '+c.testo:''),val(c,'manufacturer'),val(c,'supplier'),n,s.sort(cmp).join(', ')]);
 for(const [t,f] of [['Morsetto singolo',b=>b.length<2],['Morsetto doppio',b=>b.length>1&&!b[1].d],['Morsetto doppio con diodo',b=>b.length>1&&b[1].d]]){const x=M.filter(m=>m.nome!==D.senza).map(m=>[m.nome,m.blocchi.filter(f).length]).filter(z=>z[1]);if(x.length)R.push(['',t,'','',x.reduce((a,z)=>a+z[1],0),x.map(z=>z[0]+' ('+z[1]+')').join(', ')])}
 scarica(csv(R),'Distinta materiali.csv','text/csv')};
const viste={tc:'vc',tm:'vm',tp:'vp',tb:'vb',td:'vd',tl:'vl',tg:'vg'},nomi_v={tc:'controllo',tl:'carichi',tm:'morsettiere',tp:'plc',tb:'parametri',td:'distinta',tg:'dati'};
q('.schede button').forEach(b=>b.onclick=()=>{for(const k in viste)el(viste[k]).hidden=k!==b.id;q('.schede button').forEach(x=>x.setAttribute('aria-selected',x===b));history.replaceState(null,'',location.pathname+location.search+'#'+nomi_v[b.id]);const z=q('[data-ap]',el(viste[b.id]))[0];if(z)z.prepend(el('ap'))});
el(Object.keys(nomi_v).find(k=>location.hash==='#'+nomi_v[k])||q('.schede button')[0].id).click();
tabella();cerca();
disegna();conta();
"""


CSS += """
.marchio{display:flex;align-items:center;gap:10px;font-size:1.05rem;font-weight:600;margin:0 0 8px;color:inherit}.marchio img{width:36px;height:36px}.marchio+h1{margin-top:0}"""


def icona():
    """Icona del programma come indirizzo da mettere dentro la pagina ("" se il file manca)"""
    f = QUI / "immagini/icona.svg"
    return "data:image/svg+xml;base64," + base64.b64encode(f.read_bytes()).decode() if f.exists() else ""


def html_carichi(c):
    h = html.escape
    o = ["<h2>Catena dei motori</h2><p>Una riga per motore, risalendo i fili fino alla prima protezione.</p><div class=largo><table><tr>" +
         "".join("<th>" + t for t in ("Motore", "Dove", "Potenza", "Protezione", "Comando", "Inverter", "Morsetti", "Cavo", "Manca")) + "</tr>"]
    for r in c.catena:
        o.append("<tr>" + "".join("<td%s>%s" % (" class=attenzione" if i == 8 and x != "completa" else "", h(x)) for i, x in enumerate(r)) + "</tr>")
    o.append("</table></div>" + ("" if c.catena else "<p>Nessun motore trovato.</p>"))
    o.append("<h2>Carico sulle fasi</h2>")
    if not c.carichi:
        return "".join(o) + "<p>Nessun carico con la potenza scritta e l'alimentazione ricostruibile.</p>"
    m = max(c.fasi.values()) or 1
    o.append("<div class=fasi>" + "".join("<span>%s</span><i><b style='width:%.0f%%'></b></i><span>%.1f A</span>" % (k, v / m * 100, v) for k, v in c.fasi.items()) + "</div>")
    v = ["Potenza dei carichi letti: %.1f kW" % c.kw_totali, "corrente della fase più carica: %.1f A" % m, "squilibrio: %.0f%%" % c.squilibrio]
    if c.generale:
        v.append("generale trovato: %s da %g A" % c.generale[:2])
    if c.serve:
        v.append("taglia minima con %g%% di riserva: %g A" % (REGOLE["riserva_generale_percento"], c.serve))
    o.append("<p>%s.</p>" % h("; ".join(v)))
    o.append("<div class=largo><table><tr><th>Carico<th>Dove<th>Tipo<th>Potenza<th>Fasi<th>Corrente per fase</tr>")
    for z in c.carichi:
        o.append("<tr>" + "".join("<td>" + h(x) for x in (z["sigla"], z["pos"], z["tipo"], "%.2f kW" % z["kw"], "-".join(z["fasi"]), "%.1f A" % z["i"])) + "</tr>")
    o.append("</table></div>")
    if c.non_stimati:
        o.append("<p><b>Non compresi nel totale, perché manca la potenza:</b> %s.</p>" % h(", ".join("%s (%s, %s)" % x for x in c.non_stimati)))
    o.append("<p>Stesse regole del calcolatore quadri: cos φ %g, %g V trifase e bifase, %g V monofase; i motori trifase sotto %g kW contano il massimo della termica. "
             "Tutto acceso insieme, senza spunti né contemporaneità. Da %g kW in su il rendimento non è considerato: la corrente reale è un po' più alta.</p>" % (
                 REGOLE["cos_fi"], REGOLE["tensione_trifase"], REGOLE["tensione_monofase"], REGOLE["termica_sotto_kW"], REGOLE["termica_sotto_kW"]))
    return re.sub(r"(?<=\d)\.(?=\d)", ",", "".join(o))


CSS += """
.due{display:grid;grid-template-columns:270px minmax(0,1fr);gap:20px;align-items:start}.due aside{position:sticky;top:8px}.due h2{margin:0 0 4px}#cv{max-height:55vh;overflow-y:auto;margin:8px 0}
.voce{display:block;width:100%;text-align:left;padding:7px 10px;margin:0 0 5px;cursor:grab;overflow-wrap:anywhere}.voce[aria-pressed=true]{border-color:var(--i);outline:1px solid var(--i)}tr.sopra{outline:2px dashed var(--i);outline-offset:-2px}@media(max-width:800px){.due{grid-template-columns:minmax(0,1fr)}.due aside{position:static}}
.fasi{display:grid;grid-template-columns:2rem minmax(0,1fr) 5rem;gap:6px 10px;align-items:center;max-width:560px;margin:8px 0 12px}.fasi i{background:color-mix(in srgb,var(--s) 18%,transparent);height:16px}.fasi b{display:block;height:100%;background:var(--i)}.fasi span:nth-child(3n){text-align:right;font-variant-numeric:tabular-nums}"""


def rapporto(c, nome, gettone=None, mors=None, copia=""):
    h, conta = html.escape, collections.Counter(e[0] for e in c.esiti)
    o = ["<!DOCTYPE html><html lang=it><meta charset=utf-8><meta name=viewport content='width=device-width'>",
         "<title>%s - %s</title>%s<style>%s</style><p class=marchio>%s%s</p><h1>%s</h1>" % (h(nome), NOME, "<link rel=icon href='%s'>" % icona() if icona() else "", CSS, "<img src='%s' alt=''>" % icona() if icona() else "", NOME, h(nome)),
         "<p>%d pagine, %d simboli, %d fili controllati. Le posizioni sono pagina-riga-colonna, come nei rimandi di QET.</p>" % (len(c.pagine), len(c.simboli), len(c.fili))]
    o.append(copia)
    o += ["<p class=attenzione>%s</p>" % h(n) for n in c.note]
    if gettone:
        o.append("<div class=schede role=tablist><button role=tab id=tl aria-selected=true>Motori e carichi</button><button role=tab id=tp aria-selected=false>PLC</button><button role=tab id=tb aria-selected=false>Parametri</button><button role=tab id=tm aria-selected=false>Morsettiere</button><button role=tab id=td aria-selected=false>Distinta</button><button role=tab id=tc aria-selected=false>Controllo</button><button role=tab id=tg aria-selected=false>Dati</button></div>")
        o.append(HTML_MORS.replace("__QUADRO__", html.escape(REGOLE["posizioni_quadro"]) or "niente") + HTML_PLC + HTML_BLOCCO + HTML_DIST + HTML_DATI + "<div id=vl hidden><p>Protezioni, comandi, cavi e correnti dei motori e carico sulle fasi, letti dallo schema. Qui si guarda soltanto.</p>" + html_carichi(c) + "</div><div id=vc>")
        o.append("<p>Errori e punti da verificare trovati nello schema. Spunta le correzioni giuste, modifica il testo se serve e premi \"Applica\".</p><div class='att azioni' data-ap><button class=p id=ap>Applica</button>")
        if REGOLE["sigle_standard"] or REGOLE["standard_ordine_pagine"]:
            o.append("<label><input type=checkbox%s onchange=\"location.href=location.pathname+(this.checked?'?standard=1':'')+'#controllo'\"> Controlla anche lo standard aziendale (sigle e ordine delle pagine)</label>" % (" checked" if c.con_standard else ""))
        o.append("</div>")
    if gettone and c.proposte:
        o.append("<section class=c><h2>Correzioni</h2>")
        per = collections.OrderedDict()
        for p in c.proposte:
            per.setdefault(p["gruppo"], []).append(p)
        for g, v in per.items():
            o.append("<h2>%s</h2>" % h(g))
            if g == "Fusibili e termiche":
                o.append("<p>Qui la taglia la scrivi tu. Cambia solo la scritta sullo schema: se il fusibile montato è sbagliato, va sostituito anche nel quadro.</p>")
            if sum(1 for p in v if p["dopo"]) > 1:
                o.append("<p><button class='m tutte' data-g='%s'>Seleziona o deseleziona tutte</button></p>" % h(g, True))
            o.append("<div class=largo><table><tr><th><th>Dove<th>Cosa<th>Adesso<th>Diventa</tr>")
            for p in v:
                o.append("<tr data-id=%d data-g='%s' data-w='%s'><td class=s><input class=k type=checkbox aria-label='Applica'%s><td class=d>%s<td>%s%s%s<td>%s<td><input class=t type=text aria-label='Nuovo testo' value=\"%s\"></tr>" % (
                    p["id"], h(g, True), h(p["prima"], True), " checked" if p["scelta"] else "", h(p["dove"]), h(p["cosa"]),
                    "<small>%s</small>" % h(p["nota"][:1].upper() + p["nota"][1:]) if p["nota"] else "",
                    " <button class='m diz'>È giusta</button>" if g == "Ortografia" else "", h(p["prima"].strip()) or "vuoto", h(p["dopo"], True)))
            o.append("</table></div>")
        o.append("</section>")
    o.append("<h2>Segnalazioni</h2><fieldset>")
    for g, t in ((ERR, "Errori"), (ATT, "Da verificare"), (INFO, "Informazioni")):
        o.append("<label class=%s><input type=checkbox checked onchange=\"document.body.classList.toggle('no-%s',!this.checked)\"> %s: %d</label>" % (g, g, t, conta[g]))
    o.append("</fieldset>")
    per = collections.OrderedDict()
    for e in c.esiti:
        per.setdefault(e[1], []).append(e)
    for g, v in per.items():
        v.sort(key=lambda e: (ERR, ATT, INFO).index(e[0]))
        o.append("<h2>%s</h2><table><tr><th>Livello<th>Dove<th>Cosa</tr>" % h(g))
        for grav, _, dove, cosa in v:
            o.append("<tr class=r-%s><td class='g %s'>%s<td class=d>%s<td>%s</tr>" % (grav, grav, {ERR: "Errore", ATT: "Verifica", INFO: "Info"}[grav], h(dove), h(cosa)))
        o.append("</table>")
    o.append("<h2>Riepilogo protezioni</h2><p>Confronto indicativo tra taglia, sezione dei fili (portate per posa B1, 40 °C, senza raggruppamento) e corrente stimata dai kW. "
             "Non verifica cortocircuito, spunto, curva, selettività completa né i limiti dati dai costruttori.</p>"
             "<div class=largo><table><tr><th>Sigla<th>Taglia<th>Fili a valle<th>Carico<th>Corrente<th>Esito<th>Dove</tr>")
    for r in getattr(c, "tabella", []):
        o.append("<tr>" + "".join("<td>" + h(x) for x in r) + "</tr>")
    o.append("</table></div>")
    if not gettone:
        o.append(html_carichi(c))
    if gettone:
        o.append("</div><div class=barra><p id=msg role=status></p></div>")
        o.append("<script>%s</script>" % (JS % json.dumps(gettone) + JS_MORS.replace("__DATI__", json.dumps(mors).replace("<", "\\u003c")) + JS_PLC + JS_BLOCCO))
    return "\n".join(o)


def dati_pagina():
    r = {}
    for n, (titolo, col, tipi) in SCHEMI.items():
        k = col.split(";")
        r[n] = dict(titolo=titolo, colonne=k, righe=tabella(n), spiega=spiegazioni(n), mio=(PERSONALE / (n + ".csv")).exists(),
                    scelte={c: v for c, v in tipi.items() if isinstance(v, list)}, fisse=[k[0], k[2]] if n in A_RIGHE else [])
    return r


def file_tabella_io(f):
    return f.with_name(f.stem + "_tabella_io.csv")


def coppia(f):
    """(originale, copia di lavoro). Si può aprire l'uno o l'altra: "x.qet" e "x_controllo.qet" sono lo stesso lavoro."""
    if f.stem.endswith(CODA) and f.with_name(f.stem[:-len(CODA)] + f.suffix).exists():
        return f.with_name(f.stem[:-len(CODA)] + f.suffix), f
    return f, f.with_name(f.stem + CODA + ".qet")


def attivo(f):
    """Il file su cui si lavora: la copia se c'è già, altrimenti l'originale"""
    f, copia = coppia(f)
    return copia if copia.exists() else f


def scrivi_file(p, dati):
    """Scrive tutto o niente: se qualcosa va storto il file di prima resta intero"""
    q = p.with_name(p.name + ".tmp")
    q.write_bytes(dati)
    os.replace(q, p)


def scrivi_copia(c, f, dati):
    """Aggiorna la copia di lavoro. L'originale non si tocca; la versione precedente resta in <nome>_controllo.bak."""
    f, copia = coppia(f)
    if c.file != attivo(f) or c.file.read_bytes() != c.dati:
        raise ValueError("lo schema è cambiato nel frattempo (l'hai salvato in QET?): ricarica questa pagina e riprova")
    if dati == c.dati:
        raise ValueError("nessuna modifica scelta")
    scrivi_file(copia.with_suffix(".bak"), c.dati)
    scrivi_file(copia, dati)
    return copia


def ripristina(f, cosa):
    """annulla: scambia la copia con la versione precedente. riparti: si torna all'originale."""
    f, copia = coppia(f)
    bak = copia.with_suffix(".bak")
    if cosa == "annulla":
        if not bak.exists():
            raise ValueError("non c'è una versione precedente")
        prima, adesso = bak.read_bytes(), attivo(f).read_bytes()
        scrivi_file(bak, adesso)
        scrivi_file(copia, prima)
        return "Rimessa la versione precedente di %s. Premi ancora per tornare indietro." % copia.name
    if copia.exists():
        os.replace(copia, bak)
    return "Si riparte dall'originale. La copia di prima si recupera con \"Annulla ultima modifica\"."


def plc_pagina(f):
    """Dati della scheda PLC. La tabella salvata accanto allo schema viene ricaricata da sola."""
    mod, voci, miei = tabella("moduli_plc"), collections.OrderedDict(), {v["designation"] for v in catalogo()}
    for m in mod:
        v = voci.setdefault(m["Codice"], dict(c=m["Codice"], d=(m["Marca"] + " " + m["Descrizione"]).strip(), t=[]))
        v["t"].append(m["Tipo"])
        v["mio"] = m["Codice"] in miei or any(genera_plc.della_serie(x, m["Codice"]) for x in miei)
    r = dict(codici=sorted(voci.values(), key=lambda v: not v["mio"]), comuni=dict(DI=REGOLE["plc_comune_ingressi"], DO=REGOLE["plc_comune_uscite"]), moduli=[], errore="", file=file_tabella_io(f).name)
    if file_tabella_io(f).exists():
        try:
            r["moduli"] = plc_leggi(file_tabella_io(f).read_bytes())
        except (OSError, genera_plc.Errore) as e:
            r["errore"] = str(e)
    return r


def plc_leggi(dati):
    if isinstance(dati, bytes):
        try:
            dati = dati.decode("utf-8-sig")
        except UnicodeDecodeError:
            dati = dati.decode("cp1252", "replace")
    return genera_plc.moduli(genera_plc.leggi_testo(dati), tabella("moduli_plc"), REGOLE)


def plc_testo(M):
    d = io.StringIO()
    w = csv.DictWriter(d, genera_plc.COLONNE, delimiter=";", extrasaction="ignore", lineterminator="\r\n")
    w.writeheader()
    w.writerows(genera_plc.righe(M))
    return d.getvalue()


def salva_tabella_io(f, M):
    t = file_tabella_io(f)
    if t.exists():
        t.with_suffix(".bak").write_bytes(t.read_bytes())
    t.write_bytes(plc_testo(M).encode("utf-8-sig"))
    return t


def file_excel_plc(f):
    t = file_tabella_io(coppia(f)[0])
    return t.with_suffix(".xlsx"), t.with_suffix(".json")


def plc_excel(cosa, x, M, f):
    """Tabella I/O in Excel. Esportando si salva anche la tabella della scheda; leggendo si aggiornano solo i canali a video.
    La base (cosa c'era nella tabella all'esportazione o all'ultima lettura) distingue le modifiche fatte in Excel da quelle fatte a video."""
    coppia_ = file_excel_plc(f)
    fx, fj = coppia_
    tab = tabella_excel.fogli_plc(M)

    def leggi():
        dati, fogli, mem = leggi_excel(coppia_)
        mia = x.get("base") or {}
        return fogli, mem, mia["base"] if mia.get("segno") == mem["segno"] else mem["base"]
    if cosa == "plc_excel":
        non_aperta(fx)
        if fx.exists() and not x.get("forza"):
            try:
                fogli, mem, base = leggi()
                n = len(tabella_excel.modifiche(tab, fogli, base)[1])
            except ValueError:
                n = -1
            if n:
                return {"chiedi": "Nella tabella Excel ci sono %s. Esportando di nuovo viene rifatta e si perdono. Continuo?" % ("%d modifiche non ancora lette" % n if n > 0 else "dati che non riesco a leggere o a verificare")}
        segno = scrivi_excel(fx, tab)
        scrivi_file(fj, json.dumps(dict(segno=segno, grigie=tabella_excel.grigie(tab), base=tabella_excel.valori(tab)), ensure_ascii=False).encode("utf-8"))
        salva_tabella_io(coppia(f)[0], M)
        if x.get("apri", True):
            apri(fx)
        return {"messaggio": "Creata la tabella %s, accanto allo schema. Compila le colonne con il titolo blu, salvala e poi premi \"Importa da Excel\"." % fx.name}
    fogli, mem, base = leggi()
    avvisi = []
    tabella_excel.controlla_ordine(tab, fogli, base, mem.get("grigie", {}), avvisi)
    mod, righe, altri = tabella_excel.modifiche(tab, fogli, base)
    letta = tabella_excel.come_letta(tab, fogli, base)
    canali = tabella_excel.canali_plc(M)
    for (chiave, _, p), v in mod.items():
        canali[chiave][2][p] = v
    altri = [a.replace("valori dello schema", "valori della scheda PLC").replace("nello schema", "nella scheda PLC") for a in altri]
    return dict(moduli=M, righe=righe, quanti=len(righe), avvisi=avvisi + altri, base=dict(segno=mem["segno"], base=letta), file=fx.name,
                ora=time.strftime("%H:%M", time.localtime(fx.stat().st_mtime)))


def plc(cosa, x, f, c=None):
    """Richieste della scheda PLC. c: lo schema controllato, serve solo per plc_inserisci."""
    mod, M = tabella("moduli_plc"), x.get("m") or []
    if cosa == "plc_leggi":
        return {"moduli": plc_leggi(x["testo"])}
    if cosa == "plc_nuovo":
        usate = {m["sigla"] for m in M}
        sigla = x.get("sigla") or next("A%d" % n for n in range(1, len(M) + 2) if "A%d" % n not in usate)
        return {"modulo": genera_plc.nuovo(M, sigla, x["codice"].strip(), mod, REGOLE, x.get("tipi"))}
    err = genera_plc.verifica(M, mod, REGOLE)
    if cosa == "plc_controlla":
        return {"errori": err if M else [], "moduli": None if err else genera_plc.moduli(genera_plc.righe(M), mod, REGOLE)}
    if err:
        raise ValueError("\n".join(err))
    if cosa == "plc_testo":
        return {"testo": plc_testo(M)}
    if cosa in ("plc_excel", "plc_excel_leggi"):
        return plc_excel(cosa, x, M, f)
    f = coppia(f)[0]
    if cosa == "plc_inserisci":     # prima lo schema: se non si può, non si scrive nulla
        pronti = genera_plc.prepara(genera_plc.righe(M), mod, REGOLE)
        dati, n = c.inserisci_plc(pronti, lambda v, uscite, numero: genera_plc.genera(v, not x.get("stabile"), uscite=uscite, numero=numero))
        out = scrivi_copia(c, f, dati)
    t = salva_tabella_io(f, M)
    if x.get("base"):       # le modifiche lette da Excel ora sono salvate: la prossima lettura parte da qui
        fj = file_excel_plc(f)[1]
        mem = json.loads(fj.read_text(encoding="utf-8")) if fj.exists() else {}
        if mem.get("segno") == x["base"]["segno"]:
            scrivi_file(fj, json.dumps(dict(mem, base=x["base"]["base"]), ensure_ascii=False).encode("utf-8"))
    if cosa == "plc_salva":
        return {"messaggio": "Salvata in %s." % t.name}
    if cosa == "plc_inserisci":
        d = Controllo(out, c.con_standard)
        d.esegui()
        a, b = (collections.Counter(e[0] for e in z.esiti) for z in (c, d))
        r = ["Aggiornata la copia %s: %d pagine PLC in fondo allo schema (%d moduli)." % (out.name, n["nuove"], n["moduli"])]
        if n["sostituite"]:
            r.append("Sostituite %d pagine PLC create in precedenza." % n["sostituite"])
        r.append("Segnalazioni: errori da %d a %d, da verificare da %d a %d." % (a[ERR], b[ERR], a[ATT], b[ATT]))
        if n["collegate"]:
            r.append("Frecce di alimentazione collegate a quelle dello schema: %d." % n["collegate"])
        avvisi = []
        if n["persi"]:
            avvisi.append("Frecce di rimando da ricollegare, il loro filo non c'è più nelle pagine PLC: %s." % ", ".join(n["persi"]))
        if n["fermi"]:
            avvisi.append("Non inseriti, perché già disegnati in pagine fatte a mano, modificate o collegate al resto: %s. Le modifiche alla tabella per questi moduli vanno riportate a mano." % "; ".join(n["fermi"]))
        if n["usate"]:
            avvisi.append("Sigla già usata da un altro simbolo: %s." % "; ".join(n["usate"]))
        return {"messaggio": " ".join(r), "avvisi": avvisi}
    pronti = genera_plc.prepara(genera_plc.righe(M), mod, REGOLE)
    P = genera_plc.genera(pronti, not x.get("stabile"))
    out = f.with_name(f.stem + "_plc.qet")
    if out.exists():
        shutil.copyfile(str(out), str(out.with_suffix(".bak")))
    scrivi_file(out, P.xml().encode("utf-8"))
    dubbi = sorted({b["c"]["Codice"] for g in pronti.values() for b in g.values() if "VERIF" in b["c"]["Fonte pin"]})
    return {"messaggio": "Creato %s: %d moduli, %d pagine. Tabella salvata in %s.%s" % (
        out.name, len(M), len(P.pag), t.name, " Pin da verificare sul manuale: %s." % ", ".join(dubbi) if dubbi else "")}


def modifica_parametri(c, f, regole, scrivi):
    """Scheda Parametri: anteprima, oppure modifiche applicate alla copia di lavoro."""
    mod, righe, avvisi = blocco.modifiche(c, regole)
    r = dict(righe=righe[:300], quanti=len(righe), avvisi=avvisi)
    if not scrivi:
        return r
    if not mod:
        raise ValueError("niente da cambiare con queste scelte")
    out = scrivi_copia(c, f, c._scrivi(mod))
    return dict(r, messaggio="Aggiornata la copia %s: %d modifiche." % (out.name, len(righe)))


def file_excel(f):
    f = coppia(f)[0]
    return f.with_name(f.stem + "_parametri.xlsx"), f.with_name(f.stem + "_parametri.json")


def non_aperta(fx):
    if fx.with_name(".~lock.%s#" % fx.name).exists() or fx.with_name("~$" + fx.name).exists():
        raise ValueError("la tabella risulta aperta: chiudila in Excel o LibreOffice e riprova. Se è già chiusa (per esempio dopo un blocco del computer), aprila e richiudila una volta")


def scrivi_excel(fx, c):
    """Scrive la tabella, tenendo una copia .bak di quella di prima. Restituisce il segno che la riconosce."""
    if fx.exists():
        shutil.copyfile(str(fx), str(fx.with_name(fx.name + ".bak")))
    segno = secrets.token_hex(8)
    try:
        scrivi_file(fx, tabella_excel.scrivi_xlsx(c, segno))
    except PermissionError:
        raise ValueError("non riesco a scrivere la tabella: se è aperta in Excel, chiudila e riprova")
    return segno


def leggi_excel(file):
    """file: la tabella e la sua memoria. -> (byte del file, fogli, memoria). La memoria dice com'era lo schema all'esportazione: serve a capire cosa ha cambiato l'utente."""
    x, j = file
    if not x.exists():
        raise ValueError("la tabella non c'è ancora: premi prima \"Esporta in Excel\"")
    dati = x.read_bytes()
    segno, fogli = tabella_excel.leggi_xlsx(dati)
    try:
        mem = json.loads(j.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        mem = {}
    if mem.get("segno") != segno:
        raise ValueError("questa tabella non è l'ultima esportata per questo schema: esportala di nuovo")
    return dati, fogli, mem


def base_excel(mem, c):
    """Valori di partenza: dopo un \"Annulla\" si torna a quelli di prima, così le modifiche nella tabella si possono riapplicare"""
    return next((s["base"] for s in reversed(mem["strati"]) if s["v"] == versione(c)), mem["strati"][-1]["base"])


def excel(cosa, x, c, f):
    """Scheda Parametri, tabella Excel: esporta, legge (anteprima), applica alla copia di lavoro."""
    fx, fj = file_excel(f)
    if cosa == "excel_esporta":
        non_aperta(fx)
        if fx.exists() and not x.get("forza"):
            try:
                _, fogli, mem = leggi_excel((fx, fj))
                n = len(tabella_excel.modifiche(c, fogli, base_excel(mem, c))[1])
            except ValueError:
                n = -1
            if n:
                return {"chiedi": "Nella tabella ci sono %s. Esportando di nuovo la tabella viene rifatta e si perdono. Continuo?" % ("%d modifiche non ancora applicate" % n if n > 0 else "dati che non riesco a leggere o a verificare")}
        segno = scrivi_excel(fx, c)
        scrivi_file(fj, json.dumps(dict(segno=segno, grigie=tabella_excel.grigie(c), strati=[dict(v=versione(c), base=tabella_excel.valori(c))]), ensure_ascii=False).encode("utf-8"))
        if x.get("apri", True):
            apri(fx)
        return {"messaggio": "Creata la tabella %s, accanto allo schema. Modificala, salvala e poi premi \"Importa da Excel\"." % fx.name}
    dati, fogli, mem = leggi_excel((fx, fj))
    tabella_excel.controlla_ordine(c, fogli, base_excel(mem, c), mem.get("grigie", {}))
    mod, righe, avvisi = tabella_excel.modifiche(c, fogli, base_excel(mem, c))
    letto = hashlib.sha1(dati).hexdigest()
    r = dict(righe=righe[:300], quanti=len(righe), avvisi=avvisi, letto=letto, ora=time.strftime("%H:%M", time.localtime(fx.stat().st_mtime)), file=fx.name)
    if cosa == "excel_leggi":
        return r
    if x.get("letto") != letto:
        raise ValueError("la tabella è stata salvata di nuovo dopo la lettura: premi \"Importa da Excel\" e ricontrolla l'elenco")
    if not mod:
        raise ValueError("nella tabella non c'è niente di cambiato")
    prima = dict(v=versione(c), base=base_excel(mem, c))
    out = scrivi_copia(c, f, c._scrivi(mod))
    mem["strati"] = [prima, dict(v=versione(Controllo(out)), base=tabella_excel.come_letta(c, fogli, prima["base"]))]
    scrivi_file(fj, json.dumps(mem, ensure_ascii=False).encode("utf-8"))
    return dict(r, messaggio="Aggiornata la copia %s: %d modifiche dalla tabella Excel." % (out.name, len(righe)))


def apri(p):
    """Apre un file o una cartella con il programma del computer"""
    if sys.platform == "win32":
        os.startfile(str(p))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def apri_cartella(d):
    d.mkdir(exist_ok=True)
    apri(d)


def versione(c):
    """Impronta dello schema mostrato: una pagina rimasta indietro non può applicare modifiche a uno schema diverso"""
    return hashlib.sha1(c.dati).hexdigest()[:12]


def resta_campi(c, campi):
    """Campi di distinta compilati e non ancora presenti nello schema"""
    r = {u: {k: x for k, x in v.items() if c.simboli[u].info.get(k, "").strip() != x} for u, v in campi.items() if u in c.simboli}
    return {u: v for u, v in r.items() if v}


def striscia(f):
    """Riga in alto: su quale file si sta lavorando e come tornare indietro"""
    h = html.escape
    f, copia = coppia(f)
    bak = copia.with_suffix(".bak").exists()
    if copia.exists():
        r = "Stai lavorando sulla copia <b>%s</b>: ogni modifica la aggiorna. L'originale <b>%s</b> resta com'era." % (h(copia.name), h(f.name))
        if f.stat().st_mtime > copia.stat().st_mtime:
            r += "<br><span class=attenzione>L'originale è stato salvato dopo la copia: per partire da quello nuovo premi \"Riparti dall'originale\".</span>"
        r += "<br>Se la copia è aperta in QET: salvala e chiudila prima di modificare qui, poi riaprila."
    else:
        r = "Stai guardando l'originale <b>%s</b>. Alla prima modifica nasce la copia <b>%s</b>, poi si aggiorna sempre quella." % (h(f.name), h(copia.name))
    return "<div class=copia><p>%s</p><p>%s%s</p></div>" % (r, "<button class=m id=cp_ann>Annulla ultima modifica</button> " if bak else "", "<button class=m id=cp_rip>Riparti dall'originale</button>" if copia.exists() else "")


ALTRE = {}      # pagine degli altri programmi accese da qui: {nome: (indirizzo, [ora dell'ultima richiesta])}


def vai_a(risposta, nome):
    """Accende, la prima volta, la pagina "catalogo" o "nuovo" e ci manda il browser."""
    if nome not in ALTRE:
        ALTRE[nome] = archivio.avvia() if nome == "catalogo" else nuovo_progetto.avvia(nuovo_progetto.cartella_documenti())
    risposta.send_response(302)
    risposta.send_header("Location", ALTRE[nome][0])
    risposta.send_header("Cache-Control", "no-store")
    risposta.send_header("Content-Length", "0")
    risposta.end_headers()


def in_uso(ultimo):
    """Qualche pagina è ancora aperta? Ognuna si fa viva ogni 30 secondi."""
    return time.time() - max([ultimo[0]] + [u[0] for _, u in ALTRE.values()]) < 180


PAGINA_AVVIO = """<!DOCTYPE html><html lang=it><meta charset=utf-8><meta name=viewport content='width=device-width'><title>QET Toolkit</title>
<link rel=icon href='__ICONA__'><style>__CSS__
.avvio{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px;margin:24px 0}.avvio button{font-size:1.125rem;padding:14px 20px;width:100%}</style>
<p class=marchio><img src='__ICONA__' alt=''>QET Toolkit</p><h1>Da dove vuoi partire?</h1>
<div class=avvio><div><button class=p id=s>Apri uno schema</button><p>PLC, morsettiere, parametri, distinta, controllo. L'originale non viene modificato.</p></div>
<div><button id=n>Nuovo progetto</button><p>Crea uno schema nuovo con la copertina già compilata.</p></div>
<div><button id=k>Apri il catalogo</button><p>Cerca, modifica e aggiungi i codici dei materiali.</p></div></div><p id=m role=status></p>
<script>const el=i=>document.getElementById(i);el('n').onclick=()=>open('nuovo');el('k').onclick=()=>open('catalogo');
el('s').onclick=async()=>{el('s').disabled=true;el('m').className='';el('m').textContent='Scegli il file nella finestra che si è aperta. Se non la vedi, è dietro al browser.';
 try{const r=await(await fetch('scegli',{method:'POST'})).json();if(r.url){el('m').textContent='Apro lo schema...';location.href=r.url;return}el('m').className=r.errore?'errore':'';el('m').textContent=r.errore||'Nessuno schema scelto.'}
 catch(e){el('m').className='errore';el('m').textContent='Il programma non risponde: riavvialo.'}el('s').disabled=false};
addEventListener('pageshow',()=>{el('s').disabled=false;el('m').textContent=''});setInterval(()=>fetch('vivo',{method:'POST'}).catch(()=>{}),30000)</script></html>"""


def avvio(standard=False):
    """Programma aperto senza uno schema: pagina con schema, nuovo progetto e catalogo.
    La finestra di scelta del file si apre dal filo principale, come vuole tkinter su Windows."""
    gettone, ultimo, chiede, risposta = secrets.token_urlsafe(16), [time.time()], threading.Event(), queue.Queue()
    occupato = threading.Lock()

    class Pagina_avvio(http.server.BaseHTTPRequestHandler):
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
            nome = self.path.rsplit("/", 1)[1]
            if nome in ("nuovo", "catalogo"):
                return vai_a(self, nome)
            self._invia(PAGINA_AVVIO.replace("__CSS__", CSS).replace("__ICONA__", icona()), "text/html")

        def do_POST(self):
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            r = {}
            if self.path.endswith("/scegli"):
                if occupato.acquire(blocking=False):
                    chiede.set()
                    r = risposta.get()
                    if "url" not in r:
                        occupato.release()
                else:
                    r = {"errore": "Uno schema è già aperto o lo stai scegliendo. Per aprirne un altro avvia di nuovo il programma."}
            self._invia(json.dumps(r), "application/json")

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pagina_avvio)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/%s/" % (s.server_port, gettone)
    print("Pagina di avvio:", url, flush=True)
    webbrowser.open(url)
    try:
        while in_uso(ultimo):
            if not chiede.wait(1):
                continue
            chiede.clear()
            try:
                f = scegli()
                ultimo[0] = time.time()
                if not f:
                    risposta.put({})
                    continue
                f = attivo(Path(f))
                c = Controllo(f, standard)
                c.esegui()
                scrivi_rapporto(c, f)
            except Exception as e:
                risposta.put({"errore": "Non riesco a leggere lo schema: %s" % e})
                continue
            return servi(c, f, lambda u: risposta.put({"url": u}))
    except KeyboardInterrupt:
        pass


def scrivi_rapporto(c, f):
    out = f.with_name(coppia(f)[0].stem + "_controllo.html")
    out.write_text(rapporto(c, f.stem), encoding="utf-8")
    return out


def servi(c, f, mostra=webbrowser.open):
    """Pagina locale, visibile solo da questo computer, con i pulsanti per applicare le correzioni."""
    gettone, ultimo = secrets.token_urlsafe(16), [time.time()]
    f, copia = coppia(f)
    file_m = f.with_name(f.stem + "_lavoro.json")

    def leggi_mors():
        try:
            v = json.loads(file_m.read_text(encoding="utf-8"))
            return {m["nome"]: m for m in v["m"]}, v.get("campi") or {}
        except (OSError, ValueError, KeyError, TypeError):
            return {}, {}

    def dati_mors(c):
        zero = c.morsettiere_iniziali()
        mors, campi = leggi_mors()
        return dict(punti=c.punti, pos=c.posizioni(), zero=zero, m=c.morsettiere_iniziali(mors), senza=SENZA_NOME, dist=c.componenti(), dati=dati_pagina(), quadro=REGOLE["posizioni_quadro"], plc=plc_pagina(f), testi=dict(par=blocco.PARAMETRI, ora=blocco.attuali(c), colori=list(blocco.COLORI)), v=versione(c),
                    campi=resta_campi(c, campi))
    stato = {"c": c}

    class Pagina_web(http.server.BaseHTTPRequestHandler):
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
            if self.path.endswith("/catalogo"):
                return vai_a(self, "catalogo")
            vuole = self.path.endswith("?standard=1")
            try:
                cambiato = stato["c"].file != attivo(f) or attivo(f).read_bytes() != stato["c"].dati
            except OSError:
                cambiato = True
            if cambiato or stato["c"].con_standard != vuole or stato.pop("rifai", False):
                try:
                    n = Controllo(attivo(f), vuole)
                    n.esegui()
                    stato["c"] = n
                except (OSError, ET.ParseError, ValueError) as e:
                    return self._invia("Non riesco a rileggere lo schema: %s" % e, "text/plain", 500)
            self._invia(rapporto(stato["c"], f.stem, gettone, dati_mors(stato["c"]), striscia(f)), "text/html")

        def do_POST(self):
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            cosa = self.path.rsplit("/", 1)[1]
            corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                if cosa in ("applica", "blocco_prova", "blocco_scrivi", "plc_inserisci", "excel_esporta", "excel_leggi", "excel_scrivi") and self.headers.get("X-Versione") != versione(stato["c"]):
                    raise ValueError("questa pagina non è aggiornata: ricaricala e riprova")
                if cosa == "vivo":
                    r = {}
                elif cosa in ("annulla", "riparti"):
                    r = {"ok": True, "messaggio": ripristina(f, cosa)}
                elif cosa == "parola":
                    w = json.loads(corpo)["parola"].strip().lower()
                    PERSONALE.mkdir(exist_ok=True)
                    with open(file_personale("parole_personali.txt"), "a", encoding="utf-8") as d:
                        d.write(w + "\n")
                    r = {"ok": True}
                elif cosa == "applica":
                    x = json.loads(corpo)
                    r = {"ok": True, "messaggio": applica(stato["c"], f, x)}
                    if x.get("m"):
                        file_m.write_text(json.dumps({"m": x["m"], "campi": leggi_mors()[1]}, ensure_ascii=False), encoding="utf-8")
                elif cosa == "stato":
                    file_m.write_text(json.dumps(json.loads(corpo), ensure_ascii=False), encoding="utf-8")
                    r = {"ok": True}
                elif cosa == "cerca":
                    v, n = cerca_catalogo(str(json.loads(corpo).get("t", "")))
                    r = {"ok": True, "voci": v, "trovate": n, "totale": len(catalogo(True)), "esempio": not file_personale("catalogo.csv").exists()}
                elif cosa == "cataloga":
                    r = {"ok": True, "aggiunte": aggiungi_catalogo(json.loads(corpo)["righe"])}
                elif cosa in ("salva_dati", "ripristina_dati"):
                    x = json.loads(corpo)
                    if cosa == "salva_dati":
                        salva_tabella(x["nome"], x["righe"])
                    else:
                        ripristina_tabella(x["nome"])
                    stato["rifai"] = True
                    r = {"ok": True}
                elif cosa == "posizione_quadro":
                    r = {"ok": True, "messaggio": posizione_quadro(json.loads(corpo)["p"])}
                    stato["rifai"] = True
                elif cosa == "apri_dati":
                    apri_cartella(PERSONALE)
                    r = {"ok": True, "cartella": str(PERSONALE)}
                elif cosa in ("plc_leggi", "plc_nuovo", "plc_controlla", "plc_testo", "plc_excel", "plc_excel_leggi", "plc_salva", "plc_crea", "plc_inserisci"):
                    r = dict(plc(cosa, json.loads(corpo), f, stato["c"]), ok=True)
                elif cosa in ("blocco_prova", "blocco_scrivi"):
                    r = dict(modifica_parametri(stato["c"], f, json.loads(corpo)["r"], cosa == "blocco_scrivi"), ok=True)
                elif cosa in ("excel_esporta", "excel_leggi", "excel_scrivi"):
                    r = dict(excel(cosa, json.loads(corpo), stato["c"], f), ok=True)
                elif cosa == "disegno":
                    m = json.loads(corpo)["m"]
                    stato["c"].punti = stato["c"].punti_morsettiera([m])
                    r = {"ok": True, "svg": stato["c"].svg_morsettiera(m)}
                elif cosa == "punti":
                    r = {"ok": True, "punti": stato["c"].punti_morsettiera(json.loads(corpo)["m"])}
                else:
                    r = {"ok": False, "errore": "richiesta sconosciuta"}
            except Exception as e:
                r = {"ok": False, "errore": str(e)}
            self._invia(json.dumps(r), "application/json")

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pagina_web)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/%s/" % (s.server_port, gettone)
    print("Pagina delle correzioni:", url)
    print("Il programma si chiude da solo dopo che chiudi la pagina (oppure Ctrl+C).", flush=True)
    mostra(url)
    try:
        while in_uso(ultimo):
            time.sleep(1)
    except KeyboardInterrupt:
        pass


def applica(c, f, richiesta):
    scelte = {int(k): v for k, v in richiesta.get("scelte", {}).items() if v.strip()}
    mors = richiesta.get("m") or []
    if mors:
        c.punti = c.punti_morsettiera(mors)
    spostati = {u: m["nome"] for m in mors for b in m["blocchi"] for l in b for u in l["p"]
                if u in c.punti and c.punti[u]["m"] != m["nome"] and m["nome"] != SENZA_NOME}
    dati, pagine = c.correggi(scelte, spostati, richiesta.get("campi")), 0
    lista = [m for m in mors if m["nome"] in richiesta.get("disegna", [])]
    if lista:
        dati, pagine = c.aggiungi_pagine(dati, lista)
    out = scrivi_copia(c, f, dati)
    d = Controllo(out, c.con_standard)
    d.esegui()
    n, v = (collections.Counter(e[0] for e in z.esiti) for z in (d, c))
    fatto = [(len(scelte), "correzione", "correzioni"), (len(spostati), "filo spostato", "fili spostati"),
             (sum(len(v) for v in (richiesta.get("campi") or {}).values()), "campo di distinta", "campi di distinta"),
             (pagine, "pagina di morsettiera inserita in fondo allo schema", "pagine di morsettiera inserite in fondo allo schema")]
    r = "Aggiornata la copia %s: %s." % (out.name, ", ".join("%d %s" % (k, a if k == 1 else b) for k, a, b in fatto if k) or "tolte le pagine di prima")
    if lista:
        r += " Le trovi qui: %s." % ", ".join("pag. %s" % p.folio for p in d.pagine[-pagine:])
    return r + " Segnalazioni: errori da %d a %d, da verificare da %d a %d." % (v[ERR], n[ERR], v[ATT], n[ATT])


def scegli():
    try:
        r = subprocess.run(["zenity", "--file-selection", "--title=Scegli lo schema", "--file-filter=*.qet"], capture_output=True, text=True)
        return r.stdout.strip()
    except OSError:
        pass
    try:
        import tkinter
        from tkinter import filedialog
        w = tkinter.Tk()
        w.withdraw()
        w.attributes("-topmost", True)
        return filedialog.askopenfilename(title="Scegli lo schema", filetypes=[("QElectroTech", "*.qet")])
    except Exception:
        return ""


def errore(t):
    try:
        subprocess.run(["zenity", "--error", "--no-markup", "--text=" + t])
    except OSError:
        pass
    sys.exit(t)


def installa():
    """Linux: aggiunge il programma al menu delle applicazioni e ad "Apri con" sui file .qet."""
    d = Path.home() / ".local/share/applications"
    d.mkdir(parents=True, exist_ok=True)
    io = str(Path(__file__).resolve()).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    (d / "controlla-qet.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=QET Toolkit\nComment=Strumenti per gli schemi QElectroTech: PLC, morsettiere, parametri, distinta, controllo\n"
        "Exec=python3 \"%s\" %%f\nIcon=%s\nTerminal=false\nMimeType=application/x-qet-project;\nCategories=Office;\n" % (io, QUI / "immagini/icona.svg"), encoding="utf-8")
    print("Fatto: cerca \"QET Toolkit\" tra le applicazioni. Se sposti la cartella, ripeti questo comando.")


def main():
    for u in (sys.stdout, sys.stderr):
        if hasattr(u, "reconfigure"):
            u.reconfigure(errors="replace")
    if "--installa" in sys.argv:
        return installa()
    try:
        carica_regole()
    except ValueError as e:
        errore("Dati non validi in %s. Correggi il file, oppure toglilo dalla cartella personale per tornare ai valori di partenza." % e)
    if (QUI / "regole.json").exists():
        print("Nota: regole.json non è più usato, i valori ora stanno nelle cartelle dati e personale.")
    nomi = [a for a in sys.argv[1:] if not a.startswith("--")]
    solo_rapporto = "--stampa" in sys.argv or "--rapporto" in sys.argv
    if not nomi and not solo_rapporto:
        return avvio("--standard" in sys.argv)
    f = nomi[0] if nomi else scegli()
    if not f:
        sys.exit("Nessuno schema scelto.\n" + __doc__)
    f = Path(f)
    print("Controllo %s..." % f.name, flush=True)
    if not solo_rapporto:
        f = attivo(f)
        print("Lavoro su %s" % f.name, flush=True)
    try:
        c = Controllo(f, "--standard" in sys.argv)
    except (OSError, ET.ParseError, ValueError) as e:
        errore("Non riesco a leggere %s: %s" % (f, e))
    c.esegui()
    out = scrivi_rapporto(c, f)
    n = collections.Counter(e[0] for e in c.esiti)
    print("Errori: %d   Da verificare: %d   Informazioni: %d" % (n[ERR], n[ATT], n[INFO]))
    print("Rapporto:", out)
    for t in c.note:
        print(t)
    if "--stampa" in sys.argv:
        for e in c.esiti:
            print(" | ".join(e))
    elif "--rapporto" in sys.argv:
        webbrowser.open(out.resolve().as_uri())
    else:
        servi(c, f)


if __name__ == "__main__":
    main()
