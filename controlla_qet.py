#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Copyright (C) 2026 the QET Toolkit authors. SPDX-License-Identifier: GPL-2.0-or-later
"""QET Toolkit: checks and edits QElectroTech diagrams (.qet) from a page in the browser. Linux and Windows.

Run "python3 controlla_qet.py --help" for the usage. Standard library only, Python 3.8 or later.
The original diagram is kept in TOOLKIT_DATA before the first change and is never written again.

HOW THIS FILE IS ORGANISED (in this order)
  1. Editable data        the CSV files of "dati" and "personale": reading, checking, saving; catalogue of articles
  2. Diagram model        Simbolo (symbol) and Pagina (page), plus helpers that cut and insert bytes in the file
  3. Controllo            the heart: reads the .qet, rebuilds the electrical nets, runs the checks (list in esegui),
                          collects findings (segna) and corrections (proponi), builds terminal strips and parts list,
                          and writes the corrected copy (correggi)
  4. Page                 HTML_..., JS_... and CSS: one block per tab. The page is a single HTML text, no external files
  5. Actions of the page  one function per tab (plc, excel, confronta...), called by the web server
  6. Web server           avvio = start page, servi = page of a diagram. It listens only on this computer, on a free port,
                          and every address contains a random token

THREE RULES THAT EXPLAIN MANY CHOICES
  - The .qet is never written again from the XML tree: the program replaces only the bytes that change, so everything it
    does not understand stays exactly as QElectroTech wrote it. Then it reads the result again and compares it.
  - A check that is not sure says "to be verified", not "error"; a correction is applied only if the user ticks it.
  - Numbers and words that depend on habits or standards are in the CSV files, not in the code.

OTHER FILES
  blocco.py           bulk changes            tabella_excel.py    Excel files, reading and writing
  confronto.py        compare two revisions   genera_plc.py       PLC pages from an I/O table
  pagine_plc.py       PLC pages touched by hand   numeri_fili.py    repeated wire numbers
  cartella_lavoro.py  where the files of a job are, renaming and tidying up
  nuovo_progetto.py   new project and cover   catalogo.py         page of the articles catalogue
  aggiornamenti.py    updates QElectroTech itself, the only part that uses the internet
  lingua.py           translations: messages are written in Italian here, "lingue/en.csv" holds the English

GLOSSARY (names are in Italian)
  schema diagram        pagina page          simbolo symbol       sigla label (K1)     morsetto terminal
  morsettiera strip     filo wire            fili_rete wires of a net                  rete electrical net
  cartiglio title block copertina cover      distinta parts list  carico load          protezione protection
  taglia rating         portata ampacity     sezione cross-section                     fase phase
  quadro panel          bobina coil          contatto contact     rimando cross reference
  esiti findings        ERR error            ATT to be verified   INFO information     proposte corrections
  scelte chosen ones    copia copy           annulla undo         riparti start again  scheda tab
  leggi read            scrivi write         salva save           apri open            cerca search
  prova preview         togli remove         aggiungi add         vecchio/nuovo old/new
  dati data             personale own data   regole rules         voce item            riga/righe row/rows

The code was written with Claude (Anthropic).
"""
import base64
import bisect
import collections
import copy
import csv
import datetime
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
import tempfile
import threading
import time
import webbrowser
import xml.parsers.expat
import xml.etree.ElementTree as ET
from pathlib import Path

import blocco
from cartella_lavoro import RAPPORTO, accanto, attivo, breve, copia_di, coppia, nome as nome_lavoro, piano, precedente, principale, rinomina, riordina, vecchio
try:
    import aggiornamenti
except ImportError:      # the page can be left out where the program must never use the internet
    aggiornamenti = None
import catalogo as archivio
import confronto
import genera_plc
import lingua
import nuovo_progetto
import numeri_fili
import pagine_plc
import stile
import tabella_excel
from lingua import t as T

# ---------------- EDITABLE DATA ----------------
# Tables, words and habits are in CSV files, not here:
#   dati/        generic values, the same for everybody
#   personale/   your own versions: when a file is also here, this one wins
# They are changed from the "Data" tab of the page, or with Excel or LibreOffice.
QUI = Path(__file__).resolve().parent
DATI, PERSONALE = QUI / "dati", QUI / "personale"
# file: (title, columns, {column: "n" compulsory number, "n?" optional number, "t" compulsory text, [allowed values]})
SCHEMI = {
    "protezioni_motore": ("Termiche e salvamotori", "kW;Min A;Max A;Avviamento;Scritta vicina;Nota", {"kW": "n", "Min A": "n", "Max A": "n", "Avviamento": ["diretto", "stella-triangolo"]}),
    "fusibili": ("Fusibili", "Apparecchio;Tensione V;Valore;Unita;Fusibile A;Nota", {"Apparecchio": "t", "Tensione V": "n?", "Valore": "n", "Unita": ["kW", "W", "VA", "A"], "Fusibile A": "n"}),
    "portata_fili": ("Portata dei fili", "Sezione mm2;Portata A;Nota", {"Sezione mm2": "n", "Portata A": "n"}),
    "impostazioni": ("Impostazioni", "Voce;Valore;Spiegazione", {"Voce": "t", "Valore": "t"}),
    "controlli": ("Controlli attivi", "Controllo;Attivo;Spiegazione", {"Controllo": "t", "Attivo": ["si", "no"]}),
    "parole": ("Parole", "Tipo;Parola;Diventa", {"Tipo": ["marca", "sinonimi", "frase", "corretta", "preferita"], "Parola": "t"}),
    "pagine": ("Pagine", "Tipo;Testo;Unita", {"Tipo": ["esclusa", "morsettiere", "copertina", "ordine"], "Testo": "t"}),
    "sigle_standard": ("Sigle standard", "Simbolo contiene;Morsetti minimi;Regola;Sigla;Descrizione", {"Simbolo contiene": "t", "Morsetti minimi": "n?", "Regola": ["inizia con", "contiene"], "Sigla": "t"}),
    "moduli_plc": ("Moduli PLC", "Codice;Marca;Descrizione;Tipo;Canali;Pin;Passo;Alimentazioni;Comuni;Fonte pin", {"Codice": "t", "Tipo": list(genera_plc.TIPI), "Canali": "n", "Passo": "n?"}),
    "indirizzi_plc": ("Indirizzi PLC", "Serie;Insieme a;Tipo;Primo;Conteggio;Salto;Nota", {"Serie": "t", "Tipo": ["DI", "DO", "AI", "AO"], "Primo": "t", "Conteggio": ["canale", "continuo", "parola"], "Salto": "n?"}),
}
NOTA_CSV = re.compile(r'\s*"?#')          # explanation lines in the CSV files: skipped when reading the data
A_RIGHE = ("impostazioni", "controlli")     # here the personal file may contain only the changed rows
# columns that say which row of the program a personal row comes from
CHIAVI = {"moduli_plc": ["Codice", "Tipo"], "protezioni_motore": ["kW", "Avviamento", "Scritta vicina"], "fusibili": ["Apparecchio", "Tensione V", "Valore", "Unita"],
          "parole": ["Tipo", "Parola"], "pagine": ["Tipo", "Testo"], "sigle_standard": ["Simbolo contiene", "Sigla"], "portata_fili": ["Sezione mm2"], "indirizzi_plc": ["Serie", "Insieme a", "Tipo"]}
AGGIORNATE = ("moduli_plc", "protezioni_motore", "fusibili", "portata_fili", "parole", "pagine", "sigle_standard")       # a personal version of these keeps receiving the new rows of the program
PARTENZA = lambda: PERSONALE / "partenza"             # rows of the program when the personal version was saved
REGOLE = {}
POTENZIALI_COMUNI = TITOLO_MORSETTIERE = TITOLI_ESCLUSI = None      # filled in by carica_regole
PORTATA, TAGLIE, PAROLE_TECNICHE, PAROLE_PREFERITE = {}, [], set(), set()
# Wire numbers that count as "not filled in".
FILO_VUOTO = {"", "_"}
# Symbols that normally have no label (word in the path of the symbol).
SENZA_SIGLA = re.compile(r"terre|earth|diode|scherm|ecran|network_supplies|/plc/", re.I)
# ----------------------------------------------------

SENZA_NOME = "(SENZA NOME)"
# PLC addresses. Siemens ones (I0.0, %Q1.7, E0.0, A0.0) are recognised everywhere. Omron CJ/CP (0.00, 100.15) and NX (I001, Q500,
# AI109) look like settings and labels: they count only on PLC symbols (see Simbolo.indirizzi).
IND_SIEMENS = re.compile(r"^%?[IQEA]\d+\.[0-7]$")
IND_OMRON = re.compile(r"^(\d{1,4}\.(0\d|1[0-5])|[IQ]\d{3,5}|A[IQO]\d{1,5})$")
RISERVA = re.compile(r"^\W*(RISERVA|SCORTA|LIBERO|SPARE)\b", re.I)
GENERATA = re.compile(r"^(?:MORSETTIERA|TERMINAL STRIP) (.+?)(?: \(\d+/\d+\))? - (?:GENERATA|GENERATED)$")
TITOLO_DISEGNO = r"(?:MORSETTIERA|TERMINAL STRIP)\s+(\S+)"       # text above every terminal strip drawing
# symbols made by genera_plc.py, in the category "plc" (or plc_2, plc_3... when the first one is still in use)
SIMBOLO_PLC = re.compile(r"import/plc(_\d+)?/(canale|modulo)_\w+\.elmt$")
BOBINE_PLC = ("/bobine3.elmt", "/bobina_rele.elmt")       # coil of the interface relays: the one of QElectroTech, and ours of the first tests
PAGINA_PLC = re.compile(r"import/plc(_\d+)?/(canale_(di|do|ai|ao|net|enc)(_pin_lungo)?|modulo_\w+|elenco_codici_\d+|campo_d[io](_lungo)?|bobina_rele|bobine3|borne_continuite|morsetto|potenziale|alimentazione(_alto)?(_larga)?|01coming_arrow|02going_arrow)\.elmt$")
CATEGORIA_PLC = re.compile(r"plc(_\d+)?$")
FORMATO_PAGINA = {"title", "order", "folio", "cols", "colsize", "rows", "rowsize", "displaycols", "displayrows", "height", "version"}
TAG_XML = re.compile(rb"<[^\s/>]+(?:\s+[^\s=]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*\s*(/?)>")
RIMANDI = ("next_report", "previous_report")
NOME = stile.NOME
ERR, ATT, INFO = "errore", "attenzione", "info"


def num(s):
    """Wire number without spaces and without notes in brackets, e.g. '11001 (CHA GIALLO)' -> '11001'."""
    return re.sub(r"\s*\(.*?\)\s*", "", s or "").strip()


def testo_html(s):
    """Plain text of a QET free text, which is stored as a full HTML document."""
    s = re.sub(r"<style.*?</style>", " ", s or "", flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def numero(t):
    """Number written by a person: decimal comma or point."""
    return float(str(t).strip().replace(",", "."))


def errori_righe(nome, righe, inizio=2):
    """[(index of the row, column, message)] of a data table, checked against SCHEMI. inizio: line of the file where the data start."""
    err, chiavi = [], {}
    for i, x in enumerate(righe):
        n, prima = i + inizio, len(err)
        for col, tipo in SCHEMI[nome][2].items():
            v = x.get(col, "")
            if isinstance(tipo, list):
                if v not in tipo:
                    err.append((i, col, "riga %d, %s: \"%s\" non va bene, scrivi %s" % (n, col, v, " oppure ".join(tipo))))
            elif not v:
                if tipo != "n?":
                    err.append((i, col, "riga %d: manca %s" % (n, col)))
            elif tipo != "t":
                try:
                    if not 0 <= numero(v) < 1e9:
                        raise ValueError
                except ValueError:
                    err.append((i, col, "riga %d, %s: \"%s\" non è un numero valido" % (n, col, v)))
        bene = len(err) == prima
        if nome in A_RIGHE or nome == "moduli_plc":
            k = (x["Codice"].upper(), x["Tipo"]) if nome == "moduli_plc" else x.get("Voce") or x.get("Controllo")
            if k in chiavi:
                err.append((i, "Codice" if nome == "moduli_plc" else next(iter(x)), "riga %d: %s è scritto due volte" % (n, " ".join(k) if nome == "moduli_plc" else k)))
            chiavi[k] = i
        if nome == "protezioni_motore" and bene and numero(x["Min A"]) > numero(x["Max A"]):
            err.append((i, "Min A", "riga %d: il minimo è più alto del massimo" % n))
        if nome == "moduli_plc" and bene:
            if len(x["Pin"].split()) != numero(x["Canali"]):
                err.append((i, "Pin", "riga %d: %d pin per %s canali" % (n, len(x["Pin"].split()), x["Canali"])))
            for col in ("Alimentazioni", "Comuni"):
                for z in x.get(col, "").split():
                    if len(z.split(":")) != 3 or not all(z.split(":")):
                        err.append((i, col, "riga %d, %s: \"%s\" va scritto come pin:nome:potenziale" % (n, col, z)))
        if nome == "indirizzi_plc" and bene and not re.match(r"[A-Z]+\d+$|D[IO]\+1$" if x["Conteggio"] == "parola" else r"[A-Z]+\d{3,}$", x["Primo"]):
            err.append((i, "Primo", "riga %d: primo indirizzo non valido: %s" % (n, x["Primo"])))
        if nome in ("pagine", "sigle_standard"):
            col = "Testo" if nome == "pagine" else "Simbolo contiene"
            try:
                re.compile(x.get(col) or "")
            except re.error:
                err.append((i, col, "riga %d: testo di ricerca non valido" % n))
    return err


def controlla_righe(nome, righe, inizio=2):
    """The messages of errori_righe."""
    return [x[2] for x in errori_righe(nome, righe, inizio)]


def spiegazioni(nome):
    """Lines starting with # at the top of dati/<name>.csv, also shown by the Data tab: {"testo": [sentences], "colonne": {column: how to fill it in}}."""
    r = {"testo": [], "colonne": {}}
    for x in (DATI / (nome + ".csv")).read_text(encoding="utf-8-sig").splitlines():
        if NOTA_CSV.match(x):
            x = (next(csv.reader([x.strip()], delimiter=";"))[0] if x.lstrip().startswith('"') else x).strip().rstrip(";,").lstrip("# ").strip()
            k, _, v = x.partition(": ")
            if k in SCHEMI[nome][1].split(";"):
                r["colonne"][k] = v
            elif x:
                r["testo"].append(x)
    return r


def righe_csv(dati):
    """(rows, number of note lines) of a CSV. Accepts UTF-8 or the Windows encoding and ; , or tab, because the file may come back from Excel."""
    try:
        t = dati.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = dati.decode("cp1252", "replace")
    linee = t.splitlines()
    note = sum(1 for x in linee if NOTA_CSV.match(x))
    linee = [x for x in linee if not NOTA_CSV.match(x)] or [""]
    prima = linee[0]
    return [r for r in csv.reader(linee, delimiter=max(";,\t", key=prima.count)) if any(x.strip() for x in r)], note


def csv_da_confrontare(nome, dati):
    """Rows of a CSV chosen by the user, to be compared with the table in use. The columns are found by their title, in any order: those missing are not compared."""
    if nome not in SCHEMI and nome not in SPECIALI:
        raise ValueError("tabella sconosciuta")
    righe, _ = righe_csv(dati)
    if nome == "parole_personali":
        v = [w for r in righe for x in r for w in x.split()]
        return {"colonne": ["Parola"], "righe": [dict(Parola=w) for w in dict.fromkeys(v) if w != "Parola"], "ignorate": []}
    voluta = SPECIALI[nome][1] if nome in SPECIALI else SCHEMI[nome][1].split(";")
    testa = [x.strip() for x in righe[0]] if righe else []
    posto = {c: next((i for i, t in enumerate(testa) if t.lower() == c.lower()), None) for c in voluta}
    manca = [c for c in chiave_dati(nome) if posto[c] is None]
    if manca:
        raise ValueError("nel CSV manca la colonna %s: la prima riga deve avere i titoli della tabella" % ", ".join(manca))
    col = [c for c in voluta if posto[c] is not None]
    v = [{c: " ".join(r[posto[c]].split()) if posto[c] < len(r) else "" for c in col} for r in righe[1:]]
    return {"colonne": col, "righe": v, "ignorate": [t for t in testa if t and t.lower() not in [c.lower() for c in voluta]]}


def leggi_tabella(f, nome):
    """Reads one CSV table as a list of {column: value}."""
    righe, note = righe_csv(f.read_bytes())
    testa, voluta = [x.strip() for x in righe[0]] if righe else [], SCHEMI[nome][1].split(";")
    vecchia = nome == "moduli_plc" and testa[:len(voluta) - 1] == [x for x in voluta if x != "Comuni"]     # saved before the column Comuni existed
    if testa[:len(voluta)] != voluta and not vecchia:
        raise ValueError("la prima riga deve essere %s" % ";".join(voluta))
    v = [dict(zip(testa if vecchia else voluta, [x.strip() for x in r] + [""] * len(voluta))) for r in righe[1:]]
    for x in v if vecchia else ():
        al = x["Alimentazioni"].split()
        com = [z for z in al if z.count(":") and genera_plc.e_comune(x["Tipo"], z.split(":")[1])]
        x.update(Alimentazioni=" ".join(z for z in al if z not in com), Comuni=" ".join(com))
    err = controlla_righe(nome, v, 2 + note)
    if err:
        raise ValueError("; ".join(err[:5]))
    return v


def tabella(nome, solo_generica=False):
    """Rows of a table: the version in personale/ wins over the one in dati/.
    For the tables in A_RIGHE the personal file holds only the changed rows, which are merged into the generic ones.
    """
    f, mio = DATI / (nome + ".csv"), PERSONALE / (nome + ".csv")
    try:
        g = leggi_tabella(f, nome)
        if solo_generica or not mio.exists():
            return g
        f = mio
        m = leggi_tabella(f, nome)
    except (OSError, ValueError) as e:
        raise ValueError("%s/%s: %s" % (f.parent.name, f.name, e))
    if nome in AGGIORNATE and (PARTENZA() / f.name).exists():
        try:
            return unisci(m, leggi_tabella(PARTENZA() / f.name, nome), g, CHIAVI[nome])
        except (OSError, ValueError):
            return m
    if nome not in A_RIGHE:
        return m
    k = SCHEMI[nome][1].split(";")[0]
    mie = {x[k]: x for x in m}
    strane = set(mie) - {x[k] for x in g}
    if strane:
        raise ValueError("%s/%s: voce sconosciuta: %s" % (f.parent.name, f.name, ", ".join(sorted(strane))))
    return [dict(x, **{c: v for c, v in mie.get(x[k], {}).items() if v and c != "Spiegazione"}) for x in g]


def unisci(mie, prima, ora, chiave):
    """The personal rows with what is new in the program. prima: rows of the program when the personal ones were saved; ora: those of today.
    Added: rows that the program did not have. The personal rows are never changed or removed, whatever happens in the program: they are the standard of the user."""
    k = lambda x: tuple(x[c].upper().replace(",", ".") for c in chiave)
    vecchie, r = {k(x) for x in prima}, list(mie)
    ci_sono = {k(x) for x in r}
    for n, x in enumerate(ora):
        if k(x) not in vecchie and k(x) not in ci_sono:
            sopra = next((i for i, y in enumerate(r) if n and k(y) == k(ora[n - 1])), len(r) - 1)
            r.insert(sopra + 1, x)
    return r


def segna_partenza():
    """At the start: personal tables saved by an earlier version have no copy of the program rows. It is taken now, so that the rows added from the next version on are recognised as new."""
    for n in AGGIORNATE:
        p = PARTENZA() / (n + ".csv")
        if (PERSONALE / p.name).exists() and not p.exists():
            try:
                p.parent.mkdir(exist_ok=True)
                p.write_bytes((DATI / p.name).read_bytes())
            except OSError:
                pass


def copia_dati(f):
    """Before a table is changed, a copy of the personal file goes to personale/backup_dati: the last 20 of each table."""
    if not f.exists():
        return
    d = PERSONALE / "backup_dati"
    d.mkdir(exist_ok=True)
    (d / ("%s_%s%s" % (f.stem, datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f"), f.suffix))).write_bytes(f.read_bytes())
    for x in versioni(f.stem)[20:]:
        (d / x["file"]).unlink()


def versioni(nome):
    """[{file, quando}] of the copies of a table, the latest first."""
    v = [(m.group(1), m) for m in (re.match(r"(%s_(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)-\d+\.\w+)$" % re.escape(nome), x.name) for x in (PERSONALE / "backup_dati").glob(nome + "_*")) if m]
    return [dict(file=a, quando="%s/%s/%s %s:%s:%s" % (m.group(4), m.group(3), m.group(2), m.group(5), m.group(6), m.group(7))) for a, m in sorted(v, key=lambda x: x[0], reverse=True)]


def versione_dati(nome, file):
    """Rows of one of the copies, to be shown in the editor."""
    if file not in [x["file"] for x in versioni(nome)]:
        raise ValueError("copia non trovata")
    f = PERSONALE / "backup_dati" / file
    if nome in SPECIALI:
        return righe_speciali(nome, f)
    v = leggi_tabella(f, nome)
    if nome in A_RIGHE:
        k = SCHEMI[nome][1].split(";")[0]
        mie = {x[k]: x for x in v}
        v = [dict(x, **{c: w for c, w in mie.get(x[k], {}).items() if w and c != "Spiegazione"}) for x in tabella(nome, True)]
    return v


# two personal files that are not tables of SCHEMI, changed from the same tab: (title, columns, columns that cannot be changed)
SPECIALI = {"copertina": ("Copertina", ["Campo", "Cosa è", "Valore"], ["Campo", "Cosa è"]), "parole_personali": ("Parole personali", ["Parola"], [])}


def file_speciale(nome):
    return file_personale("copertina.csv" if nome == "copertina" else "parole_personali.txt")


def righe_speciali(nome, f=None):
    """Rows of the cover values or of the words accepted by the spelling check. f: another file to read. False: only the starting values."""
    if nome == "parole_personali":
        f = file_speciale(nome) if f is None else f
        return [dict(Parola=w) for w in f.read_text(encoding="utf-8-sig").split()] if f and f.exists() else []
    nomi = {k: a for k, a, *_ in nuovo_progetto.CAMPI + nuovo_progetto.CARTIGLIO}
    nomi["cartiglio"] = "Cartiglio già scelto"
    v = dict({k: x for k, _, _, x in nuovo_progetto.CARTIGLIO}, **nuovo_progetto.leggi_copertina(DATI / "copertina.csv"))
    if f is not False:
        v.update(nuovo_progetto.leggi_copertina(f or file_speciale(nome)))
    return [{"Campo": k, "Cosa è": a, "Valore": v.get(k, "")} for k, a in nomi.items()]


def salva_speciale(nome, righe):
    f = file_speciale(nome)
    v = [" ".join(str(x.get("Parola" if nome == "parole_personali" else "Valore", "")).split()) for x in righe]
    if nome == "parole_personali":
        for n, w in enumerate(v, 1):
            if " " in w:
                raise ValueError("non salvato. riga %d: scrivi una parola sola" % n)
        testo = "".join(w + "\n" for w in dict.fromkeys(v) if w)
    else:
        base = {x["Campo"]: x["Valore"] for x in righe_speciali(nome, False)}
        d = io.StringIO()
        w = csv.writer(d, delimiter=";", lineterminator="\r\n")
        w.writerow(["Campo", "Valore"])
        w.writerows([x["Campo"], y] for x, y in zip(righe, v) if x.get("Campo") in base and base[x["Campo"]] != y)
        testo = "\ufeff" + d.getvalue()
    PERSONALE.mkdir(exist_ok=True)
    copia_dati(f)
    f.write_bytes(testo.encode("utf-8"))


def ripristina_speciale(nome):
    f = file_speciale(nome)
    copia_dati(f)
    if f.exists():
        f.unlink()


GIRO = [0]      # goes up at every change of the tables: the pages already open know that they have to read them again


def salva_tabella(nome, righe):
    """Writes the personal version of a table. The previous one goes to backup_dati, and comes back if the new values cannot be loaded."""
    if nome in SPECIALI:
        return salva_speciale(nome, righe)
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
        copia_dati(f)
    with open(f, "w", encoding="utf-8-sig", newline="") as d:
        d.writelines(x + "\r\n" for x in (DATI / (nome + ".csv")).read_text(encoding="utf-8-sig").splitlines() if NOTA_CSV.match(x))
        w = csv.writer(d, delimiter=";")
        w.writerow(col)
        w.writerows([x[c] for c in col] for x in righe)
    p = PARTENZA() / f.name
    prima = p.read_bytes() if p.exists() else None
    if nome in AGGIORNATE:       # the rows of the program as they are today: the next versions add only what is new
        p.parent.mkdir(exist_ok=True)
        p.write_bytes((DATI / f.name).read_bytes())
    try:
        carica_regole()
    except ValueError:
        if nome in AGGIORNATE:
            p.write_bytes(prima) if prima is not None else p.unlink()
        if vecchio is None:
            f.unlink()
        else:
            f.write_bytes(vecchio)
        carica_regole()
        raise


def posizione_quadro(p):
    """From the Terminal strips tab: the chosen location becomes "the panel" for every diagram. Only that setting is changed."""
    p = str(p).strip().lstrip("+")
    if not p or re.search(r"[\s*;]", p):
        raise ValueError("posizione non valida")
    f = PERSONALE / "impostazioni.csv"
    v = [x for x in (leggi_tabella(f, "impostazioni") if f.exists() else []) if x["Voce"] != "posizioni_quadro"]
    salva_tabella("impostazioni", v + [dict(next(x for x in tabella("impostazioni", True) if x["Voce"] == "posizioni_quadro"), Valore=p)])
    return "D'ora in poi +%s sta sopra in tutti gli schemi, quando la scelta è automatica e la morsettiera non ha una sua posizione." % p


def ripristina_tabella(nome):
    """Back to the generic values: the personal file goes to backup_dati."""
    if nome in SPECIALI:
        return ripristina_speciale(nome)
    if nome not in SCHEMI:
        raise ValueError("tabella sconosciuta")
    f = PERSONALE / (nome + ".csv")
    if f.exists():
        copia_dati(f)
        f.unlink()
    if (PARTENZA() / f.name).exists():
        (PARTENZA() / f.name).unlink()
    carica_regole()


def carica_regole():
    """Loads every table into REGOLE and into the compiled expressions used by the checks.
    Everything is parsed first and assigned only at the end, so a wrong file never leaves half of the rules changed.
    """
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
    R["indirizzi_plc"] = T["indirizzi_plc"]
    # everything read without errors: from here on the rules change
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
    """Path of a file written by the program, in personale/. A file left in the main folder by an old version is copied there."""
    f = PERSONALE / nome
    if not f.exists() and (QUI / nome).exists():
        PERSONALE.mkdir(exist_ok=True)
        f.write_bytes((QUI / nome).read_bytes())
    return f


CATALOGO = {"quando": None, "voci": []}


def catalogo(esempio=False):
    """Entries of personale/catalogo.csv, read again only when the file changes. esempio: without a personal catalogue use the sample one.
    The columns are recognised by name (part number, description, manufacturer, supplier, symbol), in Italian or English.
    """
    f = file_personale("catalogo.csv")
    if esempio and not f.exists():
        f = archivio.ESEMPIO
    try:
        quando = (str(f), f.stat().st_mtime_ns)
    except OSError:
        CATALOGO.update(quando=None, voci=[])
        return []
    if quando != CATALOGO["quando"]:
        testa, righe = archivio.decodifica(f.read_bytes())
        nomi = {"designation": "codice|articolo|code", "description": "descriz|description", "manufacturer": "produttore|marca|costruttore",
                "supplier": "fornitore|supplier", "simbolo": "simbolo|tipo|famiglia", "manufacturer_reference": "numero d'ordine|order number"}
        testa = [x.lower() for x in testa]
        dove = {k: next((i for i, x in enumerate(testa) if re.search(v, x)), None) for k, v in nomi.items()}
        voci = []
        if dove["designation"] is not None:
            for x in righe:
                v = {k: x[i].strip() if i is not None and i < len(x) else "" for k, i in dove.items()}
                if v["designation"]:
                    voci.append(v)
        CATALOGO.update(quando=quando, voci=voci)
    return CATALOGO["voci"]


def numero_ordine(v):
    """Number of the manufacturer: the code of an article may have a prefix in front (SIE.3RV2011-1AA10)."""
    return v.get("manufacturer_reference") or v["designation"]


def cerca_catalogo(t, quanti=40):
    """(first entries containing all the words of t, favourites on top; how many there are in total)."""
    parole, pref = t.lower().split(), archivio.preferiti()
    r = []
    for v in catalogo(True):
        testo = " ".join(v.values()).lower()
        if all(p in testo for p in parole):
            r.append(dict(v, pref=numero_ordine(v) in pref))
    r.sort(key=lambda v: not v["pref"])
    return r[:quanti], len(r)


def aggiungi_catalogo(righe):
    """Adds articles to the catalogue, skipping those already there. Every column of the file is kept, including the unknown ones."""
    f = file_personale("catalogo.csv")
    campi = ("designation", "description", "manufacturer", "supplier", "simbolo")
    nomi = {"designation": "codice|articolo|code", "description": "descriz|description", "manufacturer": "produttore|marca|costruttore",
            "supplier": "fornitore|supplier", "simbolo": "simbolo|tipo|famiglia"}
    testa, tab = ["Codice", "Descrizione", "Produttore", "Fornitore", "Simbolo"], []
    if f.exists():
        r = archivio.decodifica(f.read_bytes())
        if r[0]:
            testa, tab = r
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
    if "Numero d'ordine" in testa:      # the same article, written in the diagram without the prefix
        i = testa.index("Numero d'ordine")
        gia.update({(x[i].strip().lower(), val(x, "manufacturer").lower()): x for x in tab if x[i].strip()})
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
            gia[k][dove["simbolo"]] += "," + v["simbolo"]     # same part number, another symbol allowed
    if n:
        PERSONALE.mkdir(exist_ok=True)
        if f.exists():
            f.with_suffix(".bak").write_bytes(f.read_bytes())
        f.write_bytes(archivio.codifica(testa, tab))
    return n


def adatto(simbolo, componente):
    """Does the symbol type written in the catalogue (words separated by commas) appear in the symbol of the diagram?"""
    v = [x.strip().lower() for x in simbolo.split(",") if x.strip()]
    return not v or any(x in componente.lower() for x in v)


class Unione:
    """Union-find: groups the terminals that belong to the same electrical node."""
    def __init__(self):
        self.p = {}

    def trova(self, a):
        """Representative of the group of a; the path is shortened on the way."""
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def unisci(self, a, b):
        """Puts a and b in the same group."""
        self.p[self.trova(a)] = self.trova(b)


class Simbolo:
    """A symbol placed on a page: its data, texts, links and terminals with their position on the page.

    tipo is the QET link_type: simple, master (coil), slave (contact), terminal, next_report / previous_report (page arrows).
    """
    def __init__(self, pag, e, d):
        """pag: Pagina; e: <element> of the page; d: <definition> of the symbol in the collection, None if it is missing.
        The page only stores terminal coordinates: name and uuid are taken from the nearest terminal of the definition.
        """
        self.xml = e
        self.pag, self.uuid, self.tipo_file = pag, e.get("uuid"), e.get("type", "")
        self.x, self.y = float(e.get("x", 0)), float(e.get("y", 0))
        self.giri = int(float(e.get("orientation") or 0))
        self.tipo = (d.get("link_type") if d is not None else None) or "simple"
        kind = {}
        self.nome = self.tipo_file.split("/")[-1].replace(".elmt", "")
        # the definition gives the name in the language in use, the kind of coil or contact and the terminals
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
        # the symbol shows a label: without one it is reported
        self.vuole_sigla = any(t.text == "label" for t in e.iter("info_name"))
        self.link = [k.get("uuid") for k in e.findall("links_uuids/link_uuid")]
        # each terminal of the page is matched with the nearest one of the definition, then rotated and moved to page coordinates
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
        """Pairs (upstream, downstream) of the terminals of a pass-through device such as a fuse or a contact; [] when it is not one.
        The terminals must form two facing rows: they are split along the vertical (or horizontal) axis and matched by position.
        """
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
        """Is it a PLC module or channel?"""
        return (self.sottotipo == "plc" or "/plc/" in self.tipo_file.lower() or "plc_address" in self.info
                or bool(re.search(r"\bPLC\b", self.nome, re.I))
                or any(re.match(r"^(CJ[12][WMG]|CP[12][A-Z]|NX)-?[A-Z0-9]", x) for x in self.testi + [re.sub(r"^OM[A-Z]*\.", "", self.info.get("designation", ""))]))

    def e_indirizzo(self, t):
        """Is the text t a PLC address? Omron ones look like ordinary numbers, so they count only on PLC symbols."""
        return bool(IND_SIEMENS.match(t) or self.e_plc and IND_OMRON.match(t))

    @property
    def indirizzi(self):
        """PLC addresses written on the symbol, without the leading %."""
        plc = self.e_plc
        return [t.lstrip("%") for t in self.testi if IND_SIEMENS.match(t) or plc and IND_OMRON.match(t)]

    @property
    def riserva(self):
        """Spare PLC channel: the function of the channel says so, or the text below it (pages of genera_plc.py)."""
        if self.tipo != "slave" or not self.e_plc:
            return False
        for k in ("plc_function", "function"):
            if self.info.get(k, "").strip():
                return bool(RISERVA.match(self.info[k].strip()))
        return any(abs(float(i.get("x") or 0) + 40 - self.x) < 20 and float(i.get("y") or 0) > self.y and RISERVA.match(testo_html(i.get("text")))
                   for i in self.pag.xml.findall("inputs/input"))

    @property
    def pos(self):
        """Position as QET writes it in cross-references: page-row letter-column number, e.g. 4-D1. 25 px = margin plus headers."""
        r, c = int((self.y - 25) // self.pag.hr), int((self.x - 25) // self.pag.wc)
        return "%s-%s%d" % (self.pag.folio, chr(65 + max(0, min(25, r))), max(0, c))

    @property
    def descr(self):
        """Label and symbol name, for the messages."""
        return "%s (%s)" % (self.sigla, self.nome) if self.sigla else self.nome


class Pagina:
    """A page (diagram): number as read on the drawing, title and size of the grid cells."""
    def __init__(self, i, d, totale=1):
        """i: position in the project; d: <diagram>; totale: number of pages, needed by %total."""
        self.i, self.xml = i, d
        # automatic numbers of QET: %id = position of the page, %total = how many there are, %autonum = automatic numbering.
        # "%id/%total" becomes just the number: positions are read 4-D1, not 4/12-D1.
        f = re.sub(r"\s*(/|-|\bdi\b|\bof\b)\s*%total", "", d.get("folio") or "")
        for a, b in (("%id", str(i + 1)), ("%total", str(totale)), ("%autonum", d.get("auto_page_num") or "")):
            f = f.replace(a, b)
        self.folio, self.titolo = f.strip() or str(i + 1), " ".join((d.get("title") or "").split())
        self.wc, self.hr = float(d.get("colsize") or 60), float(d.get("rowsize") or 80)


def posizioni(dati, quali):
    """(start, end, start of the closing tag) of the XML elements for which quali(path of the tags, attributes) is true.
    Byte offsets are used, so the rest of the file can be copied exactly as it is. An empty element (<collection/>) has no closing tag: None.
    """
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
    """Removes the elements selected by quali, leaving every other byte untouched."""
    for i, j, _ in reversed(posizioni(dati, quali)):
        dati = dati[:i] + dati[j:]
    return dati


def aggiungi_dentro(dati, quali, nuovo):
    """Appends nuovo inside the first element found; None if there is no such element."""
    v = posizioni(dati, quali)
    if not v:
        return None
    i, j, k = v[0]
    if k is not None:
        return dati[:k] + nuovo + dati[k:]
    nome = re.match(rb"<([^\s/>]+)", dati[i:j]).group(1)
    return dati[:j - 2] + b">" + nuovo + b"</" + nome + b">" + dati[j:]


class Controllo:
    """A project read from file, with everything the program knows about it.

    simboli {uuid: Simbolo}; pagine [Pagina]; fili [(page, number, end, end, <conductor>)] where an end is (symbol uuid, terminal index);
    fili_di {end: its wires}; esiti = findings; proposte = corrections offered on the page.
    The file is never written here: correggi() and the other writers return the new bytes and the caller decides where they go.
    """
    def __init__(self, percorso, standard=False, dati=None):
        """percorso: the .qet file; standard: also check the rules of the company standard; dati: its content, if it is not the one on disk."""
        if not REGOLE:
            carica_regole()
        self.con_standard = standard
        self.file = Path(percorso)
        self.dati = self.file.read_bytes() if dati is None else dati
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
            # old files identify the terminals with a number that is unique only inside the page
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
        """On PLC pages for QET 0.100 the channels are not linked to their module (QET would draw the cross-references over the summary):
        here they are linked by label, in memory only. self.canali_sciolti: module -> its channels.
        """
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
        """Collects the symbol definitions embedded in the project: {"embed://import/...": <definition>}."""
        for x in c:
            q = p + "/" + (x.get("name") or "")
            if x.tag == "category":
                self._collezione(x, q)
            elif x.tag == "element":
                self.defs[q] = x.find("definition")

    def _capo(self, c, n, per_id):
        """End n ("1" or "2") of a conductor as (symbol uuid, terminal index). Newer files give element and terminal uuid, older ones a numeric id."""
        t, el = c.get("terminal" + n), c.get("element" + n)
        if el and el in self.simboli:
            for k, q in enumerate(self.simboli[el].term):
                if q["uuid"] == t:
                    return (el, k)
        return per_id.get(t)

    def segna(self, grav, gruppo, dove, cosa):
        """Adds a finding: severity (ERR, ATT, INFO), group, where, what."""
        self.esiti.append((grav, gruppo, dove, cosa))

    def proponi(self, gruppo, dove, cosa, prima, dopo, modifiche, scelta=False, nota=""):
        """Offers a correction on the page. modifiche: function(new text) -> [(element, kind, name, value)], or a list of word positions.
        scelta: already ticked; nota: small explanation under the correction.
        """
        self.proposte.append(dict(id=len(self.proposte), gruppo=gruppo, dove=dove, cosa=cosa, prima=prima,
                                  dopo=dopo, modifiche=modifiche, scelta=scelta, nota=nota))

    def _cambia_sigla(self, s):
        """Function(new label) -> changes needed to rename the symbol: label, formula, visible text and its loose PLC channels."""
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
        """Wire end described for the messages: label, terminal, position."""
        s = self.simboli[t[0]]
        n = s.term[t[1]]["nome"]
        return "%s%s in %s" % (s.sigla or s.nome, " morsetto " + n if n else "", s.pos)

    # ---------------- checks ----------------
    def esegui(self):
        """Runs every check, in order: some use the results of the previous ones (e.g. taglie needs reti).
        A check switched off in controlli.csv still runs, because its data are used elsewhere, but its findings are dropped.
        """
        for f in (self.sigle, self.rimandi, self.scollegati, self.numeri,
                  self.morsettiere, self.plc, self.reti, self.taglie, self.motori_e_carichi, self.inverter, self.contattori,
                  self.potenziali_pulsantiere, self.distinta, self.ortografia, self.stile, self.pagine_e_copertina, self.standard, self.dati_progetto):
            e, p = len(self.esiti), len(self.proposte)
            f()
            if not REGOLE["controlli"].get(f.__name__, True):     # switched off in controlli.csv: the data are needed, the findings are not
                del self.esiti[e:], self.proposte[p:]
        if self.persi:
            self.segna(ATT, "Fili non leggibili", "-", "%d fili hanno un capo che non riesco a "
                       "ricostruire: non sono stati controllati." % self.persi)

    def sigle(self):
        """Labels used by different symbols and symbols without a label."""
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
        """Contacts without coil, page arrows without partner, links to deleted symbols, coils without contacts."""
        for s in self.simboli.values():
            vivi = [u for u in s.link if u in self.simboli]
            if len(vivi) < len(s.link):
                self.segna(ERR, "Bobine, contatti e rimandi", s.pos, "%s è collegato a un simbolo che non esiste più." % s.descr)
            elif vivi:
                continue
            elif s.tipo == "slave" and s.stato.lower() == "other" and len(s.term) <= 2 and not s.e_plc and not SIMBOLO_PLC.search(s.tipo_file):
                # lamp of an illuminated push-button: neither NO nor NC. It may also stand alone, so it is not an error
                self.segna(INFO, "Bobine, contatti e rimandi", s.pos, "Lampada non collegata (%s): se fa parte di un pulsante luminoso collegala al pulsante, altrimenti va bene così." % (s.sigla or s.nome))
            elif s.tipo == "slave":
                self.segna(ERR, "Bobine, contatti e rimandi", s.pos, ("Canale PLC senza il suo modulo (%s)." if SIMBOLO_PLC.search(s.tipo_file) else "Contatto non collegato a nessuna bobina (%s).") % (s.sigla or s.nome))
            elif s.tipo in ("next_report", "previous_report"):
                fili = sorted({num(f[1]) for k in range(len(s.term)) for f in self.fili_di[(s.uuid, k)]})
                self.segna(ERR, "Bobine, contatti e rimandi", s.pos, "Freccia di rimando pagina non collegata (filo %s)." % (", ".join(fili) or "nessuno"))
            elif s.tipo == "master" and s.sottotipo == "coil" and not SIMBOLO_PLC.search(s.tipo_file):      # a PLC module without channels is not a coil
                self.segna(ATT, "Bobine, contatti e rimandi", s.pos, "Bobina %s senza nessun contatto collegato." % s.sigla)
        for a, b, dubbio in self.coppie_rimandi():
            n = num(self.fili_di[(a.uuid, 0)][0][1])
            self.proponi("Rimandi di pagina", a.pos, "Freccia in partenza del filo %s." % n, "non collegata", b.pos, (a.uuid, b.uuid), nota=dubbio)

    def coppie_rimandi(self):
        """Free page arrows to link, by wire number, from the first page to the last: [(outgoing, incoming, doubt)].
        Same order as the chained folio reports of QElectroTech 0.200, which goes by label: never two arrows of the same page, links already made are not touched.
        """
        per = collections.defaultdict(list)
        for s in self.simboli.values():
            if s.tipo in ("next_report", "previous_report") and not s.link:
                n = {num(f[1]) for k in range(len(s.term)) for f in self.fili_di[(s.uuid, k)]}
                if len(n) == 1 and n != {""}:
                    per[n.pop()].append(s)
        r = []
        for v in per.values():
            v.sort(key=lambda s: (s.pag.i, s.x, s.y))
            quante = collections.Counter(s.tipo for s in v)
            dubbio = "" if quante["next_report"] == quante["previous_report"] else "Frecce libere con questo numero: %d in partenza e %d in arrivo. Controlla che la coppia sia giusta." % (quante["next_report"], quante["previous_report"])
            partono, arrivano = [], []
            for s in v:
                if s.tipo == "next_report":
                    partono.append(s)
                    continue
                a = next((x for x in partono if x.pag is not s.pag), None)
                if a:
                    partono.remove(a)
                    r.append((a, s, dubbio))
                else:
                    arrivano.append(s)
            for a in partono:       # what is left goes back to a previous page
                b = next((x for x in arrivano if x.pag is not a.pag), None)
                if b:
                    arrivano.remove(b)
                    r.append((a, b, "La freccia torna a una pagina precedente: controlla che sia giusto."))
        return sorted(r, key=lambda x: (x[0].pag.i, x[0].y, x[0].x))

    def scollegati(self):
        """Symbol terminals without a wire, and symbols that touch each other without a wire in between.
        Terminals with a wire on one side only and spare PLC channels are normal: they are summed up in one line each.
        """
        g = "Morsetti dei simboli senza filo"
        punti = collections.defaultdict(list)
        for s in self.simboli.values():
            for k, t in enumerate(s.term):
                punti[(s.pag.i, t["x"], t["y"])].append((s.uuid, k))
        toccano, coppie = set(), set()
        for v in punti.values():
            liberi = [t for t in v if not self.fili_di.get(t)]
            # two terminals in the same point look connected, but QET does not connect them without a wire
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
            # free terminals, except those already reported because they touch another symbol
            lib = [t for k, t in enumerate(s.term) if not self.fili_di.get((s.uuid, k)) and (s.uuid, k) not in toccano]
            if not lib:
                # a spare channel may be wired to a terminal with nothing on the other side
                oltre = [self.simboli.get(x[0]) for k in range(len(s.term)) for f in self.fili_di[(s.uuid, k)] for x in f[2:4] if x[0] != s.uuid]
                if s.riserva and all(o and o.tipo == "terminal" and sum(bool(self.fili_di.get((o.uuid, k))) for k in range(len(o.term))) == 1 for o in oltre):
                    riserve[s.sigla or "PLC"].append((s.indirizzi or [s.pos])[0])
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
        """Wires without number, different numbers on the same node, the same number on separate nodes.
        Two groupings are used: diretti = wires only, estesi = also through terminals and page arrows.
        """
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
            """{node: {number: [wires]}}"""
            r = collections.defaultdict(lambda: collections.defaultdict(list))
            for f in self.fili:
                if num(f[1]) not in FILO_VUOTO:
                    r[un.trova(f[2])][num(f[1])].append(f)
            return r

        def elenco(q):
            """Numbers with the places where they are read, for the messages."""
            return "; ".join("%s in %s" % (n, ", ".join(sorted({self.simboli[f[2][0]].pos for f in ff})[:4])) for n, ff in q.items())

        # same node through wires only: different numbers are certainly a mistake
        gia = set()
        for q in gruppi(diretti).values():
            if len(q) > 1:
                gia.add(frozenset(q))
                f = next(iter(q.values()))[0]
                self.segna(ERR, g, self.simboli[f[2][0]].pos, "Stesso punto elettrico con numeri diversi: %s." % elenco(q))
        # same node through terminals or page arrows: the number may change on purpose, so it is only a warning
        est = gruppi(estesi)
        for q in est.values():
            if len(q) > 1 and frozenset(q) not in gia:
                f = next(iter(q.values()))[0]
                self.segna(ATT, g, self.simboli[f[2][0]].pos, "Il numero cambia passando da un morsetto o da un rimando pagina: %s." % elenco(q))
        # the other way round: one number on nodes that are not connected, unless it is a common potential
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
        """Compares the terminals used in the diagram with the drawings of the terminal strips, in both directions.
        self.disegno {strip: (page, symbols)} is also the starting order of the Terminal strips tab.
        """
        g = "Morsettiere"
        # {strip: {wire number: positions}} read from the terminal symbols of the diagram
        nello_schema = collections.defaultdict(lambda: collections.defaultdict(set))
        for s in self.simboli.values():
            if s.tipo == "terminal" and s.sigla:
                for k in range(len(s.term)):
                    for f in self.fili_di[(s.uuid, k)]:
                        if num(f[1]) not in FILO_VUOTO:
                            nello_schema[s.sigla.upper()][num(f[1])].add(s.pos)
        ripetuti = collections.defaultdict(collections.Counter)
        self.disegno = {}
        disegnate = {}      # name of the strip -> (page, numbers drawn)
        for p in self.pagine:
            if not TITOLO_MORSETTIERE.search(p.titolo) or GENERATA.match(p.titolo):
                continue
            # titles of the strips drawn on this page, with their position
            teste = []
            for i in p.xml.findall("inputs/input"):
                m = re.search(TITOLO_DISEGNO, testo_html(i.get("text")), re.I)
                if m:
                    teste.append((float(i.get("x")), float(i.get("y")), m.group(1).upper()))
                    disegnate.setdefault(m.group(1).upper(), (p, set()))
            for s in self.simboli.values():
                if s.pag is not p:
                    continue
                # the title of a terminal is the one above it, the nearest towards the left
                sopra = [t for t in teste if t[1] < s.y and t[0] <= s.x + 20]
                if sopra:
                    riga = max(t[1] for t in sopra)
                    nome = max(t for t in sopra if t[1] > riga - 60)[2]
                    v = {num(x) for k, x in s.info.items() if k.startswith("auxiliary")} | {num(t) for t in s.testi}
                    disegnate[nome][1].update(v - FILO_VUOTO)
                    ripetuti[nome].update(v - FILO_VUOTO)
                    self.disegno.setdefault(nome, (p, []))[1].append(s)
        # pages made by this program count only where there is no drawing made by hand
        a_mano = set(disegnate)
        for p in self.pagine:
            m = GENERATA.match(p.titolo)
            if m and m.group(1).upper() not in a_mano:
                n = m.group(1).upper()
                vista = disegnate.setdefault(n, (p, set()))[1]
                for i in p.xml.findall("inputs/input"):
                    t = html.unescape(testo_html(i.get("text"))).replace("|<", "").strip()
                    if (i.get("font") or "").split(",")[1:2] == ["7"] and t not in ("SCORTA", "SPARE"):
                        vista |= {k for k in nello_schema.get(n, {}) if t.endswith("…") and k.startswith(t[:-1])} or {t}
        if not disegnate:
            return
        # first what is in the diagram and not in the drawing, then the opposite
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
        # drawn in M, but on the pages of M that wire is on a terminal with another name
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
        """PLC addresses used twice and output cards labelled as inputs."""
        g = "Indirizzi PLC"
        per = collections.defaultdict(list)
        for s in self.simboli.values():
            for t in s.indirizzi:
                per[t].append(s)
        for k, v in sorted(per.items()):
            canali = {s.uuid for s in v if s.tipo == "slave"}
            v = [s for s in v if not (s.tipo == "master" and canali & set(s.link))]     # the module repeats the addresses of its channels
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
        """Title block fields that differ between pages, defaults for new pages, repeated page numbers."""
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

    # ---------------- fuses and overload relays ----------------
    @staticmethod
    def _ampere(testi):
        """(min, max, text) of the first rating found: equal for a fixed rating, a range for an adjustable one. Values in mA are skipped."""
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
        """[(x, y, text)] of the free texts of a page."""
        return [(float(i.get("x")), float(i.get("y")), testo_html(i.get("text"))) for i in p.xml.findall("inputs/input")]

    def _kw(self, s):
        """Power written on the symbol, otherwise in a nearby free text that contains "MOTOR"; None if there is none."""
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
        """(cross-section, where it was read) of the wires upstream (lato 0) or downstream (1): wire field first, then the nearest text in mm."""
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
        """Is it a fuse, a circuit breaker or a motor protection?"""
        return s.sottotipo == "protection" or bool(re.search(r"fuses|magnetotermic|salvamotor", s.tipo_file, re.I))

    def _a_valle(self, s, coppie):
        """Follows the wires through contacts, terminals and page arrows: (loads, protections, pass-through devices with a rating).
        It stops at the next protection; neutral, earth and DC potentials are not followed.
        """
        carichi, prot, passanti, visti = {}, {}, {}, set()
        coda = [(s.uuid, c[1]) for c in coppie]
        while coda:
            r = self.estesi.trova(coda.pop())
            if r in visti:
                continue
            visti.add(r)
            # neutral, earth and DC would lead to the whole panel
            if any(re.match(r"^(PE|.*N|[-+].*)$", num(f[1])) for f in self.fili_rete[r]):
                continue
            for t in self.punti_rete[r]:
                q = self.simboli[t[0]]
                if q is s or q.tipo in ("terminal", "next_report", "previous_report"):
                    continue
                g = q.gruppi
                su = {a: b for a, b in g}
                # entering a protection from its upstream side: the search stops there
                if self._e_protezione(q):
                    if t[1] in su:
                        prot[q.uuid] = q
                elif (q.tipo == "slave" and q.sottotipo == "power") or re.search("filtro", q.tipo_file, re.I):
                    coppia = su.get(t[1])
                    if coppia is None:
                        # the filter also has the earth terminal: look for the output in the same column
                        sotto = [k for k, z in enumerate(q.term) if abs(z["x"] - q.term[t[1]]["x"]) < 1 and z["y"] > q.term[t[1]]["y"]]
                        coppia = sotto[0] if sotto else None
                    if coppia is not None:
                        coda.append((q.uuid, coppia))
                        passanti[q.uuid] = q
                elif q.tipo == "simple":
                    carichi[q.uuid] = q
        return list(carichi.values()), list(prot.values()), list(passanti.values())

    def _corrente(self, q, visti=()):
        """kW of a load, or of the motors behind an inverter; None if any of them is not written."""
        if "inverter" in q.tipo_file.lower():
            m = self._motori_di(q)
            v = [self._kw(z) for z in m]
            return sum(v) if v and all(v) else None
        return self._kw(q) if "engines" in q.tipo_file else None

    def reti(self):
        """Builds the electrical nodes used by all the checks that follow the wires: self.estesi (union-find through terminals and page
        arrows), self.fili_rete {node: wires}, self.punti_rete {node: ends}.
        """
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
        """Fuses, circuit breakers and overload relays compared with wires, downstream devices, load and tables.
        self.tabella is the Protection summary on the page.
        """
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
            # massimo and minimo bound the ratings that can be suggested: wires and devices from above, load from below
            massimo, minimo = None, 0
            iz = PORTATA.get(sez)
            if iz:
                massimo = iz
                if i2 > iz:
                    avvisi.append((ATT, "%g A su fili da %g mm² (%s): portata indicativa %g A. Vanno verificati la posa e il raggruppamento." % (i2, sez, fonte, iz)))
            # a contactor or filter downstream must not be smaller than the protection
            for q in passanti:
                a = self._ampere(q.testi)
                if a and a[1] < i2 and q.tipo == "simple":
                    massimo = min(massimo or a[1], a[1])
                    avvisi.append((ATT, "%g A a monte di %s che è da %g A." % (i2, q.sigla or q.nome, a[1])))
            for q in prot_v:
                a = self._ampere(q.testi)
                if REGOLE["controlli"]["selettivita"] and a and a[0] == a[1] and i1 == i2 and a[1] >= i1:
                    avvisi.append((ATT, "%g A, ma a valle c'è %s da %g A: la selettività non è garantita, e quello a valle di solito si può togliere." % (i2, q.sigla or q.nome, a[1])))
            # load downstream: exact row of the table if there is one, otherwise the A/kW estimate
            kw = [(q, self._corrente(q)) for q in carichi]
            noti = [k for _, k in kw if k]
            mono = len(coppie) < 3
            ib = sum(noti) * REGOLE["ampere_per_kW_monofase" if mono else "ampere_per_kW_trifase"]
            tab = self._da_tabella(s, carichi, taglia)
            if noti:
                minimo = ib
                det = "%g kW, circa %.1f A stimati" % (sum(noti), ib)
                if tab:
                    pass        # the table has a row for this load: it wins, because the A/kW estimate is wrong on small motors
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
            # something is wrong: suggest a rating and offer to write it on the diagram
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
            # row of the Protection summary: it also says what could not be verified
            manca = [q.sigla or q.nome for q, k in kw if not k]
            carico = ("%g kW" % sum(noti) if noti else "potenza non scritta") if kw else (
                "altre protezioni" if prot_v else "non ricostruito")
            if noti and manca:
                carico += " + altri senza potenza"
            verificato = [x for x, y in (("fili", iz), ("carico", noti), ("tabella", tab)) if y]
            self.tabella.append((nome, scritto.replace("\n", " "), "%g mm²" % sez if sez else "non trovata", carico,
                                 "%.1f A" % ib if noti else "-", "da verificare" if avvisi else
                                 ("nessun problema su: " + ", ".join(verificato) if verificato else "non verificabile"), s.pos))

    # ---------------- motors and load on the phases ----------------
    def _rete_esclusa(self, r):
        """Neutral, earth and DC nodes: following them would join everything together."""
        return any(re.match(r"^(PE|GND|\d*N|[-+].*)$", num(f[1])) for f in self.fili_rete[r])

    def _fase(self, r):
        """Phase of a node read from its wire numbers (L1, 2L1, R, S, T...), otherwise None."""
        for f in self.fili_rete[r]:
            m = re.match(r"^[\dA-Z.]*L([123])$", num(f[1])) or re.match(r"^\d*([RST])$", num(f[1]))
            if m:
                return {"R": "L1", "S": "L2", "T": "L3"}.get(m.group(1), "L" + m.group(1))
        return None

    @staticmethod
    def _e_comando(q):
        """Thermostats, selectors and the like drawn in series with the load."""
        return q.tipo == "simple" and len(q.term) == 2 and bool(re.search(r"temperatur|termost|interrutt|selett|commutat|pressost", q.nome + q.tipo_file, re.I))

    def _a_monte(self, partenza, salta=()):
        """Climbs from some terminals towards the supply and collects what it meets: phase, protections, contactors, inverters, terminal strips."""
        o = dict(fase=None, prot=[], km=[], inv=[], mors=[])
        coda, visti = [self.estesi.trova(t) for t in partenza], set()
        while coda:
            r = coda.pop(0)
            if r in visti or self._rete_esclusa(r):
                continue
            visti.add(r)
            o["fase"] = self._fase(r) or o["fase"]      # the phase furthest upstream counts
            for t in sorted(self.punti_rete[r]):
                q = self.simboli[t[0]]
                if q.uuid in salta:
                    continue
                if q.tipo == "terminal":
                    if q.sigla and q.sigla not in o["mors"] and not o["prot"]:
                        o["mors"].append(q.sigla)
                    continue
                # an inverter ends the climb: its own supply is followed separately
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
                # cross the device from the downstream terminal to the upstream one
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
        """The climb of every terminal of a load, keeping only those that reach a phase."""
        r = [self._a_monte([(q.uuid, k)], (q.uuid,)) for k in range(len(q.term)) if self.fili_di.get((q.uuid, k))]
        return [o for o in r if o["fase"]]

    def _motori_di(self, inv):
        """Motors connected to the output of an inverter."""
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
        """(kW absorbed, kind of load, is it a motor) read from the texts; kW is None when it is missing."""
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
        """Current per phase in A. Same rules as the panel calculator: three-phase and two-phase at 400 V, single-phase at 230 V."""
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
        """Fills the Motors and loads tab: the chain of every motor (self.catena), the load on the phases (self.fasi) and the main protection."""
        g = "Motori"
        self.catena, self.carichi, self.non_stimati = [], [], []
        utili = [s for s in self.simboli.values() if s.tipo == "simple" and not TITOLI_ESCLUSI.search(s.pag.titolo) and s.term]
        # motors behind an inverter are counted through the inverter, not twice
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
            # phases that reach the load: three = three-phase, two = phase to phase, one = phase to neutral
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
        # a phase that enters a protection as L1 must not come out as L2
        for p in self.simboli.values():
            if self._e_protezione(p):
                for a, b in p.gruppi:
                    x, y = (self._fase(self.estesi.trova((p.uuid, k))) for k in (a, b))
                    if x and y and x != y:
                        n = [next((num(f[1]) for f in self.fili_di.get((p.uuid, k), [])), "?") for k in (a, b)]
                        self.segna(ERR, "Numeri dei fili", p.pos, "La fase cambia nome attraversando %s: entra %s ed esce %s." % (p.sigla or p.nome, n[0], n[1]))
        # chain: one row per motor
        for m in utili:
            if "engines" not in m.tipo_file:
                continue
            if not any(self.fili_di.get((m.uuid, k)) for k in range(len(m.term))):
                self.catena.append((m.sigla or m.nome, m.pos) + ("-",) * 6 + ("nessun filo collegato",))
                continue
            o = self._a_monte([(m.uuid, k) for k in range(len(m.term))], (m.uuid,))
            inv = o["inv"][0] if o["inv"] else None
            prot, km, fase = list(o["prot"]), list(o["km"]), o["fase"]
            # with an inverter the protections and contactors are those upstream of it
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
        # load on the phases
        g = "Carico sulle fasi"
        c = REGOLE
        fasi = {k: sum(z["i"] for z in self.carichi if k in z["fasi"]) for k in ("L1", "L2", "L3")}
        self.fasi, self.kw_totali, self.generale = fasi, sum(z["kw"] for z in self.carichi), None
        massimo = max(fasi.values())
        if not self.carichi:
            return

        def squilibrio(v):
            """Largest distance from the average of the three phases, in percent."""
            m = sum(v.values()) / 3
            return max(abs(x - m) for x in v.values()) / m * 100 if m else 0
        # rating of the main protection: most loaded phase plus the reserve, next commercial size
        serve = massimo * (1 + c["riserva_generale_percento"] / 100)
        self.serve = next((t for t in TAGLIE if t >= max(serve, 6) - 1e-9), None)
        if usi:
            # the main protection is the one crossed by most loads, the furthest upstream if there are several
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
            # try to move every single-phase and two-phase load and keep the best move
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

    # ---------------- texts: shared access ----------------
    def _campi(self):
        """(element, attribute or None, text, is it HTML, where) of every text written by hand. Built once: the positions found later refer to it."""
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
        """Intervals of visible text, outside tags and style sheets, so that a correction never touches the HTML."""
        if not h:
            return [(0, len(t))]
        r, pos = [], 0
        for m in re.finditer(r"<style.*?</style>|<[^>]+>|&\w+;", t, re.S | re.I):
            r.append((pos, m.start()))
            pos = m.end()
        return r + [(pos, len(t))]

    def _cerca(self, regola):
        """{text found: [(field, start, end)]} for a regular expression. Web addresses are skipped."""
        r = collections.OrderedDict()
        for k, (e, a, t, h, dove) in enumerate(self._campi()):
            for i, j in self._pezzi(t, h):
                if "://" not in t[i:j]:
                    for m in regola.finditer(t, i, j):
                        r.setdefault(m.group(), []).append((k, m.start(), m.end()))
        return r

    def _dove(self, usi):
        """Places where a text is used, at most four."""
        pos = []
        for k, _, _ in usi:
            if self._campi()[k][4] not in pos:
                pos.append(self._campi()[k][4])
        return ", ".join(pos[:4]) + (" e altri %d" % (len(pos) - 4) if len(pos) > 4 else "")

    def _sostituisci(self, usi, w):
        """Changes that write w in place of every occurrence."""
        return [(self._campi()[k][0], self._campi()[k][1], i, j, w) for k, i, j in usi]

    # ---------------- rules learnt from the checks made so far ----------------
    def stile(self):
        """Units, accents, wrong phrases, different terms for the same thing, duplicate texts."""
        g = "Testi da uniformare"
        def tocca(regola, nuovo, cosa, grav=INFO):
            """Reports and offers every match of regola that nuovo() would write differently."""
            for w, v in self._cerca(regola).items():
                n = nuovo(w)
                if n != w:
                    self.segna(grav, g, self._dove(v), "\"%s\": %s" % (w, cosa(n)))
                    self.proponi(g, self._dove(v), "Testo", w, n, self._sostituisci(v, w))
        def come(n, w):
            """The replacement in the same case as the original word."""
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
        # two equal texts on top of each other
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
        """Empty pages, repeated or missing titles, identical symbols on top of each other, cover page."""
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
        """Empty fields of the cover (dati/pagine.csv, type copertina): reported and, for power and current, filled with the calculated value.
        The value may be in the same text ("Potenza (kW): 12") or in a text to the right on the same line.
        """
        ins = self.pagine[0].xml.findall("inputs/input")
        def righe(i):
            """Text of a field with ¶ in place of the line breaks."""
            t = i.get("text") or ""
            return testo_html(re.sub(r"</p>|<br\s*/?>", " ¶ ", t)) if "<" in t else t.replace("\n", " ¶ ")
        def vuoto(v, unita):
            """Is there nothing but the unit, dashes and separators?"""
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
        """The symbol this one is linked to, e.g. the coil of a contact."""
        return next((self.simboli[u] for u in s.link if u in self.simboli), None)

    def _contatti_verso(self, bobina):
        """Contacts in series with a coil, following the wires but not the common potentials."""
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
        """Reversing pairs without interlock, too many auxiliary contacts, safety contactors without feedback, optional checks on protections."""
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
        """Inverters smaller than their motor, or much larger."""
        g = "Inverter"
        inv = [s for s in self.simboli.values() if "inverter" in s.tipo_file.lower() and len(s.term) > 8]
        for s in inv:
            p, m = self._kw_inverter(s), self._corrente(s)
            if p and m and p / m >= REGOLE["inverter_troppo_grande_rapporto"]:
                self.segna(ATT, g, s.pos, "%s è da %g kW ma il motore collegato è da %g kW: verifica la targa e la corrente motore impostata nei parametri." % (s.sigla, p, m))
            elif p and m and m > p:
                self.segna(ERR, g, s.pos, "%s è da %g kW ma il motore collegato è da %g kW." % (s.sigla, p, m))

    def _modello(self, s):
        """Longest text that looks like an inverter model."""
        return next((" ".join(t.split()) for t in sorted(s.testi, key=len, reverse=True) if re.search(r"\d", t) and re.search(r"[A-Z]{2,}.*-|J1000|V20|G120|GD\d|VF", t)), "")

    def _kw_inverter(self, s):
        """Power of an inverter: written on it, otherwise on another inverter of the same model."""
        for t in s.testi + [s.info.get(k, "") for k in ("description", "designation")]:
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*KW\b", t, re.I)
            if m:
                return float(m.group(1).replace(",", "."))
        mod = self._modello(s)
        for q in self.simboli.values():     # same model, power written on another one
            if mod and q is not s and "inverter" in q.tipo_file.lower() and self._modello(q) == mod:
                for t in q.testi + [q.info.get("description", "")]:
                    m = re.search(r"(\d+(?:[.,]\d+)?)\s*KW\b", t, re.I)
                    if m:
                        return float(m.group(1).replace(",", "."))
        return None

    def _da_tabella(self, s, carichi, taglia):
        """(min, max, explanation) expected by protezioni_motore.csv and fusibili.csv, or None.
        Used only when the protection feeds a single device.
        """
        def fus(tipo, v, unita, volt=None):
            """Fuse for a device of that type and size: the row with the same or the next larger value."""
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
                # the star-delta row is never used by itself: the diagram does not tell the starting method
                r = [x for x in REGOLE["motori"] if not x[4] and x[3] == "diretto" and p - 1e-6 <= x[0] <= p * REGOLE["salto_massimo_tabella_motori"]]
                return (min(r)[1], min(r)[2], "motore da %g kW" % p) if r else None
            return None
        t = " ".join(q.testi + [q.nome] + list(q.info.values()))
        m = re.search(r"(\d{3})\s*V?ac?\s*/\s*24\s*V.*?(\d+(?:[.,]\d+)?)\s*A\b", t, re.I | re.S)
        if m:
            a = fus("alimentatore", numero(m.group(2)), "A", float(m.group(1)))
            return (a, a, "alimentatore %s V / 24 V da %s A" % (m.group(1), m.group(2))) if a else None
        for tipo in dict.fromkeys(x[0] for x in REGOLE["fusibili"] if x[0] not in ("inverter", "alimentatore")):
            if re.search(re.escape(tipo[:-1] if len(tipo) > 5 else tipo), t, re.I):     # without the last letter, so the plural matches too
                for unita in dict.fromkeys(x[3] for x in REGOLE["fusibili"] if x[0] == tipo):
                    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%s\b" % unita, t, 0 if unita == "A" else re.I)
                    a = m and fus(tipo, numero(m.group(1)), unita)
                    if a:
                        return a, a, "%s da %s %s" % (tipo, m.group(1), unita)
        return None

    def potenziali_pulsantiere(self):
        """Different positive potentials on the same push-button panel."""
        g = "Potenziali"
        nomi = set()
        for p in self.pagine:
            for i in p.xml.findall("inputs/input"):
                t = testo_html(i.get("text"))
                m = re.search(TITOLO_DISEGNO, t, re.I)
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
        """Rules of the company standard: only on request, because some customers have their own."""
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

    # ---------------- spelling ----------------
    def ortografia(self):
        """Spelling of every text written by hand, with dizionario_it_en.txt.gz (word and frequency) plus the technical and personal words."""
        g = "Ortografia"
        qui = Path(__file__).resolve().parent
        # {word: frequency}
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
        giuste = set()      # accepted with "It is correct": never reported again, in whatever case they are written
        try:
            for w in file_personale("parole_personali.txt").read_text(encoding="utf-8").split():
                giuste.add(w.lower())
                voc.setdefault(w.lower(), 6)
        except OSError:
            pass
        # proper names and labels of the project are not errors
        propri = " ".join(p.xml.get(a) or "" for p in self.pagine for a in ("plant", "author", "filename", "locmach"))
        for w in re.findall(r"[^\W\d_]{4,}", propri + " " + " ".join(s.sigla for s in self.simboli.values())):
            voc.setdefault(w.lower(), 0)
        # sorted, to find abbreviations by their beginning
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
                    if re.search(r"[a-z][A-Z]", w):     # a name, not a word: EtherCAT, BusAdapter
                        continue
                    progetto[w.lower()] += 1
                    usi[w].append((k, m.start(), m.end()))
        errate = {}
        # for every unknown word: the correction, or None when nothing similar is found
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
                    continue        # abbreviation, e.g. DESIGNAZ.
            if all(z == "'" for z in seguito) and any(b[:-1] + z in voc for z in {"a": "à", "e": "èé", "i": "ì", "o": "ò", "u": "ù"}.get(b[-1], "")):
                continue            # accent written as an apostrophe, e.g. MODALITA'
            # two words written together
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
        """Most likely correct word at one or two typing errors of distance, otherwise None."""
        lettere = "abcdefghijklmnopqrstuvwxyzàèéìòù"

        def uno(w):
            """Every word at one error of distance: a letter missing, added, swapped or wrong."""
            d = [(w[:i], w[i:]) for i in range(len(w) + 1)]
            r = {a + b[1:] for a, b in d if b} | {a + b[1] + b[0] + b[2:] for a, b in d if len(b) > 1}
            r |= {a + c + b[1:] for a, b in d if b for c in lettere} | {a + c + b for a, b in d for c in lettere}
            return r

        def meglio(v):
            """Best candidate: preferred words, words already used in the project, same letters, frequency."""
            v = [x for x in v if x in voc and len(x) > 2]
            # words already used in the project first, then the most common ones
            return max(v, key=lambda x: (x in PAROLE_PREFERITE, min(progetto[x], 1), sorted(x) == sorted(w), voc[x], x)) if v else None
        a = uno(w)
        return meglio(a) or (meglio({y for x in a for y in uno(x)}) if 6 <= len(w) <= 16 else None)

    # ---------------- terminal strip editor ----------------
    def _indirizzo(self, q, k):
        """PLC address (e.g. I64.3) written next to a terminal of the card."""
        testi = [(float(d.get("x")), float(d.get("y")), (d.findtext("text") or "").strip()) for d in q.xml.findall("dynamic_texts/dynamic_elmt_text")]
        testi = [t for t in testi if q.e_indirizzo(t[2])]
        t = q.xml.findall("terminals/terminal")
        if len(testi) < 2:
            return ""
        a = 0 if max(x[0] for x in testi) - min(x[0] for x in testi) > max(x[1] for x in testi) - min(x[1] for x in testi) else 1
        testi.sort(key=lambda x: x[a])
        v = float(t[k].get("xy"[a]))
        con_filo = sorted(float(z.get("xy"[a])) for z in t)
        if len(con_filo) == len(testi):         # one terminal per channel: the order decides
            return testi[con_filo.index(v)][2]
        d, passo = min((abs(x[a] - v), x[2]) for x in testi), (testi[-1][a] - testi[0][a]) / (len(testi) - 1)
        return d[1] if d[0] < passo / 2 else ""

    CAMPI_DISTINTA = ("designation", "manufacturer_reference", "description", "manufacturer", "supplier", "quantity")

    def componenti(self):
        """Components of the bill of materials: one per label, with the fields read by the QET nomenclature."""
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
                          campi={k: s.info.get(k, "").strip() for k in self.CAMPI_DISTINTA},
                          acc=[{k: s.info.get("%s_auxiliary%d" % (k, i), "").strip() for k in self.CAMPI_DISTINTA} for i in range(1, 5) if s.info.get("designation_auxiliary%d" % i, "").strip()]))
        return r

    def distinta(self):
        """Missing part numbers and brands in conflict with the catalogue or with the symbol."""
        g = "Distinta materiali"
        v = self.componenti()
        senza = [c for c in v if not c["campi"]["designation"]]
        if senza:
            self.segna(INFO, g, "-", "%d componenti su %d non hanno il numero dell'articolo: nella tabella di QET risultano vuoti. Si compilano nella scheda Distinta." % (len(senza), len(v)))
        voci = collections.defaultdict(list)
        for x in catalogo():
            for k in {x["designation"].lower(), numero_ordine(x).lower()}:
                voci[k].append(x)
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
        """Location field of the component, written like +Q1. Contacts take that of their coil."""
        if s.tipo == "slave" and self._maestro(s):
            s = self._maestro(s)
        v = s.info.get("location", "").strip().upper()
        return "+" + v.lstrip("+") if v.lstrip("+") else ""

    @staticmethod
    def in_quadro(p):
        """Is the location p (+Q1) one of those in the setting posizioni_quadro?"""
        return any(re.fullmatch(re.escape(x.upper().lstrip("+")).replace(r"\*", ".*"), p[1:]) for x in REGOLE["posizioni_quadro"].split())

    def posizioni(self):
        """Locations used in the diagram: [[location, how many components, is it panel according to the setting]]"""
        n = collections.Counter(self.posizione(s) for s in self.simboli.values() if s.sigla and s.tipo != "slave")
        return [[p, k, self.in_quadro(p)] for p, k in sorted(n.items()) if p]

    def _esterno(self, q, casa):
        """Is component q outside the panel of the terminal strip? casa: location of the strip. None = unknown."""
        p = self.posizione(q)
        if p:
            return p != casa if casa else not self.in_quadro(p)
        return True if q.tipo == "simple" and re.match(r"-?M\d", q.sigla) and not self._e_protezione(q) else None

    def _destinazioni(self, s, k, visti=(), casa=""):
        """Where the wires of a terminal go, across page arrows: [(label and reference, external, location)]"""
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
        """Every terminal symbol of the diagram is a "point": wire number and destinations on its two sides.
        mors: strips with the choices made on the page; "sopra" is the location to keep on the upper side.
        """
        r, sopra = {}, {}
        for m in mors:
            if m.get("sopra"):
                sopra.update({u: m["sopra"] for b in m["blocchi"] for l in b for u in l["p"]})
        for s in self.simboli.values():
            if s.tipo != "terminal" or TITOLI_ESCLUSI.search(s.pag.titolo) or not s.term:
                continue
            ordine = sorted(range(len(s.term)), key=lambda k: (s.term[k]["y"], s.term[k]["x"]))
            n = collections.Counter(num(f[1]) for k in ordine for f in self.fili_di.get((s.uuid, k), []) if num(f[1]) not in FILO_VUOTO)
            # half of the terminals on each side; the destinations tell which side is the panel
            meta = max(1, len(ordine) // 2)
            lati = [list(dict.fromkeys(d for k in parte for d in self._destinazioni(s, k, (s.uuid,), sopra.get(s.uuid) or self.posizione(s)))) for parte in (ordine[:meta], ordine[meta:])]
            fuori, dentro = ([any(d[1] is x for d in v) for v in lati] for x in (True, False))
            if not fuori[1] and (fuori[0] or dentro[1] and not dentro[0]):      # panel on top and field below, whichever way the terminal is rotated
                lati.reverse()
            nota = "due lati esterni" if all(fuori) else "due lati interni" if all(dentro) and not any(fuori) else ""
            z = next((d[2] for d in lati[1] if d[1] and d[2]), "")
            lati = [[d[0] for d in v] for v in lati]
            r[s.uuid] = dict(n=n.most_common(1)[0][0] if n else "", pos=s.pos, a=lati[0], b=lati[1], m=s.sigla.upper() or SENZA_NOME, z=z, av=nota, casa=self.posizione(s))
        return r

    def morsettiere_iniziali(self, salvato=None):
        """[{nome, doppia, pag, blocchi: [[{n, p, x}, ...], ...]}] from the existing drawing, the diagram and the saved work.
        A block is a physical terminal with one or two levels; each level has a number n and the points p connected to it.
        """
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
                # without a drawing start from single terminals
                doppia = sum(len(b) > 1 for b in blocchi) * 2 > len(blocchi)
            # points of the diagram that have no place yet: next to an equal number, otherwise at the end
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
        """Pages of drawing primitives: ("r", x1, y1, x2, y2) and ("t", x, y, rotation, points, text).
        Used both for the SVG preview and for the pages inserted in the diagram, so the two always match.
        """
        passo, su, giu = 24, 262, 382
        per_pag = 39
        def corto(t, n):
            """At most n characters."""
            return t if len(t) <= n else t[:n - 1] + "…"
        def largo(t, pt):
            """Width in px of a monospaced text."""
            return len(t) * pt * 4 / 3 * 0.602
        pagine = []
        blocchi = [b for b in m["blocchi"]]
        for i in range(0, max(1, len(blocchi)), per_pag):
            o = [("t", 40, 28, 0, 11, T("MORSETTIERA " + m["nome"]))]
            for j, b in enumerate(blocchi[i:i + per_pag]):
                x, doppia = 50 + j * passo, len(b) > 1
                o.append(("r", x, su, x + passo, giu))
                meta = (su + giu) / 2
                if doppia:
                    o.append(("r", x, su, x + passo, meta))
                for z, l in enumerate(b[:2]):
                    punti = [self.punti[u] for u in l["p"] if u in self.punti]
                    n = corto(" ".join(dict.fromkeys(p["n"] for p in punti if p["n"])) or l["n"] or ("" if doppia and z else T("SCORTA")), 9 if doppia else 19) + ("|<" if l.get("d") else "")
                    alto, basso = (su, meta) if doppia and not z else (meta, giu) if doppia else (su, giu)
                    if n:
                        o.append(("t", x + 3, (alto + basso) / 2 + largo(n, 7) / 2 + 4, 270, 7, n))
                    dx = (z * 11 - 2) if doppia else 4
                    for lato, chiave in ((0, "a"), (1, "b")):
                        t = corto(" + ".join(dict.fromkeys(d if m.get("rif", True) else re.sub(r" \([^()]*\)$", "", d) for p in punti for d in (T(z) if z.startswith(("rimando non", "morsetto senza")) else z for z in p[chiave]))), 38)
                        if t:
                            o.append(("t", x + dx, su + 1 if not lato else giu + 7 + largo(t, 6), 270, 6, t))
            pagine.append(o)
        return pagine

    def svg_morsettiera(self, m):
        """The drawing as SVG, one string per page."""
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
        """(new bytes, how many pages): appends the drawings of the terminal strips, copying title block and format of an existing page.
        The pages generated earlier for the same strips are replaced.
        """
        lista = [m for m in lista if m["nome"] != SENZA_NOME]
        nomi = {m["nome"] for m in lista}
        # remove the pages generated earlier for the same strips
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
                d.set("title", T("MORSETTIERA %s%s - GENERATA" % (m["nome"], " (%d/%d)" % (i + 1, len(pagine)) if len(pagine) > 1 else "")))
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
            raise ValueError("verifica delle pagine nuove fallita, schema non modificato")
        return nuovo, len(fatte)

    # ---------------- PLC pages inside the diagram ----------------
    def pagine_plc(self, moduli=(), rele=None, firme=True):
        """PLC pages made by the program: (lists of part numbers, summaries, {page: module of a page of channels}, touched pages).

        Touched: drawing changed by hand (symbols, wires, texts, labels), shapes added, or linked to symbols of other pages.
        firme: False when the texts have just been changed by the program, so the fingerprints do not count. rele: labels of the relay coils that will be drawn again:
        they keep their contacts, so they do not count. None: the links are not looked at.
        """
        di = collections.defaultdict(list)
        for s in self.simboli.values():
            di[s.pag.i].append(s)
        elenchi, riepiloghi, canali, toccate = set(), set(), {}, set()
        for p in self.pagine:
            nostri = [s for s in di[p.i] if PAGINA_PLC.search(s.tipo_file)]
            pulita = len(nostri) == len(di[p.i])
            titolo = pulita or re.match(r"(RIEPILOGO PLC|PLC SUMMARY|ELENCO CODICI PLC|PLC PART NUMBERS)\b", p.titolo)
            can = [s for s in nostri if pagine_plc.CANALE.search(s.tipo_file) and s.sigla]
            if can:
                canali[p.i] = can[0].sigla
            elif titolo and any("/elenco_codici_" in s.tipo_file for s in nostri):
                elenchi.add(p.i)
            elif titolo and any(pagine_plc.MODULO.search(s.tipo_file) for s in nostri):
                riepiloghi.add(p.i)
            elif pulita and any(pagine_plc.ALIMENTAZIONE.search(s.tipo_file) for s in nostri):        # only supply terminals: the module is in the title
                m = next((m for m in moduli if p.titolo.startswith(m + " ")), None)
                if m:
                    canali[p.i] = m
            else:
                continue
            if not pulita or any(len(p.xml.findall(k)) for k in ("shapes/*", "images/*", "tables/*")):
                toccate.add(p.i)
            elif firme and p.i in canali:
                v = {s.info.get(pagine_plc.DISEGNO) for s in pagine_plc.portatori(self, p.i)} - {None, ""}       # a page made in a separate file has none
                if pagine_plc.di_prima(self, p.i) or v and v != {pagine_plc.firma(self, p.i, num, testo_html)}:
                    toccate.add(p.i)
        tutte = elenchi | riepiloghi | set(canali)
        bobine = collections.Counter(s.sigla for i in canali for s in di[i] if s.tipo_file.endswith(BOBINE_PLC))
        for i in canali if rele is not None else ():
            if any(u in self.simboli and self.simboli[u].pag.i not in tutte and s.tipo not in RIMANDI
                   and not (s.tipo_file.endswith(BOBINE_PLC) and s.sigla in rele and bobine[s.sigla] == 1) for s in di[i] for u in s.link):
                toccate.add(i)
        return elenchi, riepiloghi, canali, toccate

    def inserisci_plc(self, moduli, crea, prima=None, doppi=False):
        """Draws the pages of the PLC modules, always in the same order: part numbers, summaries, modules as in the table. Returns (bytes, summary).
        moduli: {label: groups} from genera_plc.prepara; crea: function that makes the project out of the chosen modules;
        prima: rows of the table saved before (see pagine_plc.aggiorna);
        doppi: what to do with the modules already drawn on pages made by hand. False: left out, True: inserted all the same, None: raises GiaDisegnati if there are any.

        First the texts and the wire numbers of the pages already there follow the table, then the pages are made again.
        A page touched by hand is not made again: it keeps its drawing and only takes its place in the order.
        """
        if re.match(rb"\s*<\?xml[^>]*encoding=[\"'](?!utf-?8)", self.dati, re.I):
            raise ValueError("il file non è in UTF-8")
        _, _, canali, toccate = self.pagine_plc(moduli)
        toccate &= set(canali)
        nostri = set(canali.values())
        gia, usate = collections.OrderedDict(), collections.OrderedDict()
        nostra = lambda s: SIMBOLO_PLC.search(s.tipo_file) and s.sigla in moduli
        altri = [s for s in self.simboli.values() if not nostra(s)]
        for nome, g in moduli.items():
            if nome in nostri:
                continue
            ind = {c["ad"].lstrip("%") for b in g.values() for c in b["can"]}
            stesso = lambda s: s.sigla.lstrip("-") == nome.lstrip("-")
            v = [s for s in altri if s.pag.i not in canali and (s.e_plc or s.indirizzi) and (stesso(s) or ind & set(s.indirizzi))]
            if v:
                gia[nome] = sorted({s.pag.i for s in v})
            else:
                v = [s for s in altri if s.pag.i not in canali and s.sigla and stesso(s)]
                if v:
                    usate[nome] = sorted({s.pag.i for s in v})
        scelti = collections.OrderedDict((k, v) for k, v in moduli.items() if doppi or k not in gia)
        pag = lambda v: ", ".join(self.pagine[i].folio for i in v[:6]) + (" e altre" if len(v) > 6 else "")
        fermi = ["%s (pag. %s)" % (k, pag(v)) for k, v in gia.items()]
        if fermi and doppi is None:
            raise GiaDisegnati(fermi, bool(scelti))
        if not scelti:
            raise ValueError("Questi moduli sono già disegnati in pagine fatte a mano: %s.\nNon li tocco e non c'è altro da inserire." % "; ".join(fermi))
        rele = {genera_plc.sigla_rele(c) for g in scelti.values() for t, b in g.items() if t == "DO" for c in b["can"] if c["dis"] != "no" and genera_plc.e_rele(c["mors"])}
        mod, chi, testi, resta, vecchi = pagine_plc.aggiorna(self, scelti, num, prima)
        c = Controllo(self.file, self.con_standard, self._scrivi(mod)) if mod else self
        dati, n = c._rifai_plc(scelti, crea, rele, toccate, chi, testi, resta, vecchi)
        return dati, dict(n, fermi=[] if doppi else fermi, doppi=fermi if doppi else [], moduli=len(scelti), rinumerati=any(k[1:] == ("attr", "num") for k in mod),
                          usate=["%s (pag. %s)" % (k, pag(v)) for k, v in usate.items()])

    def _rifai_plc(self, moduli, crea, rele, ritoccate, chi, testi, resta, vecchi):
        """Second half of inserisci_plc, when the texts already follow the table. ritoccate: pages whose drawing was changed by hand; chi: {channel symbol: its channel}; testi: {channel symbol: description to replace};
        resta: {channel symbol: [what is left to do by hand]}; vecchi: {channel symbol: address it had}."""
        elenchi, riepiloghi, canali, toccate = self.pagine_plc(moduli, rele, False)
        # the links to coils drawn again are judged here, everything else before the texts were changed
        toccate |= ritoccate
        di = collections.defaultdict(list)
        for s in self.simboli.values():
            di[s.pag.i].append(s)
        chiave = lambda s: (s.sigla, chi[s.uuid]["tipo"], chi[s.uuid]["ad"])
        disegnati = {i: {chiave(s): s for s in di[i] if s.uuid in chi} for i in canali}
        ferme = {i for i in canali if i in toccate}
        vecchie_ = {i for i in ferme if pagine_plc.di_prima(self, i)}

        # which of the new pages are not needed, because their channels are on a touched page
        fogli = crea(moduli, set(), lambda k, c=None: "").pag
        while True:
            coperti = {k for i in ferme for k in disegnati[i]}
            v = {i for f in fogli for i in canali if i not in ferme and set(f.get("canali", ())) & coperti and (set(f["canali"]) - coperti) & set(disegnati[i])}
            if not v:
                break
            ferme |= v
        alim_ = {i: pagine_plc.morsetti_alim(self, i) for i in ferme}
        posto, messe, manca = [], set(), []           # the pages in their order: ("nuova", k) or ("ferma", i)
        for k, f in enumerate(fogli):
            su = set(f.get("canali", ()))
            if "modulo" in f and not su:                # a page with the supply terminals only: not needed if they are on a page that stays
                ali = {frozenset(z) for z in f["alim"]}
                v = [i for i in sorted(ferme) if canali[i] == f["modulo"] and ali & alim_[i]]
                if v:
                    manca += [(f["modulo"], "ALIM", " ".join(sorted(z))) for z in sorted(ali - set().union(*(alim_[i] for i in ferme)), key=sorted)]
            else:
                v = [i for i in sorted(ferme) if su & set(disegnati[i])]
            if v:
                posto += [("ferma", i) for i in v if i not in messe]
                messe.update(v)
                manca += sorted(su - coperti)
            else:
                posto.append(("nuova", k))
        for i in sorted(ferme - messe):                 # modules or channels that are no longer in the table: after the pages of the same module
            k = [n for n, (t, x) in enumerate(posto) if (canali[x] if t == "ferma" else fogli[x].get("modulo")) == canali[i]]
            posto.insert(k[-1] + 1 if k else len(posto), ("ferma", i))

        nostre = elenchi | riepiloghi | set(canali)
        altri = [s for s in self.simboli.values() if s.pag.i not in nostre]
        filo = lambda s: next((num(f[1]) for f in self.fili_di.get((s.uuid, 0), []) if num(f[1])), "")
        conta = [-1]

        def vecchia(v, a):
            if v == ["project", "diagram"]:
                conta[0] += 1
                return conta[0] in nostre
            return False
        dati = togli_elementi(self.dati, vecchia)
        # symbol definitions left without pages are removed; those still in use stay, and the new ones take another name
        tenute = b"".join(ET.tostring(self.pagine[i].xml) for i in ferme | (toccate & (elenchi | riepiloghi)))
        libera = lambda n: b"embed://import/" + n.encode("utf-8") + b"/" not in dati + tenute
        cat = ["project", "collection", "category", "category"]
        dentro = [x.get("name", "") for x in ET.fromstring(dati).findall("collection/category[@name='import']/category")]
        orfane = {n for n in dentro if CATEGORIA_PLC.match(n) and libera(n)}
        liv = {}

        def orfana(v, a):
            liv[len(v)] = a.get("name")
            return v == cat and liv[3] == "import" and a.get("name") in orfane
        dati = togli_elementi(dati, orfana)
        nome = next(n for n in ["plc"] + ["plc_%d" % k for k in range(2, len(dentro) + 3)] if n not in set(dentro) - orfane)

        # where the pages go: in the place of the ones already there; after all the others if the pages have numbers written by hand
        resta_ = ET.fromstring(dati)
        vere = [p for p in self.pagine if p.i not in nostre] or self.pagine
        modello = vere[-1].xml
        quante = len(resta_.findall("diagram"))
        numeri = [int(m.group()) for m in (re.match(r"\d+", d.get("folio") or "") for d in resta_.findall("diagram")) if m]
        folio = max(numeri or [quante])
        inizio = sum(p.i not in nostre and p.i < min(nostre) for p in self.pagine) if nostre and not numeri else quante

        def etichetta(k):
            """Page number to write in the title block of the k-th page of the group."""
            f = modello.get("folio") or ""
            return f if "%" in f or not numeri else str(folio + k)

        def numero(k, c=None):
            """The same number as it is read, for the Page column of the summary. k: new page; c: channel, which may be on a touched page."""
            n = next((n for n, (t, x) in enumerate(posto, 1) if (t == "ferma" and c in disegnati[x]) or (t == "nuova" and x == k - 1)), None)
            return Pagina(inizio + n - 1, ET.Element("diagram", dict(modello.attrib, folio=etichetta(n)))).folio if n else ""

        # page arrows: first those of the diagram already linked to the pages being replaced, then the free ones with the same wire
        vecchie = {s.uuid: s for s in self.simboli.values() if s.pag.i in nostre - ferme and s.tipo in RIMANDI}
        fuori = [s for s in altri if s.tipo in RIMANDI]
        unite, libere = {}, collections.defaultdict(list)       # (wire, type of the arrow in the diagram) -> arrow
        for s in fuori:
            v = [vecchie[u] for u in s.link if u in vecchie]
            if v:
                unite[(filo(v[0]), s.tipo)] = s
            elif not any(u in self.simboli for u in s.link) and filo(s):
                libere[(filo(s), s.tipo)].append(s)
        for k, v in libere.items():
            if len(v) == 1:
                unite.setdefault(k, v[0])
        testo = crea(moduli, {f for f, t in unite if t == "previous_report"}, numero).xml()
        nuovo = ET.fromstring(testo.replace("embed://import/plc/", "embed://import/%s/" % nome))
        categoria = nuovo.find("collection/category/category")
        categoria.set("name", nome)
        base = 1 + max([int(x.get("id")) for x in self.root.iter("terminal") if (x.get("id") or "").isdigit()] or [0])
        nuovi = nuovo.findall("diagram")
        for d in nuovi:
            for a, v in modello.attrib.items():
                if a not in FORMATO_PAGINA:
                    d.set(a, v)
            if modello.find("properties") is not None:
                d.insert(0, modello.find("properties"))
            for x in d.findall("elements/element/terminals/terminal"):
                x.set("id", str(base + int(x.get("id"))))
        gruppo = [nuovi[x] if t == "nuova" else copy.deepcopy(self.pagine[x].xml) for t, x in posto]
        rifatte = [d for d, (t, _) in zip(gruppo, posto) if t == "nuova"]
        for k, (d, (t, _)) in enumerate(zip(gruppo, posto), 1):
            if t == "nuova" or numeri:
                d.set("folio", etichetta(k))
        info = lambda e, k: next((x.text or "" for x in e.iter("elementInformation") if x.get("name") == k), "")

        # what was added by hand to the lists goes on the new ones
        for i in sorted(toccate & (elenchi | riepiloghi)):
            sigle = {s.sigla for s in di[i] if pagine_plc.MODULO.search(s.tipo_file)}
            adatte = [d for d in rifatte if any(("/elenco_codici_" if i in elenchi else "/modulo_") in e.get("type") for e in d.iter("element"))]
            d = next((d for d in adatte if any(info(e, "label") in sigle for e in d.iter("element"))), adatte[0] if adatte else rifatte[0] if rifatte else gruppo[0])
            miei = {s.uuid for s in di[i] if not PAGINA_PLC.search(s.tipo_file)}
            for ramo in ("elements", "conductors", "shapes", "images", "tables"):
                for e in self.pagine[i].xml.findall(ramo + "/*"):
                    if ramo == "elements" and e.get("uuid") not in miei or ramo == "conductors" and not {e.get("element1"), e.get("element2")} <= miei:
                        continue
                    if d.find(ramo) is None:
                        ET.SubElement(d, ramo)
                    d.find(ramo).append(copy.deepcopy(e))

        # the summary and the channels of the touched pages: same links as if the page had been made again
        vecchio = {k: s for i in ferme for k, s in disegnati[i].items()}
        cambia, togli = {}, set()
        for k, d in enumerate(nuovi):
            if ("nuova", k) not in posto:
                for e in d.iter("element"):
                    if pagine_plc.CANALE.search(e.get("type")):
                        s = vecchio.get((info(e, "label"), pagine_plc.CANALE.search(e.get("type")).group(1).upper(), info(e, "plc_address") or (e.findtext("dynamic_texts/dynamic_elmt_text/text") or "")))
                        if s and s.sottotipo == "plc":
                            cambia[e.get("uuid")] = s.uuid
                    togli.add(e.get("uuid"))
        master = {s.sigla: s for i in riepiloghi for s in di[i] if pagine_plc.MODULO.search(s.tipo_file)}
        legati = {}
        ci_sono = {s.uuid for s in altri} | {s.uuid for i in ferme for s in di[i]}
        for d in rifatte:
            for e in d.iter("element"):
                m = master.get(info(e, "label")) if pagine_plc.MODULO.search(e.get("type")) else None
                lk = e.find("links_uuids")
                if m:
                    cambia[e.get("uuid")] = m.uuid
                for x in list(lk) if lk is not None else ():
                    if x.get("uuid") in togli and x.get("uuid") not in cambia:
                        lk.remove(x)
                if m:                                       # contacts drawn elsewhere by hand and linked to the module
                    for u in m.link:
                        if u in {s.uuid for s in altri}:
                            ET.SubElement(lk, "link_uuid", uuid=u)
        for d in rifatte:
            for e in d.iter():
                for a in ("uuid", "element1", "element2"):
                    if e.get(a) in cambia and e.tag in ("element", "link_uuid", "conductor"):
                        e.set(a, cambia[e.get(a)])
            for e in d.iter("element"):
                if pagine_plc.MODULO.search(e.get("type")):
                    legati.update((x.get("uuid"), e.get("uuid")) for x in e.iter("link_uuid"))
        ci_sono |= {e.get("uuid") for d in rifatte for e in d.iter("element")}
        campi = lambda x, y, pt, t: ET.Element("input", dict(x=str(x), y=str(y), z="5", text=t, font=genera_plc.F % pt, rotation="0", color="#000000"))
        for d, (t, i) in zip(gruppo, posto):
            if t == "nuova":
                continue
            simboli = {s.uuid: s for s in di[i]}
            xs = sorted({s.x for s in di[i] if s.uuid in chi})
            largo = min([114] + [b - a - 6 for a, b in zip(xs, xs[1:])])
            for e in d.findall("elements/element"):
                s = simboli.get(e.get("uuid"))
                if s is None or s.tipo in RIMANDI:
                    continue
                lk = e.find("links_uuids")
                for x in list(lk) if lk is not None else ():
                    if x.get("uuid") not in ci_sono:
                        lk.remove(x)
                if s.uuid in legati and not (lk is not None and any(x.get("uuid") == legati[s.uuid] for x in lk)):
                    if lk is None:
                        lk = ET.SubElement(e, "links_uuids")
                    ET.SubElement(lk, "link_uuid", uuid=legati[s.uuid])
                if s.uuid in testi and not pagine_plc.descrizione(d, s.x, s.y, testi[s.uuid], chi[s.uuid]["des"] or T("RISERVA"), testo_html, campi, largo):
                    resta[s.uuid].append(T("descrizione") + " " + (chi[s.uuid]["des"] or T("RISERVA")))
            # title of the page and heading: new addresses, new part number
            ind = {vecchi[s.uuid]: chi[s.uuid]["ad"] for s in di[i] if s.uuid in chi and vecchi[s.uuid]}
            if any(a != b for a, b in ind.items()):
                d.set("title", re.sub(r"(?<![\w.])(%s)(?![\w.])" % "|".join(map(re.escape, sorted(ind, key=len, reverse=True))), lambda m: ind[m.group()], d.get("title") or ""))
            if canali[i] in moduli:
                b = next(iter(moduli[canali[i]].values()))
                for x in d.findall("inputs/input"):
                    v = testo_html(x.get("text")).split()
                    if float(x.get("y") or 0) < 50 and v[:1] == [canali[i]] and len(v) > 1 and b["c"]["Codice"] not in v:
                        x.set("text", next((z.get("text") for k, f in enumerate(fogli) if f.get("modulo") == canali[i] for z in nuovi[k].findall("inputs/input") if float(z.get("y")) == 30), x.get("text")))

        # supply lines: one chain through all the pages, in their order
        def frecce(d):
            """[(arrow, wire, True if it comes in)] of the horizontal page arrows of the program."""
            fili = {c.get("element" + k): num(c.get("num")) for c in d.iter("conductor") for k in "12"}
            return [(e, fili.get(e.get("uuid"), ""), e.get("type").endswith("/%s.elmt" % genera_plc.ARRIVA)) for e in d.findall("elements/element")
                    if PAGINA_PLC.search(e.get("type")) and e.get("type").rsplit("/", 1)[-1][:-5] in genera_plc.FRECCE and int(float(e.get("orientation") or 0)) % 4 == 0]

        def collega(e, uuid):
            lk = e.find("links_uuids")
            if lk is None:
                lk = ET.Element("links_uuids")
                e.insert(list(e).index(e.find("terminals")) + 1 if e.find("terminals") is not None else 0, lk)
            for x in list(lk):
                lk.remove(x)
            if uuid:
                ET.SubElement(lk, "link_uuid", uuid=uuid)
        fuori_ = {s.uuid for s in altri}
        aperte = {}
        for d in gruppo:
            v = [x for x in frecce(d) if x[1] and not any(z.get("uuid") in fuori_ for z in x[0].iter("link_uuid"))]
            for e, w, entra in v:
                collega(e, None)
            for e, w, entra in v:
                if entra and w in aperte:
                    collega(e, aperte[w].get("uuid"))
                    collega(aperte.pop(w), e.get("uuid"))
            for e, w, entra in v:
                if not entra:
                    aperte[w] = e

        # a relay coil drawn again is still the same symbol: it keeps its identifier, so the contacts on the other pages stay linked
        bobine = {s.sigla: s for i in set(canali) - ferme for s in di[i] if s.sigla and s.tipo_file.endswith(BOBINE_PLC) and any(u in self.simboli for u in s.link)}
        for d in rifatte:
            for e in d.findall("elements/element"):
                s = bobine.pop(info(e, "label"), None) if e.get("type").endswith(BOBINE_PLC) else None
                if s:
                    for w in d.iter("conductor"):
                        for k in ("element1", "element2"):
                            if w.get(k) == e.get("uuid"):
                                w.set(k, s.uuid)
                    e.set("uuid", s.uuid)
                    for u in s.link:
                        if u in self.simboli:
                            ET.SubElement(e.find("links_uuids"), "link_uuid", uuid=u)
        if bobine:
            raise ValueError("Queste bobine hanno contatti collegati e non verrebbero ridisegnate: %s. Non ho inserito nulla." % ", ".join(sorted(bobine)))

        # link the arrows of the pages to those of the diagram and write the references with the real page numbers
        finali = resta_.findall("diagram")
        finali[inizio:inizio] = gruppo
        dove = {e.get("uuid"): (n, float(e.get("x")), float(e.get("y"))) for n, d in enumerate(finali, 1) for e in d.iter("element") if e.get("uuid")}
        legami, usati = {}, set()
        for d, (t, _) in zip(gruppo, posto):
            fili = {c.get("element" + k): num(c.get("num")) for c in d.iter("conductor") for k in "12"}
            linea = {id(x[0]) for x in frecce(d)}
            for e in d.findall("elements/element"):
                n = e.get("type").rsplit("/", 1)[-1][:-5]
                if n not in genera_plc.FRECCE or not PAGINA_PLC.search(e.get("type")):
                    continue
                lk = e.find("links_uuids")
                k = (fili.get(e.get("uuid"), ""), "next_report" if n == genera_plc.ARRIVA else "previous_report")
                if (lk is None or not len(lk)) and k in unite and k not in usati and (t == "nuova" or id(e) in linea):
                    usati.add(k)
                    collega(e, unite[k].uuid)
                    lk = e.find("links_uuids")
                    legami[unite[k].uuid] = e.get("uuid")
                scritta = genera_plc.riferimento(*dove[lk[0].get("uuid")]) if lk is not None and len(lk) and lk[0].get("uuid") in dove else ""
                z = e.find("dynamic_texts/dynamic_elmt_text")
                if z is not None and z.find("text") is not None:
                    z.set("x", str(genera_plc.x_scritta(n, scritta)))
                    z.find("text").text = scritta
        persi = sorted({s.pos for s in fuori if s.uuid not in legami and any(u in vecchie for u in s.link)})
        toccate_ = {s.uuid for s in fuori if s.uuid in legami or any(u in vecchie for u in s.link)}
        fatte = [ET.tostring(d, encoding="utf-8") for d in gruppo]
        ora = [None]

        def vecchio_legame(v, a):
            if v[-1] == "element" and a.get("uuid"):
                ora[0] = a.get("uuid")
            return v[-1] == "link_uuid" and ora[0] in toccate_ and a.get("uuid") in vecchie
        if toccate_:
            dati = togli_elementi(dati, vecchio_legame)
        for s, n in legami.items():
            def suo(v, a, s=s):
                if v[-1] == "element" and a.get("uuid"):
                    ora[0] = a.get("uuid")
                return v[-1] == "links_uuids" and ora[0] == s
            pezzo = ('<link_uuid uuid="%s"/>' % n).encode()
            dati = (aggiungi_dentro(dati, suo, pezzo)
                    or aggiungi_dentro(dati, lambda v, a, s=s: v[-1] == "element" and a.get("uuid") == s, b"<links_uuids>" + pezzo + b"</links_uuids>"))
            if self.simboli[s].tipo_file.endswith("/%s.elmt" % genera_plc.ARRIVA):
                dati = self._scritta_arrivo(dati, s, genera_plc.riferimento(*dove[n]))
        pagine = b"\n    " + b"\n    ".join(fatte)
        k = posizioni(dati, lambda v, a: v == ["project", "diagram"])
        # there were only PLC pages: insert before the symbols
        taglio = k[inizio - 1][1] if inizio else k[0][0] if k else next((i for i, _, _ in posizioni(dati, lambda v, a: v == cat[:2])), None)
        if inizio == 0:
            pagine += b"\n    "
        dati = dati[:taglio] + pagine + dati[taglio:] if taglio is not None else aggiungi_dentro(dati, lambda v, a: v == cat[:1], pagine)
        for n, (i, _, _) in reversed(list(enumerate(posizioni(dati, lambda v, a: v == ["project", "diagram"]), 1))):       # "order" follows the position
            m = TAG_XML.match(dati, i)
            dati = dati[:i] + re.sub(rb'(\sorder\s*=\s*)("[^"]*"|\'[^\']*\')', lambda z: z.group(1) + b'"%d"' % n, m.group(), count=1) + dati[m.end():]
        c = ET.tostring(categoria, encoding="utf-8")
        imp = b'<category name="import"><names><name lang="it">Importati</name></names>' + c + b"</category>"
        dati = (aggiungi_dentro(dati, lambda v, a: v == cat[:3] and a.get("name") == "import", c)
                or aggiungi_dentro(dati, lambda v, a: v == cat[:2], imp)
                or aggiungi_dentro(dati, lambda v, a: v == cat[:1], b"<collection>" + imp + b"</collection>"))

        # check again: right pages in the right order, the others identical, the drawing of the touched ones unchanged, every new symbol with its definition
        fine = ET.fromstring(dati)

        def senza_legami(d):
            """Page without the links and texts that are allowed to change, to compare before and after."""
            d = copy.deepcopy(d)
            d.attrib.pop("order", None)
            for e in d.iter("element"):
                for k in ("links_uuids", "dynamic_texts") if e.get("uuid") in toccate_ else ():
                    if e.find(k) is not None:
                        e.remove(e.find(k))
            return ET.tostring(d).strip()

        def disegno(d):
            """The drawing alone: symbols and wires."""
            return (sorted((e.get("uuid") or "", e.get("type"), e.get("x"), e.get("y"), e.get("orientation") or "") for e in d.findall("elements/element")),
                    sorted(tuple(c.get(a) or "" for a in ("element1", "terminal1", "element2", "terminal2", "num")) + (ET.tostring(c, method="xml"),) for c in d.findall("conductors/conductor")))
        dopo = fine.findall("diagram")
        dentro_ = dopo[inizio:inizio + len(gruppo)]
        def_ = {"embed://import/%s/%s" % (x.get("name"), e.get("name")) for x in fine.findall("collection/category[@name='import']/category") for e in x.findall("element")}
        if (len(dopo) != quante + len(gruppo) or [senza_legami(d) for d in dopo[:inizio] + dopo[inizio + len(gruppo):]] != [senza_legami(p.xml) for p in self.pagine if p.i not in nostre]
                or any(disegno(d) != disegno(self.pagine[i].xml) for d, (t, i) in zip(dentro_, posto) if t == "ferma")
                or any(PAGINA_PLC.search(e.get("type")) and e.get("type") not in def_ for d in dentro_ for e in d.findall("elements/element"))
                or len(self.uuid_doppi(dopo)) > len(self.uuid_doppi(self.root.findall("diagram")))):
            raise ValueError("verifica delle pagine PLC fallita, schema non modificato")
        for s, n in legami.items():
            if not any(e.get("uuid") == s and [x.get("uuid") for x in e.iter("link_uuid")] == [n] for d in dopo for e in d.iter("element")):
                raise ValueError("verifica dei rimandi delle pagine PLC fallita, schema non modificato")

        # the new pages carry the fingerprint of their drawing, to recognise later what is changed by hand
        c = Controllo(self.file, self.con_standard, dati)
        mod = {}
        for n, (t, _) in enumerate(posto, inizio):
            if t == "nuova":
                v = pagine_plc.portatori(c, n)
                w = pagine_plc.firma(c, n, num, testo_html) if v else ""
                mod.update(((s.xml, "info", pagine_plc.DISEGNO), w) for s in v)
        dati = c._scrivi(mod)

        # what the table asks for and only a hand can draw
        ora_ = {i: Pagina(inizio + n, d, len(dopo)).folio for n, (d, (t, i)) in enumerate(zip(gruppo, posto)) if t == "ferma"}
        fare = []
        for i in sorted(ora_, key=lambda i: posto.index(("ferma", i))):
            for s in sorted(di[i], key=lambda s: (s.y, s.x)):
                v = list(resta.get(s.uuid, ()))
                if s.uuid in chi and chi[s.uuid]["dis"] == "no":
                    v.append(T("da togliere"))
                if v:
                    fare.append("%s pag. %s: %s" % (chi[s.uuid]["ad"] if s.uuid in chi else s.sigla, ora_[i], ", ".join(v)))
        fare += ["%s %s: %s" % (k[0], k[2], T("da disegnare")) for k in manca]
        return dati, dict(nuove=len(rifatte), collegate=len(legami), persi=persi, sostituite=len(nostre - ferme), da_fare=fare,
                          ritoccate=["%s (pag. %s)" % (canali[i], ora_[i]) for t, i in posto if t == "ferma" and i not in vecchie_],
                          di_prima=list(dict.fromkeys(canali[i] for t, i in posto if t == "ferma" and i in vecchie_)))

    @staticmethod
    def uuid_doppi(pagine):
        """Identifiers used by more than one symbol."""
        return [u for u, n in collections.Counter(e.get("uuid") for d in pagine for e in d.findall("elements/element") if e.get("uuid")).items() if n > 1]

    # ---------------- writing the corrections ----------------
    def correggi(self, scelte, spostati=None, campi=None):
        """Bytes of the corrected file. scelte: {id of the proposal: new text}; spostati: {terminal uuid: new strip}; campi: {uuid: {field: value}}."""
        mod, parole, coppie = {}, collections.defaultdict(list), {}
        for p in self.proposte:
            if p["id"] not in scelte:
                continue
            if isinstance(p["modifiche"], tuple):       # two page arrows to link
                a, b = p["modifiche"]
                coppie.update({a: b, b: a})
                continue
            nuovo = scelte[p["id"]]
            if callable(p["modifiche"]):
                for e, tipo, nome, v in p["modifiche"](nuovo):
                    mod[(e, tipo, nome)] = v
            else:
                for e, a, i, j, w in p["modifiche"]:
                    parole[(e, a)].append((i, j, nuovo))
        # words are replaced from the last to the first, so that the positions stay valid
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
        # wires moved to another strip: the terminal takes its label
        for u, nome in (spostati or {}).items():
            for e, tipo, z, v in self._cambia_sigla(self.simboli[u])(nome):
                mod[(e, tipo, z)] = v
        articoli = {numero_ordine(x).lower(): x for x in catalogo() if numero_ordine(x) != x["designation"]} if campi else {}
        for u, v in (campi or {}).items():
            e = self.simboli[u].xml
            x = articoli.get(v.get("designation", "").strip().lower())
            if x:       # typed without the prefix: the diagram takes the code of the catalogue
                v = dict(v, designation=x["designation"], manufacturer_reference=numero_ordine(x))
            esistenti = {i.get("name"): i for i in e.iter("elementInformation")}
            for k, t in v.items():
                if k not in self.CAMPI_DISTINTA:
                    raise ValueError("campo sconosciuto: " + k)
                if k in esistenti:
                    mod[(esistenti[k], "testo", None)] = t.strip()
                elif t.strip():
                    mod[(e, "info", k)] = t.strip()
        return self._collega(self._scrivi(mod), coppie)

    def _collega(self, dati, coppie):
        """Links page arrows without a link. coppie: {uuid: partner}, in both directions. Nothing else in the file changes."""
        if not coppie:
            return dati
        dove = {s: (self.simboli[s].pag.i + 1, self.simboli[s].x, self.simboli[s].y) for s in coppie}
        tagli, ora, par = [], [None, False, False], xml.parsers.expat.ParserCreate()      # ora: arrow, link written, reference text of an incoming arrow

        def apre(n, a):
            k = par.CurrentByteIndex
            if n == "element" and a.get("uuid") in coppie:
                ora[:] = a["uuid"], False
            elif ora[0] and n == "links_uuids" and not ora[1]:
                m = TAG_XML.match(dati, k)
                pezzo = b'<link_uuid uuid="%s"/>' % coppie[ora[0]].encode()
                tagli.append((m.start(), m.end(), b"<links_uuids>" + pezzo + b"</links_uuids>") if m.group(1) else (m.end(), m.end(), pezzo))
                ora[1] = True

        def chiude(n):
            if n == "element" and ora[0]:
                if not ora[1]:
                    k = par.CurrentByteIndex
                    tagli.append((k, k, b'<links_uuids><link_uuid uuid="%s"/></links_uuids>' % coppie[ora[0]].encode()))
                ora[0] = None
        par.StartElementHandler, par.EndElementHandler = apre, chiude
        par.Parse(dati, True)
        pezzi, k = [], 0
        for i, j, v in tagli:
            pezzi += [dati[k:i], v]
            k = j
        nuovi = b"".join(pezzi) + dati[k:]
        for s, n in coppie.items():
            if self.simboli[s].tipo_file.endswith("/%s.elmt" % genera_plc.ARRIVA):
                nuovi = self._scritta_arrivo(nuovi, s, genera_plc.riferimento(*dove[n]))
        # read again: each arrow has its partner only, all the rest is as before
        prima, dopo = ({e.get("uuid"): [x.get("uuid") for x in e.iter("link_uuid")] for e in ET.fromstring(d).iter("element") if e.get("uuid")} for d in (dati, nuovi))
        if dopo != dict(prima, **{s: [n] for s, n in coppie.items()}):
            raise ValueError("i rimandi non tornano dopo la scrittura: non ho cambiato nulla")
        return nuovi

    @staticmethod
    def _scritta_arrivo(dati, s, scritta):
        """Writes the reference on the incoming arrow s: QET does not realign to the right a text that was empty."""
        ora = [None]

        def sua(v, a):
            if v[-1] == "element" and a.get("uuid"):
                ora[0] = a.get("uuid")
            return v[-1] == "dynamic_elmt_text" and ora[0] == s and a.get("text_from") == "ElementInfo"
        for i, j, _ in posizioni(dati, sua)[:1]:
            z = re.sub(rb'(<dynamic_elmt_text\b[^>]*?\sx=")[^"]*', lambda m: m.group(1) + str(genera_plc.x_scritta(genera_plc.ARRIVA, scritta)).encode(), dati[i:j], count=1)
            z = re.sub(rb"<text ?/>|<text>[^<]*</text>", b"<text>" + scritta.encode() + b"</text>", z, count=1)
            dati = dati[:i] + z + dati[j:]
        return dati

    def _scrivi(self, mod):
        """mod: {(element, "attr" | "testo" | "sigla" | "info", name): value} -> bytes of the file with only those points changed.

        The XML is not written again from the tree: that would reformat the whole file. The byte position of every element is found with expat
        and only the attribute or the text concerned is cut and replaced.
        """
        if not mod:
            return self.dati
        dati = self.dati
        if re.match(rb"\s*<\?xml[^>]*encoding=[\"'](?!utf-?8)", dati, re.I):
            raise ValueError("il file non è in UTF-8")
        # byte offset of every start tag, in the same order as root.iter()
        inizi, par = [], xml.parsers.expat.ParserCreate()
        par.StartElementHandler = lambda *_: inizi.append(par.CurrentByteIndex)
        par.Parse(dati, True)
        ordine = {e: k for k, e in enumerate(self.root.iter())}

        def x(v, attr=False):
            """Value escaped for XML, as bytes."""
            v = v.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\r", "&#xd;")
            if attr:
                v = v.replace('"', "&quot;").replace("\n", "&#xa;").replace("\t", "&#x9;")
            return v.encode("utf-8")
        # cuts: (start, end, new bytes); applied all together at the end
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
        for e, righe in nuove.items():      # fields to add to a symbol that does not have them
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
        """Reads the result again and makes sure that only what was requested has changed. Raises an error otherwise: nothing is written."""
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
        # walk both trees side by side; only the information elements added on purpose may be extra
        for e in attesi:
            n = nuovo[i] if i < len(nuovo) else None
            while n is not None and n.tag != e.tag and n.tag in ("elementInformations", "elementInformation"):
                i += 1
                n = nuovo[i]
            while n is not None and e.tag == "elementInformation" and n.tag == e.tag and n.get("name") != e.get("name"):
                i += 1
                n = nuovo[i]
            if n is None or n.tag != e.tag:
                raise ValueError("verifica fallita: struttura cambiata, schema non modificato")
            a = dict(e.attrib, **attr.get(e, {}))
            t = mod.get((e, "testo", None), e.text)
            if n.attrib != a or (n.text or "").strip() != (t or "").strip() and e not in padre_sigla:
                raise ValueError("verifica fallita su <%s>, schema non modificato" % e.tag)
            i += 1
        if i != len(nuovo):
            raise ValueError("verifica fallita: elementi in più, schema non modificato")


CSS = stile.BASE + """
body{max-width:none}.spi{max-width:80rem}
section.c h2.tit{margin-top:14px}#vb .att:has(>#x_m:empty):has(>#x_ok[hidden]){display:none}td.d{width:16%}td.g{width:6.5rem;font-weight:600}
fieldset{border:0;padding:0;margin:0 0 14px;display:flex;gap:10px;flex-wrap:wrap}fieldset label{background:var(--c2);border-radius:99px;padding:5px 14px 5px 11px;font-weight:600}fieldset input{margin-right:5px}
body.no-errore tr.r-errore,body.no-attenzione tr.r-attenzione,body.no-info tr.r-info{display:none}
td.s{width:1.5rem}input[type=text]{width:100%;min-width:9rem}
@media(min-width:900px){section.c table{table-layout:fixed}section.c th:nth-child(1){width:34px}section.c th:nth-child(2){width:120px}section.c th:nth-child(4){width:200px}section.c th:nth-child(5){width:300px}}
.barra{z-index:7;position:sticky;bottom:12px;background:var(--es);border-radius:12px;padding:12px 20px;box-shadow:0 4px 18px #0005}.barra p{margin:0;color:var(--t)}
.largo{overflow-x:auto}@media print{section.c,.barra,fieldset{display:none}}"""

JS = """
var M;const T=%s;const q=(s,e=document)=>[...e.querySelectorAll(s)];
// every correction is a table row with a tick box (.k) and a text box (.t)
const righe=()=>q('tr[data-id]');
// label of the Apply button: how many corrections and parts list fields are ready
function conta(){const n=righe().filter(r=>q('.k',r)[0].checked).length;
 const c=!M?0:cambiati(),b=document.getElementById('ap');b.disabled=!(n||c);
 const v=[];if(n)v.push(n+(n==1?' correzione':' correzioni'));if(c)v.push(c+(c==1?' campo di distinta':' campi di distinta'));b.textContent='Applica'+(v.length?': '+v.join(', '):'');}
// writing a text ticks the row; a row without text cannot be ticked
righe().forEach(r=>{const k=q('.k',r)[0],t=q('.t',r)[0];
 t.addEventListener('input',()=>{k.checked=t.value.trim()!=='';conta()});
 k.addEventListener('change',()=>{if(k.checked&&!t.value.trim()){k.checked=false;t.focus()}conta()});});
// "all" button of a group: ticks or unticks the rows that have a text
q('.tutte').forEach(b=>b.onclick=()=>{const v=q('tr[data-id]',b.closest('section')).filter(r=>r.dataset.g===b.dataset.g&&q('.t',r)[0].value.trim());
 const on=v.some(r=>!q('.k',r)[0].checked);v.forEach(r=>q('.k',r)[0].checked=on);conta()});
// every request goes to the local server; X-Versione tells which version of the file the page shows
async function invia(p,d){const r=await fetch('/'+T+'/'+p,{method:'POST',headers:{'Content-Type':'application/json','X-Versione':M?D.v:''},body:JSON.stringify(d)});return r.json()}
// "It is correct": adds the word to the personal dictionary
q('.diz').forEach(b=>b.onclick=async()=>{const r=b.closest('tr');const x=await invia('parola',{parola:r.dataset.w});if(x.ok){D.giro=x.giro;r.remove();conta()}else document.getElementById('msg').textContent=x.errore});
document.body.classList.add('app');
// result box of a tab: tone (v fine, a to be checked, e errors), title, text; and the number next to the name of the tab
function esito(id,tono,titolo,testo){const e=document.getElementById(id);e.className='esito '+tono;q('b',e)[0].textContent=titolo;q('.tx span',e)[0].textContent=testo||''}
function conto(id,n){const e=document.getElementById('n_'+id);e.textContent=n;e.classList.toggle('zero',!n)}
const dimmi=x=>{document.getElementById('msg').textContent=x};
// a row is recognised after the reload by its position and current text
const chiave=r=>[1,2].map(i=>r.cells[i].textContent).join('|');
// after a change the page is loaded again with the updated diagram: the message and the ticks not applied yet are kept
function rifatto(x,applicate){try{sessionStorage.msg=[x.messaggio,...(x.avvisi||[])].join('\\n');
 sessionStorage.spunte=applicate?'':JSON.stringify(righe().map(r=>[chiave(r),q('.k',r)[0].checked,q('.t',r)[0].value]))}catch(_){}
 window.ricarico=true;location.reload()}
// after the reload: show the message again and restore the ticks
try{if(sessionStorage.msg)dimmi(sessionStorage.msg);if(sessionStorage.spunte){const S=new Map(JSON.parse(sessionStorage.spunte).map(x=>[x[0],x]));righe().forEach(r=>{const x=S.get(chiave(r));if(x){q('.k',r)[0].checked=x[1];q('.t',r)[0].value=x[2]}})}
 sessionStorage.removeItem('msg');sessionStorage.removeItem('spunte')}catch(_){}
// writes the corrections into the copy, then reloads
async function applica(d,applicate){dimmi('Aggiorno lo schema...');let x;try{x=await invia('applica',d)}catch(e){return dimmi('Il programma non risponde: riavvialo.')}
 if(x.ok)rifatto(x,applicate);else dimmi('Non ho scritto nulla: '+x.errore)}
document.getElementById('ap').onclick=()=>{const s={};righe().forEach(r=>{if(q('.k',r)[0].checked)s[r.dataset.id]=q('.t',r)[0].value});applica({scelte:s,campi:CM},true)};
// undo the last change, start again from the original
for(const [i,p,t] of [['cp_ann','annulla',''],['cp_rip','riparti',"Torno all'originale? Tutte le modifiche, anche quelle fatte in QET, vengono tolte."]]){const b=document.getElementById(i);
 if(b)b.onclick=async()=>{if(t&&!confirm(t))return;const x=await invia(p,{});if(x.ok)rifatto(x);else dimmi(x.errore)}}
// rename the diagram and its files; tidy up the files of an old job
const perse=()=>!dispatchEvent(new Event('beforeunload',{cancelable:true}));
document.getElementById('cp_nome').onclick=async e=>{const v=e.target.dataset.nome,n=prompt('Nuovo nome del lavoro. Prima chiudi lo schema in QElectroTech e le tabelle in Excel.',v);if(n===null||n.trim()===v)return;
 if(perse()&&!confirm('Ci sono modifiche non salvate in questa pagina: rinominando si perdono. Continuo?'))return;
 let x;try{x=await invia('rinomina',{nome:n})}catch(_){return dimmi('Il programma non risponde: riavvialo.')}if(x.ok)rifatto(x);else dimmi(x.errore)};
q('[data-ord]').forEach(b=>b.onclick=async()=>{if(perse()&&!confirm('Ci sono modifiche non salvate in questa pagina: continuando si perdono. Continuo?'))return;
 let x;try{x=await invia('ordina',{si:!!b.dataset.ord})}catch(_){return dimmi('Il programma non risponde: riavvialo.')}if(x.ok)rifatto(x);else dimmi(x.errore)});
// close the Toolkit and open the diagram in QElectroTech
document.getElementById('cp_qet').onclick=async()=>{
 // tabs with unsaved changes stop "beforeunload": the same signal is used here
 if(perse()&&!confirm('Ci sono modifiche non salvate in questa pagina. Chiudo lo stesso?'))return;
 const n=righe().filter(r=>q('.k',r)[0].checked).length+cambiati();if(n&&!confirm('Ci sono correzioni pronte ma non applicate: '+n+'. Apro lo schema senza applicarle?'))return;
 let x;try{x=await invia('chiudi_qet',{})}catch(e){return dimmi('Il programma non risponde: riavvialo.')}
 if(!x.ok)return dimmi(x.errore);clearInterval(vivo);window.onbeforeunload=null;document.body.innerHTML='<h1></h1><p></p>';q('h1')[0].textContent=x.messaggio;q('p')[0].textContent='Puoi chiudere questa scheda.';window.close()};
// heartbeat: the server stops by itself a few minutes after the page is closed
const vivo=setInterval(()=>fetch('/'+T+'/vivo',{method:'POST'}).catch(()=>{}),20000);
"""


CSS += """
.schede{display:flex;flex-wrap:wrap;gap:2px;border-bottom:1px solid var(--b)}.schede button{background:none;color:var(--s);border-bottom:3px solid transparent;border-radius:8px 8px 0 0;padding:11px 15px}.schede button:hover{background:none;color:var(--t)}
.schede button[aria-selected=true]{border-color:var(--v);color:var(--t);font-weight:650}.schede button:has(.zero):not([aria-selected=true]){opacity:.65}
.nu{display:inline-block;min-width:22px;box-sizing:border-box;padding:0 7px;margin-left:8px;border-radius:99px;background:var(--c3);color:var(--t);font-size:.8125rem;font-weight:650;line-height:22px;text-align:center}.nu.rosso{background:var(--e);color:var(--et)}
.nomi{display:flex;flex-wrap:wrap;gap:6px;margin:16px 0}.nomi button.sopra,.liv.sopra,.bl.sopra{outline:2px dashed var(--i);outline-offset:1px}
.att{display:flex;flex-wrap:wrap;gap:8px 10px;align-items:center;margin:12px 0}
.bl{display:grid;grid-template-columns:52px 1fr 64px;margin:0 0 4px;align-items:stretch}.bl .man{cursor:grab;color:var(--s);display:flex;align-items:center;gap:6px;font-variant-numeric:tabular-nums}
.liv{display:grid;grid-template-columns:minmax(0,1fr) 11rem minmax(0,1fr);background:var(--c1);border:1px solid var(--c3);border-bottom-width:0;min-height:36px}.liv:last-child{border-bottom-width:1px}
.liv>div{padding:5px 10px;overflow-wrap:anywhere;font-size:.9rem}.liv .l{text-align:right}.liv .c{border:solid var(--c3);border-width:0 1px;text-align:center;background:var(--es)}
.liv .c b{display:block;font-size:1rem}.pt{cursor:grab;display:inline-block;border-radius:5px;padding:2px 8px;margin:2px;font-size:.8rem;background:var(--c3)}
.pt[aria-pressed=true]{background:var(--v);color:var(--vt)}.liv.corto .c{color:var(--e)}.liv.vuoto .c b{color:var(--s);font-weight:400}
.largo td,.largo th{overflow-wrap:normal}.largo td:first-child,.largo td .m{white-space:nowrap}#tdi td:first-child,#tdi th:first-child{position:sticky;left:0;background:var(--c1);z-index:1;min-width:6rem}#tdi td:first-child small{white-space:normal}#tdi td:nth-child(3) input{min-width:9rem}#tdi td:nth-child(4) input{min-width:8rem}#tdi td:last-child .m{display:block;margin:0 0 4px}
.man{flex-wrap:wrap;align-content:center}
.op{display:flex;flex-direction:column;justify-content:center;gap:2px;padding-left:6px}.op button{padding:0 8px;font-size:.8rem;line-height:1.5}.nota{font-size:.75rem;display:block}
#dis{overflow-x:auto;margin:12px 0}#dis svg{border-radius:8px;display:block;margin-bottom:12px}
@media print{.schede,.nomi,.att,.op,#vc,#vd{display:none!important}.pt{background:none}.bl{break-inside:avoid;grid-template-columns:36px 1fr 0}}"""

# Every tab has the same shape: description, main actions (.azioni), messages, choice of the section (.nomi), content
CSS += """
.azioni{position:sticky;top:0;z-index:6;background:var(--f);margin:0 0 4px;padding:8px 0 12px}
.nomi{align-items:center;margin:10px 0 14px}.nomi::before{content:attr(aria-label)":";color:var(--s);font-size:.9rem;margin-right:4px}
.nomi button.m{border-radius:999px;padding:6px 14px}
.nomi button.m[aria-pressed=true]{background:color-mix(in srgb,var(--v) 22%,var(--f));box-shadow:inset 0 0 0 1.5px var(--v);font-weight:650}
.barra:has(#msg:empty){display:none}
#gde dl{display:grid;grid-template-columns:max-content 1fr;gap:5px 16px;margin:10px 0}#gde dt{font-weight:600}#gde dd{margin:0;color:var(--s)}#gt th[title]:not([title=""]){cursor:help}"""

HTML_MORS = """<div id=vm hidden>
<p class=spi>Metti in ordine i morsetti, poi inserisci il disegno in fondo allo schema. Se l'avevi già inserito da qui viene sostituito; le morsettiere disegnate a mano restano.</p>
""" + stile.esito("", "morsetti", "", "", id_="es_tm") + """
<div class="att azioni"><button class="p i i-giu" id=mi1>Inserisci</button><button id=mit>Inserisci tutte le morsettiere</button><button id=mis hidden>Applica solo i fili spostati</button><button id=ved aria-expanded=false>Vedi disegno</button></div>
<div class=nomi id=nomi role=group aria-label="Morsettiere"></div><p id=rie></p><p id=mpo></p>
<div class=att><label>Tieni sopra la posizione <select id=sop></select></label><button class=m id=sopt>Usa per tutte le morsettiere</button><button class=m id=sopq hidden>Usa sempre per tutti gli schemi</button></div>
<div class=att><label>Ordina <select id=ord><option value="">scegli...</option><option value=n>per numero di filo</option><option value=p>per pagina dello schema</option><option value=u>per posizione e utenza</option></select></label>
<label>Tipo di morsetti <select id=dop><option value="">scegli...</option><option value=1>tutti singoli</option><option value=2>tutti doppi (due piani)</option></select></label><button class=m id=ann>Annulla</button><label><input type=checkbox id=rif> Riferimento di pagina</label></div>
<details><summary>Come si sposta a mano, scorte, stampa</summary>
<p>Ogni riga è un morsetto. Trascina la riga per cambiarle posto. Il pulsante 1/2 a destra lo fa singolo o doppio.</p>
<p>Le etichette (es. 20-D2) sono i punti dello schema collegati a quel morsetto. Trascinane una su un'altra riga, o sul nome di un'altra morsettiera, per spostare il filo. Senza trascinare: clicca l'etichetta e poi "Metti qui".</p>
<div class=att><button class=m id=sc1>+ Scorta singola</button><button class=m id=sc2>+ Scorta doppia</button><button class=m id=rip>Rimetti l'ordine dello schema</button><button class=m id=sv>Scarica SVG</button><button class=m id=cs>Scarica CSV</button><button class=m id=st>Stampa</button></div></details>
<div id=dis hidden translate=no></div><div id=mor></div>
<details><summary>Come decide cosa va sopra e cosa sotto</summary><p>Ogni componente ha in QET il campo Posizione. I componenti nella posizione scelta in "Tieni sopra" stanno sopra, quelli in un'altra posizione stanno sotto. Con "automatica" il programma decide così:</p>
<ul><li>se anche la morsettiera ha una posizione, è quadro quello che ha la stessa posizione e campo tutto il resto;</li><li>se la morsettiera non ce l'ha, sono quadro solo le posizioni scritte in Dati, Impostazioni, voce <b>posizioni_quadro</b>: adesso c'è scritto <b>__QUADRO__</b>;</li><li>i motori senza posizione sono campo; gli altri componenti senza posizione non contano.</li></ul>
<p>In posizioni_quadro si scrive la posizione senza il +. Vale solo quella esatta: Q1 non comprende Q1.P1. Più posizioni si separano con uno spazio; con l'asterisco, Q* vale per tutte quelle che iniziano per Q.</p></details>
</div>"""

HTML_DIST = """<div id=vd hidden>
<p class=spi>Compila i dati dei componenti, poi premi "Applica": finiscono nello schema. In QET la tabella si crea dal menu Progetto, "Aggiungi una nomenclatura".</p>
""" + stile.esito("", "distinta", "", "", id_="es_td") + """
<div class="att azioni" data-ap><button id=c1>Scarica elenco CSV</button><button id=c2>Scarica distinta raggruppata CSV</button><button id=c3>Apri il catalogo</button></div>
<div class=att><label>Cerca <input type=text id=ce style="width:12rem"></label><label><input type=checkbox id=sm> Solo quelli senza codice</label></div>
<div class=due><aside class=riq><h2>Catalogo</h2><p id=cn></p><input type=text id=cq placeholder="Cerca codice, marca, descrizione" aria-label="Cerca nel catalogo"><div id=cv></div>
<p><button class=m id=ca>Aggiungi al catalogo i codici compilati</button></p></aside><div class="riq largo"><table id=tdi></table></div></div></div>"""

CSS += """
#gt td{padding:3px 6px 3px 0;vertical-align:middle}@media print{#vg{display:none!important}}"""

CSS += """
#cf_r td:first-child{width:5.5rem;font-weight:600}#cf_r tr.nuovo td:first-child{color:var(--v)}#cf_r tr.tolto td:first-child{color:var(--e)}#cf_r tr.cambiato td:first-child{color:var(--a)}#cf_r del{color:var(--e)}#cf_r summary{font-size:1.1rem;font-weight:600;color:var(--t);margin:0 0 6px}"""

HTML_CONFRONTO = """<div id=vf hidden>
<p class=spi>Cosa è cambiato tra due revisioni: componenti, fili, morsetti, canali PLC, scritte e cartiglio. Qui si guarda soltanto: gli schemi non vengono modificati.</p>
""" + stile.esito("", "confronto", "Nessuna revisione scelta", "Scegli l'altro file .qet: qui compare cosa è cambiato.", id_="es_tf") + """
<div class="att azioni"><button class="p i i-apri" id=cf_s>Scegli l'altra revisione</button><button id=cf_o>Confronta con l'originale</button><button id=cf_x disabled>Esporta in Excel</button><button id=cf_p disabled>Stampa</button><input type=file id=cf_f accept=".qet" hidden></div>
<p id=cf_m role=status></p><div class=att><label><input type=checkbox id=cf_v checked> L'altra revisione è la più vecchia</label></div><div id=cf_r></div></div>"""

JS_CONFRONTO = r"""
(()=>{let ult=null;const dico=t=>{el('cf_m').textContent=t},tipi={nuovo:'Nuovo',tolto:'Tolto',cambiato:'Cambiato'};
el('cf_o').hidden=!el('cp_rip');
// asks the server for the differences and shows one table per group
async function va(d){ult=d;dico('Confronto gli schemi...');el('cf_r').innerHTML='';el('cf_x').disabled=el('cf_p').disabled=true;let r;
 try{r=await invia('confronta',{...d,prima:el('cf_v').checked})}catch(e){return dico('Il programma non risponde: riavvialo.')}
 if(!r.ok){esito('es_tf','e','Confronto non riuscito',r.errore);return dico('')}
 const n=r.righe.filter(x=>x.g!==r.gruppi[r.gruppi.length-1]).length;dico('');esito('es_tf',n?'a':'v',n===1?'1 differenza':n?`${n} differenze`:'Nessuna differenza',`Da ${r.da} a ${r.a}.`);el('cf_x').disabled=el('cf_p').disabled=!r.righe.length;
 el('cf_r').innerHTML=r.gruppi.map((g,i)=>{const v=r.righe.filter(x=>x.g===g);return v.length?`<details class=riq${i<r.gruppi.length-1?' open':''}><summary>${esc(g)}: ${v.length}</summary><div class=largo><table><tr><th>Tipo<th>Cosa<th>Dove<th>Prima<th>Adesso</tr>`+
  v.map(x=>`<tr class=${x.t}><td>${tipi[x.t]}<td>${esc(x.cosa)}<td>${esc(x.dove)}<td translate=no>${esc(x.prima)}<td translate=no>${esc(x.dopo)}</tr>`).join('')+'</table></div></details>':''}).join('')}
// choice of the other revision: the file is read here and sent to the local server
el('cf_s').onclick=()=>el('cf_f').click();el('cf_o').onclick=()=>va({originale:true});el('cf_v').onchange=()=>{if(ult)va(ult)};
el('cf_f').onchange=e=>{const f=e.target.files[0];e.target.value='';if(!f)return;const l=new FileReader();l.onload=()=>va({nome:f.name,dati:l.result.split(',')[1]||''});l.readAsDataURL(f)};
// the same table as an Excel file
el('cf_x').onclick=async()=>{const r=await invia('confronto_excel',{});dico(r.ok?r.messaggio:'Tabella non esportata: '+r.errore)};
el('cf_p').onclick=()=>print()})();
"""

HTML_DATI = """<div id=vg hidden>
<p class=spi>Tabelle e regole usate dal programma. Le modifiche valgono per tutti gli schemi.<br>Cartella dei tuoi dati: <b id=gcart translate=no></b></p>
""" + stile.esito("", "dati", "", "", id_="es_tg") + """
<div class=nomi id=gn role=group aria-label="Tabelle"></div>
<div class="att azioni"><button class="p i i-salva" id=gs disabled>Salva</button><button id=gu disabled>Annulla modifica</button><button id=gp>+ Riga</button><button id=gd>Duplica riga</button><select id=gw aria-label="Versioni precedenti"></select><button id=gcs>Confronta con un CSV</button><input type=file id=gcsf accept=".csv,.txt,.tsv" hidden><button id=gr>Torna ai valori di partenza</button><button id=ga>Apri la cartella</button><button id=gtu>Tutte le tabelle</button></div>
<p id=gm role=status></p>
<details><summary>A cosa serve e come si compila</summary><div id=gde></div><p>Si usa come un foglio di calcolo. Clic su una casella e scrivi; doppio clic o Invio per correggere quello che c'è. Canc svuota, Ctrl+C e Ctrl+V copiano e incollano anche da Excel, Ctrl+Z annulla. Per prendere più caselle trascina, oppure Maiusc e le frecce. Clic sul titolo di una colonna per ordinare.</p></details>
<div class="att gri"><label>Cerca <input type=text id=gc></label><span id=gq class=spi></span></div>
<div id=gf><b id=gfc></b> <span id=gfv translate=no></span><p id=gfh></p></div>
<div id=gg tabindex=0 role=group aria-label="Tabella"><table><thead id=gth></thead><tbody id=gt></tbody></table></div>
<dialog id=gcfd><h2>Confronto con <span id=gcfn translate=no></span></h2><p id=gcfq></p><p class=spi>La tua tabella resta com'è. Spunta solo quello che vuoi prendere dal CSV.</p><div class=largo><table id=gcft></table></div><div class=att><button class=p id=gcfok disabled>Prendi le righe spuntate</button><button id=gcfa>Spunta tutte</button><button id=gcfno>Chiudi</button></div></dialog>
<dialog id=gmod><h2 id=gmt translate=no></h2><div id=gmc></div><datalist id=gpot><option value="+"><option value="-"><option value="PE"><option value="L1"><option value="N"></datalist><p id=gme class=err role=status></p><div class=att><button class=p id=gmok>Fatto</button><button id=gmno>Lascia com'era</button></div></dialog></div>"""

CSS += """
#gg{max-height:78vh;overflow:auto;border:1px solid var(--b);border-radius:10px;background:var(--f);outline-offset:0}#gg table{width:max-content;min-width:100%;border-collapse:separate;border-spacing:0;font-size:.9rem}
#gg td,#gg th{padding:5px 8px;border-bottom:1px solid var(--b);border-right:1px solid var(--b);overflow-wrap:normal;vertical-align:middle}#gg td[data-k]{max-width:max(21rem,26vw);min-width:3.5rem;height:1.3rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;cursor:cell;user-select:none}
#gth{position:sticky;top:0;z-index:3}#gth th{background:var(--c2);color:var(--t);font-weight:600}#gth th[data-o]{cursor:pointer;white-space:nowrap}#gth i{font-style:normal;color:var(--v)}#gth input{min-width:3.5rem;padding:3px 7px;font-size:.85rem;font-weight:400}
#gg .gn_{position:sticky;left:0;z-index:1;background:var(--c1);color:var(--s);text-align:right;border-left:4px solid transparent;font-variant-numeric:tabular-nums}#gth .gn_{background:var(--c2)}
#gt td.gm_{background:color-mix(in srgb,#d08700 24%,var(--f))}.nomi button.gns,.nomi button.gns[aria-pressed=true]{background:color-mix(in srgb,#d08700 30%,var(--f));box-shadow:inset 0 0 0 1.5px #d08700}#gt td{scroll-margin:80px 12px 12px 60px}#gt td.gfi{color:var(--s);cursor:default}#gt td.ge{background:color-mix(in srgb,var(--e) 20%,var(--f))!important;box-shadow:inset 0 0 0 1.5px var(--e)}
#gt td.gse{background:color-mix(in srgb,var(--i) 20%,var(--f))!important}#gt td.gat{box-shadow:inset 0 0 0 2px var(--i)}#gt td.ged{padding:0;overflow:visible;position:relative}#gt td.ged>*{min-width:100%;padding:4px 7px;font:inherit;border-radius:0;position:relative;z-index:2}
.gaz{white-space:nowrap}.gaz button.m{padding:2px 9px;font-size:.8rem}.gri{align-items:center;gap:8px 18px}.gri #gc{width:14rem}.gri span{margin:0}
#gf{margin:10px 0 8px;padding:8px 12px;border-radius:10px;background:var(--c1);min-height:3.1rem;overflow-wrap:anywhere}#gf p{margin:3px 0 0;color:var(--s);font-size:.85rem}#gf p.err,#gme,#gm.err{color:var(--e)}
#gmod,#gcfd{border:0;border-radius:16px;padding:22px 26px;background:var(--f);color:var(--t);width:min(1050px,94vw);max-height:90vh}#gcfd{width:min(1400px,94vw)}#gmod::backdrop,#gcfd::backdrop{background:#0008}#gcfd h2{margin:0 0 4px}#gcfd td{vertical-align:middle}#gcfd td:first-child{width:2rem}#gcfd td:nth-child(2){white-space:nowrap}#gmc{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2.4fr);gap:18px;align-items:start}#gmod fieldset{display:block;margin:0 0 14px;min-width:0}#gmod legend{font-weight:650;padding:0}#gmod input{min-width:4rem}#gmod td{padding:3px 6px 3px 0;vertical-align:middle}#gmod td button,#gmod th,#gmod td:last-child{white-space:nowrap}#gmod td:last-child{width:1%}#gmod>.att,#gcfd>.att{position:sticky;bottom:-22px;margin:0 -26px -22px;padding:14px 26px;background:var(--f);border-top:1px solid var(--b)}
@media(max-width:800px){#gmc{grid-template-columns:1fr}}"""

CSS += """
.plc td{padding:3px 6px 3px 0;vertical-align:middle}.plc td:nth-child(2){white-space:nowrap;font-variant-numeric:tabular-nums;font-weight:600}.plc tr.nod td:not(:first-child){opacity:.4}.plc tr.ris td:nth-child(2){font-weight:400;color:var(--s)}
.plc th:nth-child(1){width:5.5rem}.plc th:nth-child(2){width:6rem}.plc th:nth-child(3){width:4.5rem}.plc th:nth-child(4){width:42%}.plc th:nth-child(4):last-child{width:auto}#pl_al label{margin-right:18px;white-space:nowrap}#vp h2 input{width:8rem;font-weight:400;font-size:1rem}#pl_e{margin:8px 0;padding:0 0 0 1.2rem}
@media print{#vp{display:none!important}}"""

HTML_PLC = """<div id=vp hidden>
<p class=spi>Aggiungi i moduli e compila ingressi e uscite, qui o in Excel; poi inserisci le pagine nello schema. I canali lasciati vuoti diventano RISERVA.</p>
""" + stile.esito("", "plc", "", "", id_="es_tp") + """
<div class="att azioni"><button class="i i-su" id=pl_xe>Esporta in Excel</button><button class="i i-giu" id=pl_xl>Importa da Excel</button><button class="p i i-giu" id=pl_ins>Inserisci nello schema</button><button id=pl_crea>Crea file a parte</button><label>Per <select id=pl_v><option value=1>QET 0.100 (stabile)</option><option value="">QET 0.200 o successivo</option></select></label></div>
<p id=pl_m role=status></p><ul id=pl_e class=errore></ul><details id=pl_x hidden><summary>Elenco delle modifiche importate</summary><div class=largo><table id=pl_xt></table></div></details>
<div class=att><label>Codice <input type=text id=pl_cod list=pl_lista style="width:15rem" placeholder="es. NX-ID5442"></label><datalist id=pl_lista></datalist><datalist id=pl_term></datalist><button class=m id=pl_agg>+ Aggiungi modulo</button><button class=m id=pl_pf aria-expanded=false aria-controls=pl_pp>★ Preferiti</button>
<button class=m id=pl_mo title="Scrive la morsettiera nei canali digitali senza terminazione, esclusi quelli con il componente">Compila le terminazioni vuote</button><button class=m id=pl_salva>Salva tabella</button><button class=m id=pl_apri>Apri tabella CSV</button><input type=file id=pl_file accept=".csv,.txt,.tsv" hidden><button class=m id=pl_scar>Scarica CSV</button></div>
<dialog id=pl_dd><h2>Moduli già disegnati a mano</h2><p>Questi moduli sono già in pagine fatte a mano:</p><ul id=pl_dl></ul>
<p class=spi>Se li inserisci lo stesso, le pagine a mano restano come sono: sposti nelle pagine nuove quello che ti serve, poi le cancelli tu in QElectroTech.</p><p id=pl_dn class=spi>Se li salti, nello schema vanno solo gli altri moduli.</p>
<div class=att><button class=p id=pl_ds>Inseriscili lo stesso</button><button id=pl_dv>Salta questi moduli</button><button id=pl_da>Annulla</button></div></dialog>
<div class=riq id=pl_pp hidden><h2>Moduli preferiti</h2><p class=spi>Sono gli stessi dell'archivio materiali e stanno in cima all'elenco dei codici. Per aggiungerne uno cercalo qui e premi la stella. Per toglierlo premila di nuovo.</p>
<div class=att><label>Cerca <input type=text id=pl_pc style="width:18rem" placeholder="descrizione o codice"></label><span class=spi id=pl_pn role=status></span></div><div class=largo style="max-height:50vh;overflow-y:auto"><table id=pl_pt style="width:100%"></table></div></div>
<div class=nomi id=pl_nomi role=group aria-label="Moduli PLC"></div><p class=spi id=pl_bt></p><div id=pl_t></div></div>"""

JS_PLC = r"""
(()=>{let S=D.plc.moduli,i=0,mod=false,xb=null,tc,giro=0;const K=D.plc.codici,BA=D.plc.basette,CO=D.plc.comuni,CA=[['des','Descrizione'],['campo','Componente'],['mors','Terminazione'],['com','Comune']],
 TI={DI:'Ingressi',DO:'Uscite',AI:'Ingressi analogici',AO:'Uscite analogiche',NET:'Porte di rete',ENC:'Segnali encoder',MOD:'Modulo senza canali'};
const dico=(t,e)=>{el('pl_m').textContent=t||'';el('pl_e').innerHTML=(e||[]).map(x=>'<li>'+esc(x)).join('')};
// S = modules, i = module shown, mod = unsaved changes, xb = Excel file last exported, giro = number of the last request
const pieno=c=>CA.some(([k])=>k!=='mors'&&c[k]),stile_=c=>(pieno(c)?'':'ris')+(c.dis==='no'?' nod':''),col=g=>/^[ANE]/.test(g.tipo)?CA.slice(0,1):CA;
// channel types of the module, also for codes ending with * in the data file
const voce=m=>K.find(k=>k.c===m.codice)||K.find(k=>k.c.endsWith('*')&&m.codice.startsWith(k.c.slice(0,-1))),tipi=m=>(voce(m)||{t:[]}).t,breve=m=>{const s=(voce(m)||{}).s;return s?`<b>${esc(_t(s))}</b> `:''};
const PF=()=>K.filter(k=>k.pref),stella=k=>`<button class=m data-pf="${esc(k.c)}" aria-pressed=${!!k.pref} title="${k.pref?'Togli dai preferiti':'Aggiungi ai preferiti'}" aria-label="${k.pref?'Togli dai preferiti':'Aggiungi ai preferiti'}">${k.pref?'★':'☆'}</button>`;
// list of the part numbers: favourites first
function lista(){el('pl_lista').innerHTML=[...PF(),...K.filter(k=>!k.pref)].map(k=>`<option value="${esc(k.c)}">${esc(_t(k.d)+' - '+k.c+(k.pref?' ('+_t('nei tuoi preferiti')+')':''))}</option>`).join('')}
// favourites panel: without a search only the favourites, otherwise every module with all the words written
function preferiti(){const w=el('pl_pc').value.toLowerCase().split(/\s+/).filter(Boolean),v=w.length?K.filter(k=>{const t=(k.d+' '+_t(k.d)+' '+k.c).toLowerCase();return w.every(x=>t.includes(x))}):PF();
 el('pl_pn').textContent=w.length?`Trovati: ${v.length}`:`Preferiti: ${v.length}`;
 el('pl_pt').innerHTML='<tr><th style="width:3rem"><th>Descrizione<th style="width:14rem">Codice<th style="width:12rem"></tr>'+v.map(k=>`<tr><td>${stella(k)}<td>${esc(_t(k.d))}<td>${esc(k.c)}<td>${k.c.endsWith('*')?'':`<button class=m data-agg="${esc(k.c)}">+ Aggiungi modulo</button>`}</tr>`).join('')}
async function segnala(c){const k=K.find(k=>k.c===c),r=await chiedi('plc_preferito',{codice:c,si:!k.pref});if(!r.ok)return dico('',[r.errore]);aggiornaP(r.preferiti);const b=q('[data-pf]',el('pl_pt')).find(b=>b.dataset.pf===c);if(b&&!el('pl_pp').hidden)b.focus()}
function aggiornaP(v){K.forEach(k=>k.pref=v.includes(k.c));lista();preferiti();q('[data-pf]',el('pl_t')).forEach(b=>b.outerHTML=stella(voce(S[i])))}
// back from the catalogue page: the favourites may have changed there
addEventListener('focus',async()=>{if(el('vp').hidden)return;const r=await chiedi('plc_preferiti',{});if(r.ok&&r.preferiti.join()!==K.filter(k=>k.pref).map(k=>k.c).sort().join())aggiornaP(r.preferiti)});
lista();preferiti();el('pl_term').innerHTML=[...new Set(Object.values(D.plc.strisce).filter(Boolean))].map(x=>`<option value="${esc(x)}">`).join('')+['RIMANDO','RELAY'].map(x=>`<option value="${_t(x)}">`).join('');
el('pl_pf').onclick=()=>{const p=el('pl_pp');p.hidden=!p.hidden;el('pl_pf').setAttribute('aria-expanded',!p.hidden);if(!p.hidden){preferiti();el('pl_pc').focus()}};
el('pl_pc').oninput=preferiti;
el('pl_pp').onclick=e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.pf)segnala(b.dataset.pf);else if(b.dataset.agg)aggiungi(b.dataset.agg)};
// buttons with the modules
function nomi(){el('pl_nomi').innerHTML=S.map((m,n)=>`<button class=m data-i=${n} aria-pressed=${n===i}>${esc(m.sigla||'senza sigla')} ${breve(m)}${esc(m.codice)} (${m.gruppi.reduce((a,g)=>a+g.canali.filter(pieno).length,0)}/${m.gruppi.reduce((a,g)=>a+g.canali.length,0)})</button>`).join('')}
// result box: how many modules and how many channels have a text
function riassunto(){const C=S.flatMap(m=>m.gruppi.flatMap(g=>g.canali)),n=C.filter(pieno).length;conto('tp',S.length);
 el('pl_bt').textContent=BA.map(([k])=>[k,S.filter(m=>m.bas===k).length]).filter(z=>z[1]).map(([k,z])=>_t('Basette')+` ${k}: ${z}`).join(' · ');
 if(S.length)esito('es_tp','v',S.length===1?'1 modulo PLC':`${S.length} moduli PLC`,`${n} canali compilati su ${C.length}: gli altri diventano RISERVA.`);else esito('es_tp','','Nessun modulo PLC nella tabella','Scrivi un codice qui sotto e premi "Aggiungi modulo", oppure apri una tabella.')}
// tables of the module shown, one per channel type
function mostra(){i=Math.max(0,Math.min(i,S.length-1));nomi();riassunto();const m=S[i];el('pl_ins').disabled=el('pl_crea').disabled=el('pl_salva').disabled=el('pl_scar').disabled=el('pl_xe').disabled=el('pl_xl').disabled=!m;
 if(!m){el('pl_t').innerHTML='';return}
 el('pl_t').innerHTML=`<div class=att><label>Sigla <input type=text id=pl_sig value="${esc(m.sigla)}" style="width:7rem"></label><span>${breve(m)}${esc(m.codice)}</span>${voce(m)?stella(voce(m)):''}${/^6ES713\d-6/.test(m.codice)?`<label>Basetta <select id=pl_bas><option value="">nessuna</option>${BA.map(([k,t])=>`<option value="${k}"${m.bas===k?' selected':''}>${k.slice(-4)} ${esc(_t(t))}</option>`).join('')}</select></label>`:''}${tipi(m).filter(t=>!m.gruppi.some(g=>g.tipo===t)).map(t=>`<button class=m data-piu=${t}>+ ${TI[t]}</button>`).join('')}<button class=m data-via=1>Togli modulo</button></div><div id=pl_al></div>`+
 m.gruppi.map((g,n)=>`<div class=riq>${g.tipo==='MOD'?`<h2>${TI.MOD}</h2><p class=spi>Niente da compilare: nelle pagine vanno la sigla, il codice e i pin di alimentazione, se ne ha.</p></div>`:g.tipo==='NET'||g.tipo==='ENC'?`<h2>${TI[g.tipo]}</h2>`:`<h2>${TI[g.tipo]}, dal primo indirizzo <input type=text data-p=${n} aria-label="Primo indirizzo, ${TI[g.tipo]}" value="${esc(g.partenza)}"></h2>`}${g.tipo==='MOD'?'':`<div class=largo><table class=plc><tr><th><label title="Disegna tutti o nessuno"><input type=checkbox data-tutti=${n}${g.canali.every(c=>c.dis!=='no')?' checked':''}> Disegna</label><th>Indirizzo<th>Pin${col(g).map(c=>c[0]==='mors'?`<th title="Nome della morsettiera, RIMANDO per la freccia verso un'altra pagina, RELAY per la bobina di un relè (solo uscite). Vuoto = nessun filo">${c[1]}`:'<th>'+c[1]).join('')}</tr>${g.canali.map((c,k)=>`<tr data-g=${n} data-k=${k} class="${stile_(c)}"><td><input type=checkbox data-dis=1 aria-label="Disegna ${esc(c.ad)}"${c.dis==='no'?'':' checked'}><td>${esc(c.ad)}<td>${esc(c.pin)}${col(g).map(([x,t])=>`<td><input type=text data-c=${x}${x==='mors'?' list=pl_term':''} aria-label="${t} ${esc(c.ad)}" value="${esc(c[x])}" placeholder="${x==='des'?_t('riserva'):x==='com'?esc(CO[g.tipo]||''):x==='campo'&&g.tipo==='DO'&&/^(relay|rel[eèé]'?)$/i.test((c.mors||'').trim())?'KA'+esc(c.ad.replace(/^%?Q?/,'')):''}">`).join('')}</tr>`).join('')}</table></div></div>`}`).join('');morsetti()}
// supply terminals of the module, each with its tick
function morsetti(){const v=(S[i]||{}).alim||[];if(el('pl_al'))el('pl_al').innerHTML=[['Alimentazioni del modulo da disegnare',0],['Comuni dei canali da disegnare',1]].map(([t,k])=>v.some(a=>!!a.comune==k)?`<div class=riq><h2>${t}</h2><p>${v.map((a,n)=>!!a.comune!=k?'':`<label><input type=checkbox data-al=${n}${a.dis==='no'?'':' checked'}> <b>${esc(a.pin)}</b>${a.nome!==a.pin?' '+esc(a.nome):''} (${esc(a.pot)})</label>`).join(' ')}</p></div>`:'').join('')}
async function chiedi(p,d){try{return await invia(p,d)}catch(e){return{ok:false,errore:'Il programma non risponde: riavvialo.'}}}
// addresses and errors come from the server; an answer older than the last request is ignored
async function controlla(){const n=++giro,r=await chiedi('plc_controlla',{m:S});if(n!==giro)return;if(!r.ok)return dico('',[r.errore]);
 if(r.moduli){r.moduli.forEach((m,a)=>{S[a].alim=m.alim});if(!el('pl_al').contains(document.activeElement))morsetti();r.moduli.forEach((m,a)=>m.gruppi.forEach((g,b)=>g.canali.forEach((c,k)=>S[a].gruppi[b].canali[k].ad=c.ad)));q('tr[data-k]',el('pl_t')).forEach(t=>{t.cells[1].textContent=S[i].gruppi[t.dataset.g].canali[t.dataset.k].ad})}
 dico(mod?'Modifiche da salvare.':'',r.errori)}
// check again 0.3 s after the last key
function tocca(){mod=true;giro++;clearTimeout(tc);tc=setTimeout(controlla,300)}
el('pl_nomi').onclick=e=>{const b=e.target.closest('button');if(b){i=+b.dataset.i;mostra()}};
// add a module
async function aggiungi(c){const r=await chiedi('plc_nuovo',{m:S,codice:c});if(!r.ok)return dico('',[r.errore]);S.push(r.modulo);i=S.length-1;el('pl_cod').value='';mostra();tocca()}
el('pl_agg').onclick=()=>{const c=el('pl_cod').value.trim();c?aggiungi(c):el('pl_cod').focus()};
// tables made before every channel had its terminal: only the empty cells, not the devices inside the panel
el('pl_mo').onclick=()=>{let n=0;S.forEach(m=>m.gruppi.forEach(g=>g.canali.forEach(c=>{const x=D.plc.strisce[g.tipo];if(x&&!c.mors&&!c.campo){c.mors=x;n++}})));if(n){mostra();tocca()}dico(`Terminazioni compilate: ${n}`)};
el('pl_cod').onkeydown=e=>{if(e.key==='Enter')el('pl_agg').click()};
// remove the module, or add another group of channels to it
el('pl_t').onclick=async e=>{const b=e.target.closest('button');if(!b)return;const m=S[i];if(b.dataset.pf)return segnala(b.dataset.pf);
 if(b.dataset.via){if(m.gruppi.some(g=>g.canali.some(pieno))&&!confirm('Tolgo '+(m.sigla||m.codice)+' con i canali compilati?'))return;S.splice(i,1);mostra();tocca()}
 else if(b.dataset.piu){const r=await chiedi('plc_nuovo',{m:S,codice:m.codice,sigla:m.sigla,tipi:[b.dataset.piu]});if(!r.ok)return dico('',[r.errore]);m.gruppi.push(...r.modulo.gruppi);mostra();tocca()}};
el('pl_t').oninput=e=>{const x=e.target,m=S[i],r=x.closest('tr');if(x.id==='pl_sig')m.sigla=x.value.trim();else if(x.id==='pl_bas'){m.bas=x.value;m.alim.forEach(a=>{if(a.pin==='L+'||a.pin==='M')a.dis=x.value===BA[1][0]?'no':''});morsetti()}
 else if(x.dataset.al)m.alim[x.dataset.al].dis=x.checked?'':'no';
 else if(x.dataset.tutti){m.gruppi[x.dataset.tutti].canali.forEach(c=>c.dis=x.checked?'':'no');q(`tr[data-g="${x.dataset.tutti}"]`,el('pl_t')).forEach(t=>{const c=m.gruppi[t.dataset.g].canali[t.dataset.k];q('[data-dis]',t)[0].checked=x.checked;t.className=stile_(c)})}else if(x.dataset.p)m.gruppi[x.dataset.p].partenza=x.value.trim();
 else{const c=m.gruppi[r.dataset.g].canali[r.dataset.k];if(x.dataset.dis){c.dis=x.checked?'':'no';q('[data-tutti]',r.closest('table'))[0].checked=m.gruppi[r.dataset.g].canali.every(c=>c.dis!=='no')}else c[x.dataset.c]=x.value;r.className=stile_(c)}nomi();riassunto();tocca()};
// Enter goes down one row, Shift+Enter up
el('pl_t').onkeydown=e=>{const r=e.target.closest('tr');if(e.key!=='Enter'||!r||!e.target.dataset.c)return;const n=e.shiftKey?r.previousElementSibling:r.nextElementSibling,z=n&&q(`[data-c=${e.target.dataset.c}]`,n)[0];if(z)z.focus()};
// paste a block of cells copied from Excel or LibreOffice
el('pl_t').addEventListener('paste',e=>{const r=e.target.closest('tr'),t=e.clipboardData.getData('text').replace(/\r/g,'').replace(/\n$/,'');if(!r||!e.target.dataset.c||!/[\n\t]/.test(t))return;e.preventDefault();
 const g=S[i].gruppi[r.dataset.g],C=col(g).map(c=>c[0]),da=C.indexOf(e.target.dataset.c),k=+r.dataset.k,R=t.split('\n');
 R.forEach((l,a)=>l.split('\t').forEach((v,b)=>{if(g.canali[k+a]&&C[da+b])g.canali[k+a][C[da+b]]=v.trim()}));mostra();tocca();if(k+R.length>g.canali.length)alert(`Incollate ${g.canali.length-k} righe su ${R.length}: il modulo non ha altri canali.`)});
el('pl_apri').onclick=()=>{if(!mod||confirm('Hai modifiche non salvate nella tabella PLC. Le perdi?'))el('pl_file').click()};
// open a CSV table saved earlier
el('pl_file').onchange=async e=>{const f=e.target.files[0];e.target.value='';if(!f)return;const b=await f.arrayBuffer();let t;try{t=new TextDecoder('utf-8',{fatal:true}).decode(b)}catch(_){t=new TextDecoder('windows-1252').decode(b)}
 const r=await chiedi('plc_leggi',{testo:t});if(!r.ok)return dico('Tabella non caricata: '+f.name,r.errore.split('\n'));S=r.moduli;i=0;mostra();mod=true;dico('Caricata '+f.name+'. Modifiche da salvare.')};
// save, create the pages, insert them in the diagram: same request, different action
const manda=async(p,d)=>{clearTimeout(tc);giro++;const r=await chiedi(p,{m:S,base:xb,stabile:!!el('pl_v').value,...d});if(r.disegnati)return r;if(r.ok){if(p!=='plc_testo')mod=false;dico(r.messaggio,r.avvisi)}else dico('Non ho scritto nulla.',r.errore.split('\n'));return r};
el('pl_salva').onclick=()=>manda('plc_salva');el('pl_crea').onclick=()=>manda('plc_crea');
el('pl_ins').onclick=async()=>{const b=el('pl_ins');b.disabled=true;dico('Aggiorno lo schema e lo controllo...');let r=await manda('plc_inserisci');
 if(r.disegnati){const d=await disegnati(r);if(d===null){b.disabled=!S.length;return dico('Non ho scritto nulla.')}dico('Aggiorno lo schema e lo controllo...');r=await manda('plc_inserisci',{doppi:d})}
 b.disabled=!S.length;if(r.ok)rifatto(r)};
// modules already drawn by hand: true = insert them all the same, false = leave them out, null = do nothing
function disegnati(r){return new Promise(fatto=>{const d=el('pl_dd');let v=null;el('pl_dl').innerHTML=r.disegnati.map(t=>`<li>${esc(_t(t))}</li>`).join('');el('pl_dv').hidden=el('pl_dn').hidden=!r.altri;
 el('pl_ds').onclick=()=>{v=true;d.close()};el('pl_dv').onclick=()=>{v=false;d.close()};el('pl_da').onclick=()=>d.close();d.onclose=()=>fatto(v);d.showModal()})}
el('pl_scar').onclick=async()=>{const r=await manda('plc_testo');if(r.ok)scarica('\ufeff'+r.testo,'tabella_io.csv','text/csv')};
// Excel: export, then import again with a preview of what changes
el('pl_xe').onclick=async()=>{clearTimeout(tc);giro++;el('pl_x').hidden=true;let r=await chiedi('plc_excel',{m:S,base:xb});if(r.chiedi){if(!confirm(r.chiedi))return;r=await chiedi('plc_excel',{m:S,base:xb,forza:true})}
 if(r.ok){mod=false;xb=null;dico(r.messaggio)}else dico('Tabella non esportata.',r.errore.split('\n'))};
el('pl_xl').onclick=async()=>{clearTimeout(tc);giro++;el('pl_x').hidden=true;dico('Leggo...');const r=await chiedi('plc_excel_leggi',{m:S,base:xb});if(!r.ok)return dico('Non ho cambiato nulla. Correggi questi punti nella tabella e importala di nuovo:',r.errore.split('\n'));
 xb=r.base;S=r.moduli;mostra();if(r.quanti){mod=true;el('pl_x').hidden=false;el('pl_xt').innerHTML='<tr><th>Canale<th>Cosa cambia</tr>'+r.righe.map(x=>`<tr><td>${esc(x.dove)}<td>${esc(x.cosa)}</tr>`).join('')}
 dico((r.quanti?`Modifiche importate: ${r.quanti}. Sono già nei canali qui sotto: ora premi "Inserisci nello schema" oppure "Salva tabella".`:'Nessuna modifica trovata: hai salvato la tabella in Excel?')+` (${r.file}, salvata alle ${r.ora})`,r.avvisi)};
addEventListener('beforeunload',e=>{if(mod)e.preventDefault()});mostra();if(D.plc.errore)dico('Tabella non caricata: '+D.plc.file,D.plc.errore.split('\n'))})();
"""

CSS += """
.par{background:var(--c1);border-radius:14px;padding:4px 16px 8px;margin:12px 0}.par input{width:12rem}
#msg{white-space:pre-line}#mor{max-height:55vh;overflow-y:auto}@media print{#vm .esito,#vm h2,#vm details{display:none}#mor{max-height:none;overflow:visible}}
@media print{#vb{display:none!important}}"""

HTML_BLOCCO = """<div id=vb hidden>
<p class=spi>Cambia i parametri dello schema: uno per uno in Excel, oppure lo stesso valore su molti elementi qui sotto. In Excel si scrive nelle colonne con il titolo blu.</p>
""" + stile.esito("", "schema", "", "", id_="es_tb") + """
<div class="att azioni"><button class="i i-su" id=x_esp>Esporta in Excel</button><button class="i i-giu" id=x_leg>Importa da Excel</button></div>
<div class=att><p id=x_m role=status></p><button class="p i i-ok" id=x_ok hidden>Applica allo schema</button></div><ul id=x_e class=attenzione></ul><div class=largo><table id=x_t></table></div>
<h2 class=tit>Lo stesso valore su molti elementi</h2>
<p>Una riga = una modifica. Simboli, morsetti e percorso dei fili restano dove sono.</p>
<div class=att><button class="p i i-ok" id=b_ok disabled>Applica</button><button id=b_piu>+ Altra modifica</button></div><p id=b_m role=status></p>
<div id=bt></div><ul id=b_e class=attenzione></ul>
<div class=largo><table id=b_t></table></div>
<h2 class=tit>Numeri dei fili</h2>
<p>Un comando solo: nasconde i numeri doppi, rimette visibili quelli che mancano e li scrive accanto al loro filo, vicino a frecce di rimando e morsetti. Prima vedi l'elenco, poi applichi. Fili, simboli e numeri non cambiano.</p>
<div class=att><label>Pagine <input type=text id=n_p placeholder="tutte, es. 3, 5-8"></label><label>Numeri dei fili <input type=text id=n_n placeholder="tutti, es. L1, 24*"></label><label>Fili verticali <select id=n_lv><option value=sinistra>a sinistra<option value=destra>a destra</select></label><label>Fili orizzontali <select id=n_lo><option value=sopra>sopra<option value=sotto>sotto</select></label></div><div class=att><button id=n_v>Controlla i numeri</button><button class="p i i-ok" id=n_ok hidden>Metti in ordine</button></div><p id=n_m role=status></p><ul id=n_e class=attenzione></ul>
<div class=largo><table id=n_t></table></div>
<details><summary>Quali numeri restano visibili</summary><p>Accanto a ogni freccia di rimando. Sui due lati di un morsetto; se il numero cambia tra ingresso e uscita restano tutti. Nelle file di morsetti ponticellati con lo stesso numero: su ogni morsetto dal lato libero, e una volta sola sul lato in comune. Negli altri casi uno solo, sul filo più lungo. Per rimostrarne uno: in QElectroTech doppio clic sul filo e spunta "Testo visibile". Il programma lo ricorda e non lo nasconde più.</p><p>Se cancelli il filo che mostrava il numero, il programma lo rimette visibile su un altro filo collegato. Un numero che nascondi tu dopo che è stato rimesso resta nascosto.</p></details>
<details><summary>Dove vengono scritti</summary><p>Accanto al filo, vicino al morsetto o alla freccia, sempre alla stessa distanza. Chi è già al suo posto non si muove. Fili, simboli e numeri non cambiano. Nelle pagine PLC create dal programma, se non le hai ritoccate, i numeri sono già in ordine e non si spostano. Se un numero ti piaceva dov'era, spostalo a mano in QElectroTech: finché è accanto al suo filo il programma lo lascia lì.</p><p>Con "Fili verticali" e "Fili orizzontali" scegli da che parte del filo stanno i numeri. Un numero cambia parte solo se non finisce su una sigla, su una scritta o su un altro filo.</p><p>All'apertura è scelto il lato impostato nel progetto. Se lo cambi e lasci "Pagine" vuoto, cambia anche nel progetto.</p></details>
<details><summary>Cosa non si può cambiare da qui</summary><p>I numeri di pagina e linea che QET scrive da solo sotto contatti e bobine: hanno una grandezza fissa dentro QET. Le scritte che fanno parte del disegno del simbolo (es. 1/L1 su certi contatti): si cambiano nell'editor dei simboli. Il programma non controlla se i testi ingranditi si toccano tra loro: guarda lo schema in QET.</p></details></div>"""

JS_BLOCCO = r"""
(()=>{const G=D.testi.par,O=D.testi.ora,B=el('bt');let tc,giro=0;
const AIUTO={pt:'6 = tutti a 6 punti; +1 o -1; +20% o -10%',dx:'pixel: 10 = un passo di griglia, col meno a sinistra',dy:'pixel: 10 = un passo di griglia, col meno in alto',font:'es. Liberation Sans',color:'es. rosso, blu, #ff0000',text_color:'es. rosso, blu, #ff0000',condsize:'1 = normale',displaytext:'sì oppure no',date:'giorno/mese/anno, oppure oggi',conductor_section:'es. 1,5'};
// G = kinds of element and their parameters, O = values in use now, B = container of the rules
const opz=(v,t)=>`<option value="${esc(v)}">${esc(t)}</option>`;
// one rule: what, which parameter, new value, and optional filters
function riga(){const r=document.createElement('div');r.className='par';r.innerHTML=`<div class=att><label>Cosa <select data-k=tipo>${opz('','scegli...')}${Object.entries(G).map(([k,g])=>opz(k,g[0])).join('')}</select></label><label>Parametro <select data-k=par disabled></select></label><label>Nuovo valore <input type=text data-k=val list=b_col disabled></label><button class=m data-via=1>Togli</button></div><p data-n></p>
<details><summary>Solo su alcuni</summary><div class=att><label>Pagine <input type=text data-k=pagine placeholder="tutte, es. 3, 5-8"></label><label data-f=sigle><span>Sigle</span> <input type=text data-k=sigle></label><label data-f=simbolo>Simbolo <input type=text data-k=simbolo placeholder="tutti, es. fusibile"></label><label data-f=ora>Dove adesso è <input type=text data-k=ora placeholder="qualsiasi valore"></label></div></details>`;B.append(r)}
const c=(r,k)=>q(`[data-k=${k}]`,r)[0];
// list of the parameters and filters that make sense for the chosen kind
function parametri(r){const t=c(r,'tipo').value,p=c(r,'par');p.innerHTML=t?Object.entries(G[t][1]).map(([k,n])=>opz(k,n)).join(''):'';p.disabled=c(r,'val').disabled=!t;
 const f=(k,si)=>{const x=q(`[data-f=${k}]`,r)[0];x.hidden=!si;if(!si)c(r,k).value=''};const filo=t==='fili';f('sigle',!['liberi','pagine'].includes(t));f('simbolo',!['liberi','pagine','fili'].includes(t));
 q('[data-f=sigle] span',r)[0].textContent=filo?'Numeri dei fili':'Sigle';c(r,'sigle').placeholder=filo?'tutti, es. L1, 24*':'tutte, es. KM, FU3';aiuto(r)}
// hint under the value: how to write it and which values are used now
function aiuto(r){const t=c(r,'tipo').value,p=c(r,'par').value,v=t&&O[t][p];c(r,'val').placeholder='';c(r,'val').setAttribute('list',/color$/.test(p)&&p!=='conductor_color'?'b_col':'');
 q('[data-n]',r)[0].textContent=!t?'':[AIUTO[p]||(p?'Scrivi "vuoto" per cancellare':''),v&&v.length?'Adesso: '+v.map(([x,n])=>`${x} (${n})`).join(', '):v?'Adesso: nessuno':''].filter(Boolean).join('. ')}
// the complete rules, as they are sent to the server
const regole=()=>[...B.children].map(r=>Object.fromEntries(q('[data-k]',r).map(i=>[i.dataset.k,i.value.trim()]))).filter(x=>x.tipo&&x.val);
const dico=(t,e)=>{el('b_m').textContent=t||'';el('b_e').innerHTML=(e||[]).map(x=>'<li>'+esc(x)).join('')};
async function chiedi(p){try{return await invia(p,{r:regole()})}catch(e){return{ok:false,errore:'Il programma non risponde: riavvialo.'}}}
// preview: nothing is written until "Apply" is pressed
async function prova(){const n=++giro;el('b_ok').disabled=true;if(!regole().length){dico('');el('b_t').innerHTML='';return}
 const r=await chiedi('blocco_prova');if(n!==giro)return;if(!r.ok){dico('',[r.errore]);el('b_t').innerHTML='';return}
 el('b_ok').disabled=!r.quanti;dico(r.quanti?`Modifiche: ${r.quanti}.`+(r.quanti>r.righe.length?` Qui sotto le prime ${r.righe.length}.`:' Controllale qui sotto.'):'',r.avvisi);
 el('b_t').innerHTML=r.quanti?'<tr><th>Dove<th>Tipo<th>Elemento<th>Cosa cambia</tr>'+r.righe.map(x=>`<tr><td>${esc(x.dove)}<td>${esc(x.nome)}<td>${esc(x.testo.slice(0,80))}<td>${esc(x.cosa)}</tr>`).join(''):''}
const tocca=()=>{giro++;el('b_ok').disabled=true;clearTimeout(tc);tc=setTimeout(prova,300)};
B.addEventListener('input',e=>{const r=e.target.closest('.par'),k=e.target.dataset.k;if(k==='tipo')parametri(r);else if(k==='par')aiuto(r);tocca()});
B.onclick=e=>{if(e.target.dataset.via){e.target.closest('.par').remove();if(!B.children.length)riga();tocca()}};
el('b_piu').onclick=riga;
// ---- Excel table
// Excel table: export, read back with a preview, write
let letto='';const xd=(t,e)=>{el('x_m').textContent=t||'';el('x_e').innerHTML=(e||[]).map(x=>'<li>'+esc(x)).join('')},xt=v=>{el('x_t').innerHTML=v&&v.length?'<tr><th>Dove<th>Foglio<th>Elemento<th>Cosa cambia</tr>'+v.map(x=>`<tr><td>${esc(x.dove)}<td>${esc(x.nome)}<td>${esc(x.testo)}<td>${esc(x.cosa)}</tr>`).join(''):''};
const xc=async(p,d)=>{try{return await invia(p,d)}catch(e){return{ok:false,errore:'Il programma non risponde: riavvialo.'}}};
el('x_esp').onclick=async()=>{el('x_ok').hidden=true;xt();let r=await xc('excel_esporta',{});if(r.chiedi){if(!confirm(r.chiedi))return;r=await xc('excel_esporta',{forza:true})}xd(r.ok?r.messaggio:'',r.ok?[]:[r.errore])};
el('x_leg').onclick=async()=>{el('x_ok').hidden=true;xd('Leggo...');const r=await xc('excel_leggi',{});if(!r.ok){xt();return xd('Niente da applicare finché non correggi questi punti nella tabella:',r.errore.split('\n'))}
 letto=r.letto;xt(r.righe);el('x_ok').hidden=!r.quanti;xd((r.quanti?`Modifiche: ${r.quanti}.`+(r.quanti>r.righe.length?` Qui sotto le prime ${r.righe.length}.`:''):'Nessuna modifica trovata: hai salvato la tabella?')+` (${r.file}, salvata alle ${r.ora})`,r.avvisi)};
el('x_ok').onclick=async()=>{el('x_ok').hidden=true;xd('Aggiorno lo schema...');const r=await xc('excel_scrivi',{letto});if(r.ok)rifatto({messaggio:r.messaggio});else xd('Non ho scritto nulla.',r.errore.split('\n'))};
// wire numbers: preview, then everything in one go
const nd=(t,e)=>{el('n_m').textContent=t||'';el('n_e').innerHTML=(e||[]).map(x=>'<li>'+esc(x)).join('')},nx=()=>({pagine:el('n_p').value,numeri:el('n_n').value,verticali:el('n_lv').value,orizzontali:el('n_lo').value}),nv=()=>{el('n_ok').hidden=true;el('n_t').innerHTML='';nd('')};
el('n_p').oninput=el('n_n').oninput=el('n_lv').onchange=el('n_lo').onchange=nv;
el('n_v').onclick=async()=>{nv();const r=await xc('numeri_prova',nx());if(!r.ok)return nd('',[r.errore]);const n=r.gruppi;el('n_ok').hidden=!(n||r.fili||r.nuovi);
 nd(n?`Da nascondere: ${r.nascosti}. Da rimettere visibili: ${r.mostrati}. Da spostare: ${r.spostati}.`+(n>r.righe.length?` Qui sotto le prime ${r.righe.length}.`:''):'I numeri dei fili sono in ordine.',
  [...r.avvisi,...(r.fili?[`Fili a cui cambia il lato del numero: ${r.fili}.`]:[]),...(r.nuovi?['Il lato vale anche per i fili che disegnerai in queste pagine.']:[]),...(r.restano?[`Numeri che restano dall'altra parte, perché non c'è posto: ${r.restano}.`]:[]),
  ...(r.tenuti?[`Lasciati visibili perché li hai rimostrati tu: ${r.tenuti}.`]:[]),...(r.tolti?[`Lasciati nascosti perché li hai nascosti tu: ${r.tolti}.`]:[])]);
 if(n)el('n_t').innerHTML='<tr><th>Pagina<th>Filo<th>Da nascondere<th>Da rimettere<th>Da spostare<th>Restano vicino a</tr>'+r.righe.map(x=>`<tr><td>${esc(x.pagina)}<td>${esc(x.numero)}<td>${x.nascondi||''}<td>${x.mostra||''}<td>${x.sposta||''}<td>${esc(x.vicino)}</tr>`).join('')};
el('n_ok').onclick=async()=>{el('n_ok').hidden=true;nd('Aggiorno lo schema...');const r=await xc('numeri_scrivi',nx());if(r.ok)rifatto({messaggio:r.messaggio,avvisi:r.avvisi});else nd('Non ho scritto nulla.',[r.errore])};
el('b_ok').onclick=async()=>{clearTimeout(tc);giro++;const b=el('b_ok');b.disabled=true;dico('Aggiorno lo schema...');const r=await chiedi('blocco_scrivi');if(r.ok)rifatto(r);else{dico('Non ho scritto nulla.',[r.errore]);b.disabled=false}};
B.insertAdjacentHTML('afterend','<datalist id=b_col>'+D.testi.colori.map(x=>`<option value=${x}>`).join('')+'</datalist>');riga()})();
"""

JS_DATI = r"""
// ---- Data tab: the tables as a spreadsheet. A row is {v: values, s: values already saved, or null if the row is new}
const GD=D.dati;let gi=Object.keys(GD)[0],gx=false,GR=[],gv=[],gs_={r:0,c:0,r2:0,c2:0},gst=[],gpiu=false,gord=null,gflt={},gerr=new Map(),gtm=0,gmod=null;
const gmsg=(t,e)=>{el('gm').textContent=t;el('gm').className=e?'err':''},gG=()=>GD[gi],gcop=()=>GR.map(x=>({v:{...x.v},s:x.s}));
const grighe=r=>r.map(v=>({v:{...v},s:v}));
const gpos=()=>{const s=gs_;return{r1:Math.min(s.r,s.r2),r2:Math.max(s.r,s.r2),c1:Math.min(s.c,s.c2),c2:Math.max(s.c,s.c2)}};
const gfissa=c=>gG().fisse.includes(gG().colonne[c]);
const gcella=(r,c)=>el('gt').querySelector(`td[data-r="${r}"][data-k="${c}"]`);
// changes not saved yet stay here while another table is open: {name: {GR, gst, gpiu, altro}}. They also survive when the page is loaded again
const GS=new Map(),gtieni=()=>{gx?GS.set(gi,{GR,gst,gpiu}):GS.delete(gi)},gaperte=()=>gx||[...GS.keys()].some(k=>k!==gi);
try{for(const[k,r,b]of JSON.parse(sessionStorage.gsosp||'[]'))if(GD[k])GS.set(k,{GR:r,gst:[grighe(GD[k].righe)],gpiu:false,altro:b!==JSON.stringify(GD[k].righe)})}catch(_){}
addEventListener('pagehide',()=>{gtieni();try{sessionStorage.gsosp=JSON.stringify([...GS].map(([k,x])=>[k,x.GR,JSON.stringify(GD[k].righe)]))}catch(_){}});
// open a table
function gtab(){const g=gG(),z=GS.get(gi);clearTimeout(gtm);gx=!!z;GR=z?z.GR:grighe(g.righe);gst=z?z.gst:[];gpiu=z?z.gpiu:false;gord=null;gflt={};gerr=new Map();gs_={r:0,c:0,r2:0,c2:0};
 el('gn').innerHTML=Object.keys(GD).map(k=>`<button class="m${GS.has(k)?' gns':''}" data-k="${k}" aria-pressed=${k===gi}>${esc(GD[k].titolo)}${GS.has(k)?' *':''}</button>`).join('');
 el('gde').innerHTML=g.spiega.testo.slice(0,1).map(x=>`<p>${esc(x)}</p>`).join('')+'<dl>'+g.colonne.filter(c=>g.spiega.colonne[c]).map(c=>`<dt>${esc(c)}<dd>${esc(g.spiega.colonne[c])}`).join('')+'</dl>'+g.spiega.testo.slice(1).map(x=>`<p>${esc(x)}</p>`).join('');
 el('gp').hidden=el('gd').hidden=g.fisse.length>0;el('gr').disabled=!g.mio;el('gw').innerHTML='<option value="">Versioni precedenti</option>'+g.versioni.map(v=>`<option value="${esc(v.file)}">${esc(v.quando)}</option>`).join('');el('gw').disabled=!g.versioni.length;
 gmsg('');el('gc').value='';
 el('gth').innerHTML='<tr><th class=gn_>'+g.colonne.map((c,i)=>`<th data-o=${i} title="${esc(g.spiega.colonne[c]||'')}" tabindex=0>${esc(c)}<i></i>`).join('')+'<th></tr><tr class=gfl><th class=gn_>'+g.colonne.map((c,i)=>`<th><input type=text size=5 data-f=${i} placeholder="${esc(_t('filtra'))}" aria-label="Filtra ${esc(c)}">`).join('')+'<th></tr>';
 gdis();if(z){gcontr();if(z.altro)gmsg('Questa tabella è stata salvata in un\'altra pagina dopo le tue modifiche: controllale prima di salvare.',1)}}
// rows to show: search, filters, order
function gvista(){const g=gG(),t=el('gc').value.toLowerCase(),f=Object.entries(gflt).filter(x=>x[1]);
 gv=GR.map((_,i)=>i).filter(i=>{const x=GR[i];return(!t||Object.values(x.v).join(' ').toLowerCase().includes(t))&&f.every(([c,w])=>(x.v[g.colonne[c]]||'').toLowerCase().includes(w.toLowerCase()))});
 if(gord){const c=g.colonne[gord.c],cf=(a,b)=>String(a).localeCompare(String(b),'it',{numeric:true,sensitivity:'base'});gv.sort((a,b)=>gord.v*cf(GR[a].v[c]||'',GR[b].v[c]||'')||a-b)}}
const griga=(i,r)=>{const g=gG(),x=GR[i],e=gerr.get(i)||{};
 return `<tr><td class=gn_>${i+1}`+g.colonne.map((c,k)=>{const w=x.v[c]||'',m=e[c]||'',d=!x.s||(x.s[c]||'')!==w;
  return `<td data-r=${r} data-k=${k} translate=no class="${e[c]?'ge':d?'gm_':''}${gfissa(k)?' gfi':''}"${m?` title="${esc(m)}"`:''}>${esc(w)}`}).join('')+
  `<td class=gaz>${gi==='moduli_plc'?'<button class="m gsch">Scheda</button>':''}${g.fisse.length?'':'<button class="m gel" aria-label="Elimina riga">×</button>'}`};
function gdis(){gvista();el('gt').innerHTML=gv.map((i,r)=>griga(i,r)).join('');
 el('gq').textContent='Righe: '+(gv.length<GR.length?`${gv.length} su ${GR.length}`:GR.length);
 {const b=el('gn').querySelector('[aria-pressed=true]'),t=gG().titolo;b.textContent=t+(gx?' *':'');b.classList.toggle('gns',gx);esito('es_tg',gx?'a':'v',t+(gx?' *':''),gx?'Modifiche non salvate: le caselle cambiate sono colorate.':'Tutto salvato.')}
 el('gu').disabled=!gst.length;el('gs').disabled=!gx||gerr.size>0;q('#gth th[data-o]').forEach(h=>h.lastElementChild.textContent=gord&&gord.c==h.dataset.o?(gord.v>0?' ▲':' ▼'):'');gsel()}
// selection
function gsel(vai){const p=gpos();q('#gt .gse').forEach(x=>x.classList.remove('gse'));q('#gt .gat').forEach(x=>x.classList.remove('gat'));
 for(let r=p.r1;r<=Math.min(p.r2,gv.length-1);r++)for(let c=p.c1;c<=p.c2;c++)gcella(r,c)?.classList.add('gse');
 const a=gcella(gs_.r,gs_.c),g=gG(),c=g.colonne[gs_.c],x=GR[gv[gs_.r]];if(a){a.classList.add('gat');if(vai){const z=gcella(gs_.r2,gs_.c2)||a;z.scrollIntoView({block:'nearest',inline:'nearest'})}}
 el('gfc').textContent=c||'';el('gfv').textContent=x?x.v[c]||'':'';const e=x&&gerr.get(gv[gs_.r]);el('gfh').textContent=e&&e[c]||g.spiega.colonne[c]||'';el('gfh').className=e&&e[c]?'err':''}
function gva(r,c,est){r=Math.max(0,Math.min(gv.length-1,r));c=Math.max(0,Math.min(gG().colonne.length-1,c));if(est){gs_.r2=r;gs_.c2=c}else gs_={r,c,r2:r,c2:c};gsel(true)}
// every change goes through here: it can be undone
function gfa(f,msg){const prima=gcop();if(f()===false)return;gst.push(prima);if(gst.length>100){gst.shift();gpiu=true}gx=true;gdopo(msg)}
function gdopo(msg){gerr=new Map();gdis();gmsg(msg||'Modifiche da salvare.');clearTimeout(gtm);gtm=setTimeout(gcontr,350)}
async function gcontr(){const n=gi,r=await invia('controlla_dati',{nome:n,righe:GR.map(x=>x.v)});if(!r.ok||n!==gi)return;gerr=new Map();r.errori.forEach(([i,c,t])=>{const e=gerr.get(i)||{};e[c]=e[c]||t;gerr.set(i,e)});if(el('gt').querySelector('.ged'))return;gdis();if(r.errori.length)gmsg('Da correggere prima di salvare: '+r.errori[0][2],1);else if(el('gm').className)gmsg(gx?'Modifiche da salvare.':'')}
const gscr=(r,c,w)=>{const g=gG(),k=g.colonne[c];if(r>=gv.length||c>=g.colonne.length||gfissa(c))return;w=String(w).replace(/\s+/g,' ').trim();const o=g.scelte[k];if(o){const z=o.find(x=>x.toLowerCase()===w.toLowerCase());if(z)w=z}GR[gv[r]].v[k]=w};
const gvuota=()=>Object.fromEntries(gG().colonne.map(c=>[c,gG().scelte[c]?gG().scelte[c][0]:'']));
// writing in a cell
function gedit(testo){const{r,c}=gs_,td=gcella(r,c),g=gG(),k=g.colonne[c];if(!td||gfissa(c)||td.classList.contains('ged'))return;const x=GR[gv[r]],o=g.scelte[k],w=x.v[k]||'';td.classList.add('ged');
 td.innerHTML=o?`<select>${(o.includes(w)?o:[w,...o]).map(v=>`<option${v===w?' selected':''}>${esc(v)}</option>`).join('')}</select>`:'<input type=text>';const i=td.firstElementChild;if(!o){i.value=testo??w;i.style.width=Math.max(td.offsetWidth,Math.min(700,i.value.length*8+40))+'px'}i.setAttribute('aria-label',k);i.focus();let fine=false;
 const chiudi=(salva,dr,dc)=>{if(fine)return;fine=true;const v=i.value;td.classList.remove('ged');if(salva&&v!==w)gfa(()=>gscr(r,c,v));else gdis();if(dr||dc)gva(r+dr,c+dc);el('gg').focus({preventScroll:true})};
 i.onkeydown=e=>{e.stopPropagation();if(e.key==='Enter'){e.preventDefault();chiudi(true,e.shiftKey?-1:1,0)}else if(e.key==='Tab'){e.preventDefault();chiudi(true,0,e.shiftKey?-1:1)}else if(e.key==='Escape'){e.preventDefault();chiudi(false,0,0)}};
 if(o)i.onchange=()=>chiudi(true,0,0);i.onblur=()=>{if(document.hasFocus())chiudi(true,0,0)};i.onpaste=i.oncopy=i.oncut=e=>e.stopPropagation()}
const gblocco=()=>{const p=gpos(),r=[];for(let a=p.r1;a<=p.r2&&a<gv.length;a++)r.push(gG().colonne.slice(p.c1,p.c2+1).map(c=>GR[gv[a]].v[c]||'').join('\t'));return r.join('\n')};
const gcanc=()=>gfa(()=>{const p=gpos();for(let r=p.r1;r<=p.r2;r++)for(let c=p.c1;c<=p.c2;c++)if(!gG().scelte[gG().colonne[c]])gscr(r,c,'')});
el('gg').onkeydown=e=>{if(e.target!==el('gg'))return;const s=gs_,k=e.key,m=e.ctrlKey||e.metaKey,su=e.shiftKey,a=su?[s.r2,s.c2]:[s.r,s.c];
 const go=(r,c)=>{e.preventDefault();gva(r,c,su)};
 if(m&&k.toLowerCase()==='z'){e.preventDefault();return el('gu').click()}if(m&&k.toLowerCase()==='a'){e.preventDefault();gs_={r:0,c:0,r2:gv.length-1,c2:gG().colonne.length-1};return gsel()}if(m&&k.toLowerCase()==='s'){e.preventDefault();return el('gs').disabled||el('gs').click()}
 if(k==='ArrowDown')return go(m?gv.length-1:a[0]+1,a[1]);if(k==='ArrowUp')return go(m?0:a[0]-1,a[1]);if(k==='ArrowRight')return go(a[0],a[1]+1);if(k==='ArrowLeft')return go(a[0],a[1]-1);if(k==='PageDown')return go(a[0]+15,a[1]);if(k==='PageUp')return go(a[0]-15,a[1]);if(k==='Home')return go(a[0],0);if(k==='End')return go(a[0],99);
 if(m||e.altKey)return;if(k==='Tab'){const f=su?s.c>0:s.c<gG().colonne.length-1;if(!f)return;e.preventDefault();return gva(s.r,s.c+(su?-1:1))}
 if(k==='Enter'||k==='F2'){e.preventDefault();return gedit()}if(k==='Delete'||k==='Backspace'){e.preventDefault();return gcanc()}
 if(k.length===1){e.preventDefault();gedit(k)}};
el('gg').oncopy=e=>{if(e.target.closest('input'))return;e.preventDefault();e.clipboardData.setData('text/plain',gblocco());gmsg('Copiato: si può incollare anche in Excel.')};
el('gg').oncut=e=>{if(e.target.closest('input'))return;e.preventDefault();e.clipboardData.setData('text/plain',gblocco());gcanc()};
el('gg').onpaste=e=>{if(e.target.closest('input'))return;e.preventDefault();const t=e.clipboardData.getData('text').replace(/\r/g,'').replace(/\n$/,'');const b=t.split('\n').map(x=>x.split('\t')),p=gpos(),g=gG();
 gfa(()=>{const uno=b.length===1&&b[0].length===1;if(uno){for(let r=p.r1;r<=p.r2;r++)for(let c=p.c1;c<=p.c2;c++)gscr(r,c,b[0][0]);return}
  b.forEach((riga,n)=>{const r=p.r1+n;if(r>=gv.length){if(g.fisse.length)return;GR.push({v:gvuota(),s:null});gv.push(GR.length-1)}riga.forEach((w,k)=>gscr(r,p.c1+k,w))});gs_={r:p.r1,c:p.c1,r2:p.r1+b.length-1,c2:Math.min(g.colonne.length-1,p.c1+Math.max(...b.map(x=>x.length))-1)}},`Incollato: ${b.length} righe. Modifiche da salvare.`)};
let gtr=false;el('gt').onmousedown=e=>{const t=e.target.closest('td[data-k]');if(!t||e.button||t.classList.contains('ged'))return;e.preventDefault();const i=el('gt').querySelector('.ged>*');if(i)i.blur();el('gg').focus({preventScroll:true});gva(+t.dataset.r,+t.dataset.k,e.shiftKey);gtr=true};
el('gt').onmouseover=e=>{const t=gtr&&e.buttons===1&&e.target.closest('td[data-k]');if(t)gva(+t.dataset.r,+t.dataset.k,true)};addEventListener('mouseup',()=>{gtr=false});
el('gt').ondblclick=e=>{if(e.target.closest('td[data-k]'))gedit()};
el('gt').onclick=e=>{const b=e.target.closest('button');if(!b)return;const i=gv[b.closest('tr').querySelector('td[data-r]').dataset.r],x=GR[i];if(b.classList.contains('gel'))gfa(()=>{GR.splice(i,1)},'Riga tolta. Modifiche da salvare.');else gscheda(i)};
el('gth').onclick=e=>{const h=e.target.closest('th[data-o]');if(!h)return;const c=+h.dataset.o;gord=!gord||gord.c!==c?{c,v:1}:gord.v>0?{c,v:-1}:null;gdis()};
el('gth').onkeydown=e=>{if(e.target.matches('th')&&e.key==='Enter')e.target.click()};
el('gth').oninput=e=>{gflt[e.target.dataset.f]=e.target.value;gs_={r:0,c:gs_.c,r2:0,c2:gs_.c};gdis()};
el('gc').oninput=()=>{gs_={r:0,c:gs_.c,r2:0,c2:gs_.c};gdis()};
el('gu').onclick=()=>{if(gst.length){GR=gst.pop();gx=gst.length>0||gpiu;gdopo('Annullato.')}};
const gnuova=(v,b)=>{let i=gv.length?gv[gs_.r]+1:GR.length;if(v===null){i=GR.length;v=gvuota()}gfa(()=>{GR.splice(i,0,{v,s:null})},b);let r=gv.indexOf(i);if(r<0){el('gc').value='';gflt={};q('#gth input').forEach(x=>x.value='');gdis();r=gv.indexOf(i)}gva(r,0);el('gg').focus({preventScroll:true})};
el('gp').onclick=()=>gnuova(null,'Riga aggiunta in fondo: compilala e premi Salva.');
el('gd').onclick=()=>{if(gv.length)gnuova({...GR[gv[gs_.r]].v},'Riga copiata sotto a quella scelta: cambia quello che serve e premi Salva.')};
el('gn').onclick=e=>{const b=e.target.closest('button');if(!b)return;gtieni();gi=b.dataset.k;try{sessionStorage.gi=gi}catch(_){}gtab()};
el('gw').onchange=async()=>{const f=el('gw').value,n=gi;if(!f)return;const r=await invia('versione_dati',{nome:gi,file:f});if(n!==gi)return;if(!r.ok)return gmsg(r.errore,1);gfa(()=>{const S=new Map(gG().righe.map(v=>[JSON.stringify(gG().colonne.map(c=>v[c]||'')),v]));GR=r.righe.map(v=>({v:{...v},s:S.get(JSON.stringify(gG().colonne.map(c=>v[c]||'')))||null}))},'Questa è la versione scelta: se va bene premi Salva, altrimenti Annulla modifica.')};
// ---- comparison of the table in use with a CSV chosen by the user: nothing changes until rows are ticked
let gcfv=[];
el('gcs').onclick=()=>el('gcsf').click();
el('gcsf').onchange=e=>{const f=e.target.files[0];e.target.value='';if(!f)return;const l=new FileReader();l.onload=async()=>{const n=gi,r=await invia('confronta_csv',{nome:n,dati:l.result.split(',')[1]||''});if(n!==gi)return;if(!r.ok)return gmsg(r.errore,1);gconf(f.name,r)};l.readAsDataURL(f)};
function gconf(file,r){const g=gG(),k=v=>g.chiave.map(c=>(v[c]||'').toUpperCase().replaceAll(',','.')).join('\u0001'),M=new Map(),visti=new Set();GR.forEach((x,i)=>{if(!M.has(k(x.v)))M.set(k(x.v),i)});gcfv=[];let uguali=0,fuori=0;
 for(const v of r.righe){const i=M.get(k(v));if(i===undefined){g.fisse.length?fuori++:gcfv.push({v,i:-1});continue}visti.add(k(v));const d=r.colonne.filter(c=>!g.chiave.includes(c)&&!g.fisse.includes(c)&&(GR[i].v[c]||'')!==v[c]);d.length?gcfv.push({v,i,d}):uguali++}
 const nuove=gcfv.filter(x=>x.i<0).length,solo=GR.filter(x=>!visti.has(k(x.v))).length;el('gcfn').textContent=file;
 el('gcfq').textContent=`Righe diverse: ${gcfv.length-nuove}. Righe che non hai: ${nuove}. Righe uguali: ${uguali}. Righe solo nella tua tabella: ${solo}.`+(fuori?` Voci sconosciute, non considerate: ${fuori}.`:'')+(r.ignorate.length?` Colonne non considerate: ${r.ignorate.join(', ')}.`:'');
 const ordine=gcfv.map((x,n)=>n).sort((a,b)=>(gcfv[a].i<0)-(gcfv[b].i<0)||a-b);
 el('gcft').innerHTML=gcfv.length?'<tr><th><th>Riga<th>Colonna<th>Nella tua tabella<th>Nel CSV</tr>'+ordine.map(n=>{const x=gcfv[n],nome=g.chiave.map(c=>x.v[c]).filter(Boolean).join(' · ');
  return x.i<0?`<tr><td><input type=checkbox data-n=${n} aria-label="Prendi dal CSV"><td translate=no>${esc(nome)}<td colspan=2>Riga che non hai<td translate=no>${esc(r.colonne.filter(c=>!g.chiave.includes(c)).map(c=>x.v[c]).filter(Boolean).join(' · '))}`:
   x.d.map((c,j)=>`<tr>${j?'<td><td>':`<td><input type=checkbox data-n=${n} aria-label="Prendi dal CSV"><td translate=no>${esc(nome)}`}<td>${esc(c)}<td translate=no>${esc(GR[x.i].v[c]||'')||'-'}<td translate=no>${esc(x.v[c])||'-'}`).join('')}).join(''):'';
 el('gcfa').hidden=el('gcfok').hidden=!gcfv.length;gcfc();el('gcfd').showModal()}
const gcfs=()=>q('#gcft input'),gcfc=()=>{el('gcfok').disabled=!gcfs().some(x=>x.checked)};
el('gcft').onchange=gcfc;el('gcfa').onclick=()=>{const on=gcfs().some(x=>!x.checked);gcfs().forEach(x=>x.checked=on);gcfc()};el('gcfno').onclick=()=>el('gcfd').close();
el('gcfok').onclick=()=>{const P=gcfs().filter(x=>x.checked).map(x=>gcfv[x.dataset.n]);el('gcfd').close();gfa(()=>{for(const x of P)if(x.i<0)GR.push({v:{...gvuota(),...x.v},s:null});else for(const c of x.d)GR[x.i].v[c]=x.v[c]},`Righe prese dal CSV: ${P.length}. Modifiche da salvare.`)};
// ---- card of a PLC module: one line per terminal
const gvoci=t=>(t||'').split(' ').filter(Boolean).map(z=>z.split(':'));
function gscheda(i){gmod={i,v:{...GR[i].v}};const x=gmod.v;el('gmt').textContent=(x.Codice||'Modulo nuovo')+' '+x.Tipo;gmod.pin=(x.Pin||'').split(' ').filter(Boolean);gmod.A=gvoci(x.Alimentazioni);gmod.C=gvoci(x.Comuni);el('gmod').showModal();gsdis()}
function gsdis(){const m=gmod,al=(k,t,altro)=>`<fieldset class=riq><legend>${t}</legend><table><tr><th>Pin<th>Nome<th>Potenziale<th></tr>${m[k].map((z,n)=>`<tr data-g=${k} data-n=${n}>${[0,1,2].map(j=>`<td><input type=text data-j=${j} value="${esc(z[j]||'')}"${j===2?' list=gpot':''}>`).join('')}<td><button class="m gsp">${altro}</button> <button class="m gst" aria-label="Elimina pin">×</button>`).join('')}</table><button class="m gag" data-g=${k}>+ Pin</button></fieldset>`;
 el('gmc').innerHTML=`<fieldset class=riq><legend>Canali: ${m.pin.length}</legend><table><tr><th>Canale<th>Pin<th></tr>${m.pin.map((p,n)=>`<tr data-g=pin data-n=${n}><td>${n}<td><input type=text value="${esc(p)}"><td><button class="m gst" aria-label="Elimina pin">×</button>`).join('')}</table><button class="m gag" data-g=pin>+ Canale</button></fieldset><div>`+al('A','Alimentazioni del modulo','Sposta nei comuni')+al('C','Comuni dei canali','Sposta nelle alimentazioni')+'</div>'}
el('gmc').oninput=e=>{const r=e.target.closest('tr'),n=+r.dataset.n;const w=e.target.value.trim();r.dataset.g==='pin'?gmod.pin[n]=w:gmod[r.dataset.g][n][e.target.dataset.j]=w};
el('gmc').onclick=e=>{const b=e.target.closest('button');if(!b)return;e.preventDefault();const g=b.dataset.g||b.closest('tr').dataset.g,n=+(b.closest('tr')?.dataset.n||0),m=gmod;if(b.classList.contains('gag')){m[g].push(g==='pin'?'':['','','+']);gsdis();q(`tr[data-g=${g}] input`,el('gmc')).slice(g==='pin'?-1:-3)[0].focus();return}
 if(b.classList.contains('gst'))m[g].splice(n,1);else m[g==='A'?'C':'A'].push(m[g].splice(n,1)[0]);gsdis()};
el('gmok').onclick=()=>{const m=gmod,ko=t=>{el('gme').textContent=t};if([...m.pin,...m.A.flat(),...m.C.flat()].some(x=>/\s/.test(x)))return ko('I nomi dei pin si scrivono senza spazi.');if(m.pin.some(x=>!x))return ko('Un canale è senza pin: scrivilo o togli il canale.');if([...m.A,...m.C].some(z=>z.length!==3||z.some(x=>!x||x.includes(':'))))return ko('Ogni alimentazione e ogni comune vuole pin, nome e potenziale, senza i due punti.');
 ko('');el('gmod').close();gfa(()=>{Object.assign(GR[m.i].v,{Pin:m.pin.join(' '),Canali:String(m.pin.length),Alimentazioni:m.A.map(z=>z.join(':')).join(' '),Comuni:m.C.map(z=>z.join(':')).join(' ')})})};
el('gmno').onclick=()=>{el('gme').textContent='';el('gmod').close()};
// saved: the page is made again because the checks may change
const gfatto=r=>{if(!r.ok){gmsg(r.errore,1);return}gx=false;window.ricarico=true;history.replaceState(null,'','#dati');if(typeof rifatto==='function')rifatto({messaggio:'Dati salvati. Schema ricontrollato.'});else location.reload()};
el('gs').onclick=async()=>gfatto(await invia('salva_dati',{nome:gi,righe:GR.map(x=>x.v)}));
el('gr').onclick=async()=>{if(confirm('Rimetto i valori di partenza di questa tabella? La tua resta tra le versioni precedenti.'))gfatto(await invia('ripristina_dati',{nome:gi}))};
el('gcart').textContent=D.cartella;el('gtu').hidden=typeof rifatto!=='function';el('gtu').onclick=()=>open('/'+T+'/dati');
el('ga').onclick=async()=>{const r=await invia('apri_dati',{});gmsg(r.ok?'Cartella: '+r.cartella:r.errore)};
addEventListener('beforeunload',e=>{if(gaperte()&&!window.ricarico)e.preventDefault()});
try{if(GD[sessionStorage.gi])gi=sessionStorage.gi}catch(_){}
gtab();
// the tables were changed in another page of the program: show the new values, unless something here is still to be saved
addEventListener('focus',async()=>{let r;try{r=await invia('vivo',{})}catch(_){return}if(!('giro' in r)||r.giro===D.giro)return;const t='Le tabelle dei dati sono state cambiate in un\'altra pagina.';
 if(typeof rifatto==='function'){if(perse())dimmi(t+' Salva o annulla qui, poi ricarica la pagina.');else rifatto({messaggio:t+' Schema ricontrollato.'})}else if(gaperte())gmsg(t+' Salva o annulla qui, poi ricarica la pagina.');else location.reload()});
"""

JS_MORS = r"""
// D = data of the page, P = terminal points {uuid: number, components, strip}, M = arrangement of the strips; cur = strip shown, sel = wire picked, storia = undo
const D=__DATI__,P=D.punti;M=D.m;let cur=0,sel=null,storia=[],mosso=false;const el=i=>document.getElementById(i);
// text to HTML
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const copia=()=>JSON.stringify(M);
// call before a change (undo) and dopo() after it (draw again and save the arrangement)
function prima(){storia.push(copia());if(storia.length>60)storia.shift()}
let ts;function dopo(){mosso=true;disegna();conta();clearTimeout(ts);ts=setTimeout(()=>invia('stato',{m:M,campi:CM}).catch(()=>{}),400)}
// a strip has "blocchi" (terminals); each one has one or two levels {n: number, p: points, x: added by hand, d: from the drawing}
const numeri=l=>[...new Set(l.p.map(u=>P[u].n).filter(Boolean))];
const spostati=()=>M.reduce((a,m)=>a+m.blocchi.flat().reduce((b,l)=>b+l.p.filter(u=>P[u].m!==m.nome).length,0),0);
const elenco=v=>v.length>5?`<span title="${esc(v.join(', '))}">${v.slice(0,4).map(esc).join(', ')} e altri ${v.length-4}</span>`:v.map(esc).join(', ');
// one level of a terminal: destinations above, number, destinations below
function lv(l,bi,li){const n=numeri(l),righe=k=>l.p.map(u=>elenco(P[u][k])||'<span class=nota>libero</span>').map(x=>'<div>'+x+'</div>').join('');
 let nota='';if(n.length>1)nota='numeri diversi sullo stesso morsetto';else if(!l.p.length&&l.n)nota='nel disegno, ma senza filo';else if(l.x)nota='non è nel disegno';
 const av=[...new Set(l.p.map(u=>P[u].av).filter(Boolean))].join(', ');if(av)nota+=(nota?', ':'')+av;
 return `<div class="liv${n.length>1?' corto':''}${l.p.length?'':' vuoto'}" data-b=${bi} data-l=${li}><div class=l>${righe('a')}</div><div class=c><b>${esc(n.join(' / ')||l.n||'scorta')}</b>${l.p.map(u=>`<button class=pt draggable=true data-u="${esc(u)}" aria-pressed=${sel===u}>${esc(P[u].pos)}${P[u].m!==M[cur].nome?' (da '+esc(P[u].m)+')':''}</button>`).join('')}${nota?`<span class=nota>${nota}</span>`:''}${sel&&!l.p.includes(sel)?'<button class="m qui">Metti qui</button>':''}</div><div>${righe('b')}</div></div>`}
// shows the current strip
function disegna(){const m=M[cur],mm=M.filter(x=>x.nome!==D.senza),pp_=mm.flatMap(x=>x.blocchi),sp=M.length?spostati():0;conto('tm',mm.length);
 if(mm.length)esito('es_tm',sp?'a':'v',(mm.length===1?'1 morsettiera':`${mm.length} morsettiere`)+', '+(pp_.length===1?'1 morsetto':`${pp_.length} morsetti`),sp?`Fili passati a un'altra morsettiera: ${sp}.`:'Mettile in ordine, poi inserisci il disegno nello schema.');else esito('es_tm','','Nessuna morsettiera trovata','Nello schema non ci sono morsetti con una sigla, per esempio X1.');
 if(!m)return;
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
// moving a wire: away from where it is (toglie), onto a terminal (metti), to another strip (passa)
function toglie(u){for(const m of M)for(const l of m.blocchi.flat()){const k=l.p.indexOf(u);if(k>=0)l.p.splice(k,1)}}
function metti(u,bi,li){prima();toglie(u);const l=M[cur].blocchi[bi][li];l.p.push(u);l.n=P[u].n;sel=null;dopo()}
function passa(u,i){if(M[i].blocchi.flat().some(l=>l.p.includes(u)))return;if(M[i].nome===D.senza){el('msg').textContent='Scegli una morsettiera con un nome.';return}
 prima();toglie(u);const m=M[i];let l=m.blocchi.flat().find(l=>l.n===P[u].n)||m.blocchi.flat().find(l=>!l.p.length&&!l.n);
 if(!l){l={n:P[u].n,p:[],x:1};m.blocchi.push(m.doppia?[l,vuoto()]:[l])}l.p.push(u);l.n=P[u].n;sel=null;dopo()}
// empty level, level in use, a double terminal split into single ones
const vuoto=()=>({n:'',p:[],x:0,d:0}),pieno=l=>l.p.length||l.n;
const singoli=b=>{const v=b.filter(pieno);v.forEach(l=>l.d=0);return v.length?v.map(l=>[l]):[[vuoto()]]};
el('nomi').onclick=e=>{const b=e.target.closest('button');if(!b)return;if(sel)passa(sel,+b.dataset.i);cur=+b.dataset.i;disegna()};
// click: pick a wire, put it down, or use the small buttons of the terminal
el('mor').onclick=e=>{const t=e.target,m=M[cur];if(t.classList.contains('pt')){sel=sel===t.dataset.u?null:t.dataset.u;disegna()}
 else if(t.classList.contains('qui')){const l=t.closest('.liv');metti(sel,+l.dataset.b,+l.dataset.l)}
 else if(t.dataset.op){const i=+t.closest('.bl').dataset.b;prima();if(t.dataset.op==='via')m.blocchi.splice(i,1);else if(t.dataset.op==='tipo')m.blocchi.splice(i,1,...(m.blocchi[i].length>1?singoli(m.blocchi[i]):[[m.blocchi[i][0],vuoto()]]));else{const j=t.dataset.op==='su'?i-1:i+1;[m.blocchi[i],m.blocchi[j]]=[m.blocchi[j],m.blocchi[i]]}dopo();
  }};
// drag and drop: tr is what is being dragged, a wire {u} or a whole terminal {b}
let tr=null;const via=()=>q('.sopra').forEach(x=>x.classList.remove('sopra'));
el('mor').addEventListener('dragstart',e=>{const p=e.target.closest('.pt'),h=e.target.closest('.man');tr=p?{u:p.dataset.u}:h?{b:+h.parentNode.dataset.b}:null;if(tr)e.dataTransfer.setData('text/plain','x')});
const sopra=e=>{if(!tr)return null;return tr.u?e.target.closest('.liv[data-b],#nomi button'):e.target.closest('.bl[data-b]')};
document.addEventListener('dragover',e=>{const z=sopra(e);via();if(z){e.preventDefault();z.classList.add('sopra')}});
document.addEventListener('dragend',()=>{tr=null;via()});
document.addEventListener('drop',e=>{const z=sopra(e);if(!z)return;e.preventDefault();const t=tr;tr=null;via();
 if(t.u){if(z.dataset.i!==undefined)passa(t.u,+z.dataset.i);else metti(t.u,+z.dataset.b,+z.dataset.l)}
 else{const j=+z.dataset.b;if(j===t.b)return;prima();const B=M[cur].blocchi,[x]=B.splice(t.b,1);B.splice(j,0,x);dopo()}});
// sorting: by number (potentials first), panel position or destination
const cmp=(a,b)=>a.localeCompare(b,'it',{numeric:true});
el('ord').onchange=e=>{const v=e.target.value,m=M[cur];e.target.value='';if(!v)return;prima();
 const pot=n=>/^[+]/.test(n)?0:/^-/.test(n)?1:/^PE$/i.test(n)?2:3,nn=l=>numeri(l)[0]||l.n||'';
 const kp=l=>l.p.map(u=>P[u].pos).sort(cmp)[0]||'~',kz=l=>l.p.map(u=>P[u].z).filter(Boolean).sort(cmp)[0]||'~',ku=l=>l.p.flatMap(u=>P[u].b).sort(cmp)[0]||'~',capo=b=>b.find(pieno);
 const B=m.blocchi.filter(capo),sc=m.blocchi.filter(b=>!capo(b));// double terminals stay together: the upper level counts
 B.sort((x,y)=>{const a=capo(x),b=capo(y);return v==='n'?pot(nn(a))-pot(nn(b))||cmp(nn(a),nn(b)):v==='p'?cmp(kp(a),kp(b)):cmp(kz(a),kz(b))||cmp(ku(a),ku(b))});m.blocchi=B.concat(sc);dopo()};
// single or double-level terminals for the whole strip
el('dop').onchange=e=>{const v=e.target.value,m=M[cur];e.target.value='';if(!v)return;prima();m.doppia=v==='2';
 if(v==='1')m.blocchi=m.blocchi.flatMap(b=>b.length>1?singoli(b):[b]);
 else{const R=[];let a=null;for(const b of m.blocchi){if(b.length>1){R.push(b);continue}if(a){a.push(b[0]);a=null}else{a=[b[0]];R.push(a)}}if(a)a.push(vuoto());m.blocchi=R}dopo()};
// spare terminals
const scorta=k=>{prima();M[cur].blocchi.push(k>1?[vuoto(),vuoto()]:[vuoto()]);dopo()};el('sc1').onclick=()=>scorta(1);el('sc2').onclick=()=>scorta(2);
el('ann').onclick=()=>{if(storia.length){M=JSON.parse(storia.pop());dopo();ripunta()}};
// the panel side has changed: ask again which end of each wire goes above and which below
const ripunta=async()=>{try{const r=await invia('punti',{m:M});if(r.ok){Object.assign(P,r.punti);disegna()}}catch(_){}};
el('sop').onchange=e=>{prima();M[cur].sopra=e.target.value;dopo();ripunta()};
el('sopt').onclick=()=>{prima();M.forEach(m=>m.sopra=M[cur].sopra||'');dopo();ripunta()};
el('sopq').onclick=async()=>{await invia('stato',{m:M,campi:CM});const r=await invia('posizione_quadro',{p:M[cur].sopra});if(r.ok)rifatto(r);else dimmi('Non ho scritto nulla: '+r.errore)};
el('rif').onchange=e=>{prima();M.forEach(m=>m.rif=e.target.checked);dopo()};
el('rip').onclick=()=>{prima();M=JSON.parse(JSON.stringify(D.zero));cur=Math.min(cur,M.length-1);sel=null;dopo();ripunta()};
// drawing of the strip, made by the server with the same code that writes it in the diagram
async function svg(){return (await invia('disegno',{m:M[cur]})).svg}
async function anteprima(){const n=cur,s=await svg();if(n===cur)el('dis').innerHTML=s.join('')}
el('ved').onclick=()=>{const d=el('dis');d.hidden=!d.hidden;el('ved').textContent=d.hidden?'Vedi disegno':'Nascondi disegno';el('ved').setAttribute('aria-expanded',!d.hidden);if(!d.hidden)anteprima()};
function scarica(t,n,tipo){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{type:tipo}));a.download=n;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5e3)}
const nf=()=>_t('Morsettiera '+M[cur].nome.replace(/[^\w -]/g,''));
el('sv').onclick=async()=>(await svg()).forEach((s,i,a)=>scarica(s,nf()+(a.length>1?' '+(i+1):'')+'.svg','image/svg+xml'));
// strip as CSV; cells starting with = or @ get an apostrophe so that Excel does not run them
el('cs').onclick=()=>{const c=x=>'"'+String(/^[=@]/.test(x)?"'"+x:x).replace(/"/g,'""')+'"',R=[['Morsettiera','Morsetto','Tipo','Piano','Filo','Punto nello schema','Lato alto','Lato basso'].map(_t)];
 M[cur].blocchi.forEach((b,i)=>b.forEach((l,j)=>(l.p.length?l.p:[null]).forEach(u=>R.push([M[cur].nome,i+1,_t(b.length>1?'doppio':'singolo'),j+1,u?P[u].n:l.n||_t('scorta'),u?P[u].pos:'',u?P[u].a.join(' + '):'',u?P[u].b.join(' + '):'']))));
 scarica('\ufeff'+R.map(r=>r.map(c).join(';')).join('\r\n'),nf()+'.csv','text/csv')};
// write the strips into the diagram: this one, all, or only the moved wires
el('st').onclick=()=>print();const inserisci=n=>applica({scelte:{},m:M,disegna:n});
el('mi1').onclick=()=>inserisci([M[cur].nome]);el('mit').onclick=()=>inserisci(M.map(x=>x.nome).filter(x=>x!==D.senza));el('mis').onclick=()=>inserisci([]);
__JS_DATI__
// ---- Parts list tab
let VO=[],vs=null,vt=null;const adatto=(v,c)=>{const p=(v.simbolo||'').toLowerCase().split(',').map(x=>x.trim()).filter(Boolean);return!p.length||p.some(x=>(c.nome+' '+c.tipo).toLowerCase().includes(x))};
// search in the catalogue; an answer to an older search is ignored
async function cerca(){const t=el('cq').value,r=await invia('cerca',{t});if(t!==el('cq').value)return;VO=r.voci||[];vs=null;
 el('cn').textContent=r.totale?(r.trovate>VO.length?`Prime ${VO.length} voci su ${r.trovate}: restringi la ricerca.`:`${r.trovate} ${r.trovate===1?'voce':'voci'}.`)+' Trascina una voce sul componente, oppure cliccala e poi premi "Metti qui".'+(r.esempio?' Questo è il catalogo di esempio: il tuo nasce quando aggiungi i codici o salvi dalla pagina del catalogo.':''):'Il catalogo è vuoto. Compila i codici e aggiungili con il pulsante qui sotto, oppure metti un file catalogo.csv nella cartella personale.';mostraV()}
function mostraV(){el('cv').innerHTML=VO.map((v,i)=>`<div class=vr><button class=m data-pv=${i} aria-pressed=${!!v.pref} title="${v.pref?'Togli dai preferiti':'Aggiungi ai preferiti'}" aria-label="${v.pref?'Togli dai preferiti':'Aggiungi ai preferiti'}">${v.pref?'★':'☆'}</button><button class=voce translate=no draggable=true data-v=${i} aria-pressed=${vs===i}><b>${esc(v.manufacturer_reference||v.designation)}</b> ${esc(v.manufacturer)}<small>${esc(v.description)}${v.simbolo?' ['+esc(v.simbolo)+']':''}</small></button></div>`).join('')}
// copies an article to a component and warns if it looks like the wrong kind
function assegna(v,c){for(const k of ['designation','description','manufacturer','supplier'])if(v[k])setta(c,k,v[k]);setta(c,'manufacturer_reference',v.manufacturer_reference||'');
 el('msg').textContent=adatto(v,c)?`${v.designation} messo su ${c.sigla||c.nome}.`:`Attenzione: ${v.designation} nel catalogo è "${v.simbolo}", ma ${c.sigla||c.nome} è "${c.nome}".`;vs=null;mostraV();tabella();salva()}
el('c3').onclick=()=>open('catalogo');addEventListener('focus',()=>{if(!el('vd').hidden&&vs===null)cerca()});
el('cq').oninput=()=>{clearTimeout(vt);vt=setTimeout(cerca,200)};
el('cv').onclick=async e=>{const s=e.target.closest('[data-pv]');if(s){const v=VO[s.dataset.pv],r=await invia('preferito',{codice:v.manufacturer_reference||v.designation,si:!v.pref});if(!r.ok)return el('msg').textContent=r.errore;const si=!v.pref;VO.forEach(x=>{if(x.designation===v.designation)x.pref=si});return mostraV()}
 const b=e.target.closest('.voce');if(b){vs=vs===+b.dataset.v?null:+b.dataset.v;mostraV();tabella()}};
let vd_=null;el('cv').addEventListener('dragstart',e=>{const b=e.target.closest('.voce');if(b){vd_=+b.dataset.v;e.dataTransfer.setData('text/plain','x')}});
el('tdi').addEventListener('dragover',e=>{const z=vd_===null?null:e.target.closest('tr[data-i]');via();if(z){e.preventDefault();z.classList.add('sopra')}});
el('tdi').addEventListener('drop',e=>{const z=e.target.closest('tr[data-i]');if(vd_===null||!z)return;e.preventDefault();const v=VO[vd_];vd_=null;via();assegna(v,DI[z.dataset.i])});
document.addEventListener('dragend',()=>{vd_=null});
// adds to the catalogue the articles already written in the diagram
el('ca').onclick=async()=>{const R=DI.filter(c=>val(c,'designation')).map(c=>({designation:val(c,'designation'),description:val(c,'description'),manufacturer:val(c,'manufacturer'),supplier:val(c,'supplier'),simbolo:c.nome.replace(/,/g,' ')}));
 const r=await invia('cataloga',{righe:R});el('msg').textContent=r.ok?`Aggiunte ${r.aggiunte} voci al catalogo.`:r.errore;cerca()};
const CD=[['designation',"Numero dell'articolo"],['manufacturer_reference',"Numero d'ordine"],['description','Descrizione testuale'],['manufacturer','Costruttore'],['supplier','Fornitore'],['quantity','Q.tà']],DI=D.dist,CM=D.campi||{};
// the order number follows the article: it goes in the lists, not in the table on the page
const CT=CD.filter(x=>x[0]!=='manufacturer_reference');
// CM = fields changed and not yet applied {component: {field: value}}; val() gives the value to show
const val=(c,k)=>CM[c.u]&&k in CM[c.u]?CM[c.u][k]:c.campi[k];
const cambiati=()=>Object.values(CM).reduce((a,v)=>a+Object.keys(v).length,0);
function setta(c,k,v){if(v.trim()===c.campi[k]){if(CM[c.u]){delete CM[c.u][k];if(!Object.keys(CM[c.u]).length)delete CM[c.u]}}else(CM[c.u]=CM[c.u]||{})[k]=v.trim()}
// components with the same symbol and text: the same article can be copied to all of them
const uguali=c=>DI.filter(x=>x!==c&&x.nome===c.nome&&x.testo===c.testo);
let td;function salva(){conta();clearTimeout(td);td=setTimeout(()=>invia('stato',{m:M,campi:CM}).catch(()=>{}),400)}
function riepilogo(){const n=DI.filter(c=>!val(c,'designation')).length,k=cambiati();esito('es_td',!DI.length?'':n?'a':'v',!DI.length?'Nessun componente trovato':DI.length===1?'1 componente':`${DI.length} componenti`,(!DI.length?'':n?`${n} senza numero dell'articolo.`:"Tutti hanno il numero dell'articolo.")+(k?` Campi modificati: ${k}.`:''))}
function tabella(){const t=el('ce').value.toLowerCase(),so=el('sm').checked;
 el('tdi').innerHTML='<tr><th>Etichetta<th>Componente'+CT.map(x=>'<th>'+x[1]).join('')+'<th></tr>'+DI.map((c,i)=>({c,i})).filter(({c})=>(!so||!val(c,'designation'))&&(!t||(c.sigla+c.nome+c.testo+CD.map(x=>val(c,x[0])).join(' ')).toLowerCase().includes(t))).map(({c,i})=>`<tr data-i=${i}><td><b>${esc(c.sigla||'senza sigla')}</b><small>${esc(c.pos)}</small><td translate=no>${esc(c.nome)}<small>${esc(c.testo)}</small>${CT.map(([k,n])=>`<td><input type=text data-k=${k} aria-label="${n} di ${esc(c.sigla||c.nome)}" value="${esc(val(c,k))}" ${k==='quantity'?'placeholder=1 style="min-width:3rem;width:3.5rem"':''}>`).join('')}<td>${vs!==null?'<button class="m me">Metti qui</button> ':''}${/[A-Z]{2,}.*\d|\d.*[A-Z]{2,}/.test(c.testo)&&!/^[\d,.]+ ?KW$/i.test(c.testo)?'<button class="m us" title="Mette il testo del simbolo nel codice">Usa testo</button> ':''}${uguali(c).length?`<button class="m cp">Copia su ${uguali(c).length} simili</button>`:''}</tr>`).join('');riepilogo()}
el('tdi').oninput=e=>{const r=e.target.closest('tr');setta(DI[r.dataset.i],e.target.dataset.k,e.target.value);if(e.target.dataset.k==='designation')setta(DI[r.dataset.i],'manufacturer_reference','');riepilogo();salva()};
el('tdi').onclick=e=>{const b=e.target.closest('button');if(!b)return;const c=DI[b.closest('tr').dataset.i];
 if(b.classList.contains('me'))return assegna(VO[vs],c);if(b.classList.contains('us')){setta(c,'designation',c.testo.split(' · ')[0]);setta(c,'manufacturer_reference','')}else for(const x of uguali(c))for(const [k] of CD)if(val(c,k))setta(x,k,val(c,k));tabella();salva()};
el('sm').onchange=tabella;el('ce').oninput=tabella;
const csv=R=>'\ufeff'+R.map(r=>r.map(x=>{x=String(x);if(/^[=@]/.test(x))x="'"+x;return'"'+x.replace(/"/g,'""')+'"'}).join(';')).join('\r\n');
el('c1').onclick=()=>scarica(csv([['Etichetta','Dove','Componente','Testo sul simbolo',...CD.map(x=>x[1])].map(_t),...DI.map(c=>[c.sigla,c.pos,c.nome,c.testo,...CD.map(x=>val(c,x[0])||(x[0]==='quantity'?'1':''))])]),_t('Elenco componenti.csv'),'text/csv');
// grouped list: the accessories (auxiliary articles 1-4 of QET) are pieces to order too
el('c2').onclick=()=>{const G=new Map();for(const c of DI.flatMap(c=>[c,...(c.acc||[]).map(a=>({u:'',nome:'',testo:'',sigla:c.sigla,campi:{...a,quantity:a.quantity||val(c,'quantity')}}))])){const k=val(c,'designation')||c.nome+'|'+c.testo,g=G.get(k)||{c,q:0,s:[]};g.q+=parseFloat((val(c,'quantity')||'1').replace(',','.'))||1;if(c.sigla)g.s.push(c.sigla);G.set(k,g)}
 const R=[["Numero dell'articolo","Numero d'ordine",'Descrizione testuale','Costruttore','Fornitore','Quantità','Etichette'].map(_t)];for(const {c,q:n,s} of G.values())R.push([val(c,'designation'),val(c,'manufacturer_reference'),val(c,'description')||c.nome+(c.testo?' - '+c.testo:''),val(c,'manufacturer'),val(c,'supplier'),n,s.sort(cmp).join(', ')]);
 for(const [t,f] of [['Morsetto singolo',b=>b.length<2],['Morsetto doppio',b=>b.length>1&&!b[1].d],['Morsetto doppio con diodo',b=>b.length>1&&b[1].d]]){const x=M.filter(m=>m.nome!==D.senza).map(m=>[m.nome,m.blocchi.filter(f).length]).filter(z=>z[1]);if(x.length)R.push(['','',_t(t),'','',x.reduce((a,z)=>a+z[1],0),x.map(z=>z[0]+' ('+z[1]+')').join(', ')])}
 scarica(csv(R),_t('Distinta materiali.csv'),'text/csv')};
const viste={tc:'vc',tm:'vm',tp:'vp',tb:'vb',td:'vd',tl:'vl',tf:'vf',tg:'vg'},nomi_v={tc:'controllo',tl:'carichi',tm:'morsettiere',tp:'plc',tb:'parametri',td:'distinta',tf:'confronto',tg:'dati'};
q('.schede button').forEach(b=>b.onclick=()=>{for(const k in viste)el(viste[k]).hidden=k!==b.id;q('.schede button').forEach(x=>x.setAttribute('aria-selected',x===b));history.replaceState(null,'',location.pathname+location.search+'#'+nomi_v[b.id]);const z=q('[data-ap]',el(viste[b.id]))[0];if(z)z.prepend(el('ap'))});
el(Object.keys(nomi_v).find(k=>location.hash==='#'+nomi_v[k])||q('.schede button')[0].id).click();
esito('es_tb','',D.quanti[1]===1?'1 simbolo':`${D.quanti[1]} simboli`,`${D.quanti[0]} pagine e ${D.quanti[2]} fili letti. Le posizioni sono pagina-riga-colonna, come nei rimandi di QET.`);
tabella();cerca();
disegna();conta();
"""


def esito_carichi(c):
    """Result box of the Motors and loads tab."""
    n, manca = len(c.catena), sum(r[8] != "completa" for r in c.catena)
    if not n:
        return stile.esito("a", "motore", "Nessun motore trovato", "I motori non ci sono, ma qui sotto trovi gli altri carichi." if c.carichi else
                           "Nello schema non c'è nessun simbolo di motore e nessun carico con la potenza scritta.")
    t = "1 motore trovato" if n == 1 else "%d motori trovati" % n
    if manca:
        return stile.esito("a", "motore", t + ", %d da completare" % manca, "Guarda la colonna Manca qui sotto.")
    return stile.esito("v", "ok", t + (", completo" if n == 1 else ", tutti completi"), "Protezione, comando e potenza ci sono per tutti.")


def html_carichi(c):
    """Content of the Motors and loads tab, also used by the static report."""
    h = html.escape
    o = ["<div class=riq><h2>Catena dei motori</h2><p>Una riga per motore, risalendo i fili fino alla prima protezione.</p><div class=largo><table><tr>" +
         "".join("<th>" + t for t in ("Motore", "Dove", "Potenza", "Protezione", "Comando", "Inverter", "Morsetti", "Cavo", "Manca")) + "</tr>"]
    for r in c.catena:
        o.append("<tr>" + "".join("<td%s>%s" % ((" class=fatto" if x == "completa" else " class=attenzione") if i == 8 else "", h(x)) for i, x in enumerate(r)) + "</tr>")
    o.append("</table></div></div>")
    if not c.catena:        # an empty table would only hide the message of the result box
        o = []
    if not c.carichi:
        return "".join(o) + ("<div class=riq><h2>Carico sulle fasi</h2><p>Nessun carico con la potenza scritta e l'alimentazione ricostruibile.</p></div>" if c.catena else "")
    o.append("<div class=riq><h2>Carico sulle fasi</h2>")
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
             "Tutto acceso insieme, senza spunti né contemporaneità. Da %g kW in su il rendimento non è considerato: la corrente reale è un po' più alta.</p></div>" % (
                 REGOLE["cos_fi"], REGOLE["tensione_trifase"], REGOLE["tensione_monofase"], REGOLE["termica_sotto_kW"], REGOLE["termica_sotto_kW"]))
    return re.sub(r"(?<=\d)\.(?=\d)", ",", "".join(o)) if lingua.lingua() == "it" else "".join(o)


CSS += """
.due{display:grid;grid-template-columns:270px minmax(0,1fr);gap:20px;align-items:start}.due aside{position:sticky;top:8px}.due h2{margin:0 0 4px}#cv{max-height:55vh;overflow-y:auto;margin:8px 0}
.vr{display:flex;gap:5px;align-items:flex-start}.vr button.m{padding:7px 8px}.vr .voce{min-width:0}
.voce{display:block;width:100%;text-align:left;padding:7px 10px;margin:0 0 5px;cursor:grab;overflow-wrap:anywhere}.voce[aria-pressed=true]{outline:2px solid var(--v)}tr.sopra{outline:2px dashed var(--i);outline-offset:-2px}@media(max-width:800px){.due{grid-template-columns:minmax(0,1fr)}.due aside{position:static}}
.fasi{display:grid;grid-template-columns:2rem minmax(0,1fr) 5rem;gap:6px 10px;align-items:center;max-width:560px;margin:8px 0 12px}.fasi i{background:var(--c2);height:16px;border-radius:4px;overflow:hidden}.fasi b{display:block;height:100%;background:var(--i)}.fasi span:nth-child(3n){text-align:right;font-variant-numeric:tabular-nums}"""


def rapporto(c, nome, gettone=None, mors=None, copia=("", "", "")):
    """The whole HTML page. With gettone it is the interactive one (tabs, buttons, script), without it the static report saved next to the diagram."""
    h, conta = html.escape, collections.Counter(e[0] for e in c.esiti)
    tutto = "%d pagine, %d simboli, %d fili controllati." % (len(c.pagine), len(c.simboli), len(c.fili))
    o = ["<!DOCTYPE html><html lang=it><meta charset=utf-8><meta name=viewport content='width=device-width'>" + ("" if gettone else stile.PROTEZIONE_FILE) + lingua.script(bool(gettone)),
         "<title>%s - %s</title>%s<style>%s</style>" % (h(nome), NOME, "<link rel=icon href='%s'>" % stile.icona() if stile.icona() else "", CSS),
         stile.testata(nome, copia[0] if gettone else tutto, copia[1], True), copia[2]]
    if not gettone:
        o.append("<p class=spi>Le posizioni sono pagina-riga-colonna, come nei rimandi di QET.</p>")
    o += ["<p class=attenzione>%s</p>" % h(n) for n in c.note]
    n = len(c.proposte)
    pronte = "" if not n or not gettone else "1 correzione è già pronta: se è giusta spuntala e premi Applica." if n == 1 else "%d correzioni sono già pronte: spunta quelle giuste e premi Applica." % n
    e, a = conta[ERR], conta[ATT]
    titolo = "1 errore da correggere" if e == 1 else "%d errori da correggere" % e if e else "Nessun errore, 1 punto da verificare" if a == 1 else "Nessun errore, %d punti da verificare" % a if a else "Nessun errore trovato"
    riassunto = stile.esito("e" if e else "a" if a else "v", "errore" if e or a else "ok", titolo, pronte,
                            ((e, "errori", "errore"), (a, "da verificare", "attenzione"), (conta[INFO], "informazioni", "info")))
    if not gettone:
        o.append(riassunto)
    # interactive page: tabs in a fixed order, Data last and Check just before it
    if gettone:
        nu = lambda k, n, rosso="": "<span class='nu%s%s' id=n_%s>%d</span>" % (rosso if n else "", "" if n else " zero", k, n)
        # the numbers of PLC and terminal strips are written by the page, which knows the unsaved changes
        o.append("<div class=schede role=tablist>" + "".join("<button role=tab id=%s aria-selected=%s>%s%s</button>" % (k, "true" if k == "tl" else "false", t, x) for k, t, x in (
            ("tl", "Motori e carichi", nu("tl", len(c.catena))), ("tp", "PLC", nu("tp", 0)), ("tb", "Parametri", ""), ("tm", "Morsettiere", nu("tm", 0)), ("td", "Distinta", ""),
            ("tf", "Confronto", ""), ("tc", "Controllo", nu("tc", conta[ERR], " rosso")), ("tg", "Dati", ""))) + "</div>")
        o.append(HTML_MORS.replace("__QUADRO__", html.escape(REGOLE["posizioni_quadro"]) or "niente") + HTML_PLC + re.sub("<option value=(%s)>" % "|".join(lato_progetto(c)), r"<option value=\1 selected>", HTML_BLOCCO) + HTML_DIST + HTML_CONFRONTO + HTML_DATI + "<div id=vl hidden><p class=spi>Protezioni, comandi, cavi e correnti dei motori e carico sulle fasi, letti dallo schema. Qui si guarda soltanto.</p>" + esito_carichi(c) + html_carichi(c) + "</div><div id=vc>")
        o.append("<p class=spi>Errori e punti da verificare trovati nello schema. Spunta le correzioni giuste, modifica il testo se serve e premi \"Applica\".</p>" + riassunto + "<div class='att azioni' data-ap><button class='p i i-ok' id=ap>Applica</button>")
        if REGOLE["sigle_standard"] or REGOLE["standard_ordine_pagine"]:
            o.append("<label><input type=checkbox%s onchange=\"location.href=location.pathname+(this.checked?'?standard=1':'')+'#controllo'\"> Controlla anche lo standard aziendale (sigle e ordine delle pagine)</label>" % (" checked" if c.con_standard else ""))
        o.append("</div>")
    # corrections: one table per group, each row with its own text box
    if gettone and c.proposte:
        o.append("<section class=c><h2 class=tit>Correzioni</h2>")
        per = collections.OrderedDict()
        for p in c.proposte:
            per.setdefault(p["gruppo"], []).append(p)
        for g, v in per.items():
            o.append("<div class=riq><h2>%s</h2>" % h(g))
            if g == "Fusibili e termiche":
                o.append("<p>Qui la taglia la scrivi tu. Cambia solo la scritta sullo schema: se il fusibile montato è sbagliato, va sostituito anche nel quadro.</p>")
            if g == "Rimandi di pagina":
                o.append("<p>Frecce libere con lo stesso numero di filo, accoppiate dalla prima all'ultima pagina: \"Dove\" è la freccia in partenza, \"Diventa\" quella in arrivo. I collegamenti già fatti non cambiano.</p>")
            if sum(1 for p in v if p["dopo"]) > 1:
                o.append("<p><button class='m tutte' data-g='%s'>Seleziona o deseleziona tutte</button></p>" % h(g, True))
            o.append("<div class=largo><table><tr><th><th>Dove<th>Cosa<th>Adesso<th>Diventa</tr>")
            for p in v:
                o.append("<tr data-id=%d data-g='%s' data-w='%s'><td class=s><input class=k type=checkbox aria-label='Applica'%s><td class=d>%s<td>%s%s%s<td>%s<td><input class=t type=text aria-label='Nuovo testo' value=\"%s\"%s></tr>" % (
                    p["id"], h(g, True), h(p["prima"], True), " checked" if p["scelta"] else "", h(p["dove"]), h(p["cosa"]),
                    "<small>%s</small>" % h(p["nota"][:1].upper() + p["nota"][1:]) if p["nota"] else "",
                    " <button class='m diz'>È giusta</button>" if g == "Ortografia" else "", h(p["prima"].strip()) or "vuoto", h(p["dopo"], True), " readonly" if isinstance(p["modifiche"], tuple) else ""))
            o.append("</table></div></div>")
        o.append("</section>")
    # findings: grouped like the corrections, the most serious first
    o.append("<h2 class=tit>Segnalazioni</h2><fieldset>")
    for g, t in ((ERR, "Errori"), (ATT, "Da verificare"), (INFO, "Informazioni")):
        o.append("<label class=%s><input type=checkbox checked onchange=\"document.body.classList.toggle('no-%s',!this.checked)\"> %s: %d</label>" % (g, g, t, conta[g]))
    o.append("</fieldset>")
    per = collections.OrderedDict()
    for e in c.esiti:
        per.setdefault(e[1], []).append(e)
    for g, v in per.items():
        v.sort(key=lambda e: (ERR, ATT, INFO).index(e[0]))
        o.append("<div class=riq><h2>%s</h2><table><tr><th>Livello<th>Dove<th>Cosa</tr>" % h(g))
        for grav, _, dove, cosa in v:
            o.append("<tr class=r-%s><td class='g %s'>%s<td class=d>%s<td>%s</tr>" % (grav, grav, {ERR: "Errore", ATT: "Verifica", INFO: "Info"}[grav], h(dove), h(cosa)))
        o.append("</table></div>")
    o.append("<div class=riq><h2>Riepilogo protezioni</h2><p>Confronto indicativo tra taglia, sezione dei fili (portate per posa B1, 40 °C, senza raggruppamento) e corrente stimata dai kW. "
             "Non verifica cortocircuito, spunto, curva, selettività completa né i limiti dati dai costruttori.</p>"
             "<div class=largo><table><tr><th>Sigla<th>Taglia<th>Fili a valle<th>Carico<th>Corrente<th>Esito<th>Dove</tr>")
    for r in getattr(c, "tabella", []):
        o.append("<tr>" + "".join("<td>" + h(x) for x in r) + "</tr>")
    o.append("</table></div></div>")
    if not gettone:
        o.append("<h2 class=tit>Motori e carichi</h2>" + esito_carichi(c) + html_carichi(c))
    piede = "<p class=piede translate=no>%s %s</p>" % (NOME, VERSIONE)
    if not gettone:
        o.append(piede)
    if gettone:
        o.append("</div>" + piede + "<div class=barra><p id=msg role=status></p></div>")
        o.append("<script>%s</script>" % (JS % json.dumps(gettone) + JS_MORS.replace("__JS_DATI__", JS_DATI).replace("__DATI__", json.dumps(mors).replace("<", "\\u003c")) + JS_PLC + JS_BLOCCO + JS_CONFRONTO))
    return "\n".join(o)


FUORI = ("moduli_plc", "indirizzi_plc", "copertina")      # tables that do not depend on the diagram being checked: only in the Data page, not in the tab


def dati_pagina(tutte=True):
    """Data tab: rows, explanations and allowed values of every table. tutte: also those in FUORI."""
    r = {}
    for n, (titolo, col, tipi) in SCHEMI.items():
        k = col.split(";")
        mio = (PERSONALE / (n + ".csv")).exists()
        r[n] = dict(titolo=titolo, colonne=k, righe=tabella(n), spiega=spiegazioni(n), mio=mio, versioni=versioni(n),
                    scelte={c: v for c, v in tipi.items() if isinstance(v, list)}, fisse=[k[0], k[2]] if n in A_RIGHE else [], chiave=chiave_dati(n))
    for n, (titolo, col, fisse) in SPECIALI.items():
        mio = file_speciale(n).exists()
        r[n] = dict(titolo=titolo, colonne=col, righe=righe_speciali(n), spiega=dict(testo=SPIEGA_SPECIALI[n], colonne={}), mio=mio, versioni=versioni(n),
                    scelte={}, fisse=fisse, chiave=chiave_dati(n))
    return {n: x for n, x in r.items() if tutte or n not in FUORI}


def chiave_dati(nome):
    return CHIAVI.get(nome, (SPECIALI[nome][1] if nome in SPECIALI else SCHEMI[nome][1].split(";"))[:1])


SPIEGA_SPECIALI = {
    "copertina": ["A cosa serve: i valori già scritti quando crei un progetto nuovo. Nel modulo li puoi sempre cambiare.",
                  "Tra graffe il campo da copiare, es. {cliente}. Data e anno vuoti sono quelli di oggi."],
    "parole_personali": ["A cosa serve: le parole che il controllo ortografico considera giuste. Si aggiungono da sole quando premi \"È giusta\" nella scheda Controllo."]}


def file_tabella_io(f):
    """CSV file with the PLC table."""
    return accanto(f, "_tabella_io.csv")


def scrivi_file(p, dati):
    """Writes all or nothing: if something goes wrong the previous file is still whole."""
    p = p.resolve() if p.is_symlink() else p
    p.parent.mkdir(parents=True, exist_ok=True)
    q = p.with_name(p.name + ".tmp")
    q.write_bytes(dati)
    if p.exists():
        shutil.copymode(str(p), str(q))
    os.replace(q, p)


def righe_salvate(f):
    """{(module, type, address): row} of the PLC table saved before; {} if there is none or it cannot be read."""
    try:
        v = genera_plc.prepara(genera_plc.righe(plc_leggi(file_tabella_io(f).read_bytes())), tabella("moduli_plc"), REGOLE)
    except (OSError, ValueError, KeyError, genera_plc.Errore):
        return {}
    return {(s, t, k["ad"]): genera_plc.riga_tabella(k) for s, g in v.items() for t, b in g.items() for k in b["can"]}


def scrivi_copia(c, f, dati):
    """Updates the diagram. Before the first change the original is put away in TOOLKIT_DATA, and it is never written again;
    the version before each change is kept for "Undo". If either cannot be saved, the diagram is not touched.
    """
    originale, lavoro = coppia(f)
    if c.file != attivo(f) or c.file.read_bytes() != c.dati:
        raise ValueError("lo schema è cambiato nel frattempo (l'hai salvato in QET?): ricarica questa pagina e riprova")
    if dati == c.dati:
        raise ValueError("nessuna modifica scelta")
    if lavoro.exists() and not os.access(str(lavoro), os.W_OK):
        raise ValueError("%s è in sola lettura: non ho cambiato nulla" % lavoro.name)
    try:
        if not originale.exists():
            scrivi_file(originale, c.dati)
            if originale.read_bytes() != c.dati:
                originale.unlink()
                raise OSError
        scrivi_file(precedente(f), c.dati)
    except OSError as e:
        raise ValueError("non riesco a mettere al sicuro la versione di adesso in %s: non ho cambiato nulla" % breve(originale)) from e
    scrivi_file(lavoro, dati)
    return lavoro


def ripristina(f, cosa):
    """annulla: swaps the diagram with its previous version. riparti: back to the original."""
    originale, lavoro = coppia(f)
    bak = precedente(f)
    fj, nascosti, mostrati = memoria_numeri(f)
    if mostrati:        # going back hides them again: it is not a choice of the user
        scrivi_file(fj, json.dumps(dict(nascosti=nascosti)).encode("utf-8"))
    if cosa == "annulla":
        if not bak.exists():
            raise ValueError("non c'è una versione precedente")
        prima, adesso = bak.read_bytes(), attivo(f).read_bytes()
        scrivi_file(bak, adesso)
        scrivi_file(lavoro, prima)
        return "Rimessa la versione precedente di %s. Premi ancora per tornare indietro." % lavoro.name
    if vecchio(f):
        if lavoro.exists():
            os.replace(lavoro, bak)
    elif originale.exists():
        if lavoro.exists():
            scrivi_file(bak, lavoro.read_bytes())
        scrivi_file(lavoro, originale.read_bytes())
    return "Si riparte dall'originale. La versione di prima si recupera con \"Annulla ultima modifica\"."


def basi_plc():
    """Description and brand of the ET 200SP BaseUnits, when they are in the catalogue."""
    return {numero_ordine(v): (v["description"], v["manufacturer"]) for v in catalogo() if numero_ordine(v) in genera_plc.BASETTE}


def articoli_plc():
    """{part number: code of the catalogue}: they differ when the code has a prefix (SIE.6ES7...)."""
    return {numero_ordine(v): v["designation"] for v in catalogo()}


def preferiti_plc():
    """Favourite articles among the PLC modules. A module written as a series (CP1E-N30DR*) is a favourite when one of its part numbers is."""
    v = archivio.preferiti()
    return {k for k in (m["Codice"] for m in tabella("moduli_plc")) if k in v or any(genera_plc.della_serie(x, k) for x in v)}


def preferito_plc(codice, si):
    """Star of the PLC tab: the same list as the catalogue."""
    if not si and codice.endswith("*"):
        for x in archivio.preferiti():
            if genera_plc.della_serie(x, codice):
                archivio.segna_preferito(x, False)
    archivio.segna_preferito(codice, si)


def plc_pagina(f):
    """Data of the PLC tab. The table saved next to the diagram is loaded again by itself."""
    mod, voci, miei = tabella("moduli_plc"), collections.OrderedDict(), {numero_ordine(v) for v in catalogo()}
    scelti = preferiti_plc()
    for m in mod:
        v = voci.setdefault(m["Codice"], dict(c=m["Codice"], d=(m["Marca"] + " " + m["Descrizione"]).strip(), t=[]))
        v["t"].append(m["Tipo"])
        v["s"] = genera_plc.tipo_breve(m["Descrizione"], v["t"])
        v["pref"] = m["Codice"] in scelti
        v["mio"] = m["Codice"] in miei or any(genera_plc.della_serie(x, m["Codice"]) for x in miei)
    r = dict(codici=sorted(voci.values(), key=lambda v: not v["mio"]), comuni=dict(DI=REGOLE["plc_comune_ingressi"], DO=REGOLE["plc_comune_uscite"]), strisce=dict(DI=REGOLE["plc_terminazione_ingressi"], DO=REGOLE["plc_terminazione_uscite"]), basette=[[k, v.split(" ", 1)[1]] for k, v in genera_plc.BASETTE.items()], moduli=[], errore="", file=file_tabella_io(f).name)
    if file_tabella_io(f).exists():
        try:
            r["moduli"] = plc_leggi(file_tabella_io(f).read_bytes())
        except (OSError, genera_plc.Errore) as e:
            r["errore"] = str(e)
    return r


def plc_leggi(dati):
    """Modules from the text (or bytes) of an I/O table."""
    if isinstance(dati, bytes):
        try:
            dati = dati.decode("utf-8-sig")
        except UnicodeDecodeError:
            dati = dati.decode("cp1252", "replace")
    return genera_plc.moduli(genera_plc.leggi_testo(dati), tabella("moduli_plc"), REGOLE)


def plc_testo(M):
    """I/O table of the modules as CSV text."""
    d = io.StringIO()
    w = csv.DictWriter(d, genera_plc.COLONNE, delimiter=";", extrasaction="ignore", lineterminator="\r\n")
    w.writeheader()
    w.writerows(genera_plc.righe(M))
    return d.getvalue()


def salva_tabella_io(f, M):
    """Saves the I/O table, keeping the previous one as .bak."""
    t = file_tabella_io(f)
    if t.exists():
        scrivi_file(copia_di(t), t.read_bytes())
    scrivi_file(t, plc_testo(M).encode("utf-8-sig"))
    return t


def file_excel_plc(f):
    """(Excel file, JSON with what it contained when it was exported)."""
    return accanto(f, "_tabella_io.xlsx"), accanto(f, "_tabella_io.json")


def plc_excel(cosa, x, M, f):
    """I/O table in Excel. Exporting also saves the table of the tab; importing only updates the channels on screen.
    The base (what the table contained when exported or last read) tells the changes made in Excel from those made on screen.
    """
    coppia_ = file_excel_plc(f)
    fx, fj = coppia_
    tab = tabella_excel.fogli_plc(M)

    def leggi():
        dati, fogli, mem = leggi_excel(coppia_)
        mia = x.get("base") or {}
        base = json.loads(json.dumps(mia["base"] if mia.get("segno") == mem["segno"] else mem["base"]))
        for k, v in mem.get("grigie", {}).get("PLC", {}).items():       # the addresses at export time
            if "Indirizzo" in v:
                base.setdefault("PLC", {}).setdefault(k, {}).setdefault("ad", v.pop("Indirizzo"))
        return fogli, mem, base

    def rinumera(M):
        try:
            return genera_plc.moduli(genera_plc.righe(M), tabella("moduli_plc"), REGOLE)
        except genera_plc.Errore as e:
            raise ValueError(str(e))
    if cosa == "plc_excel":
        tabella_excel.non_aperta(fx)
        if fx.exists() and not x.get("forza"):
            try:
                fogli, mem, base = leggi()
                n = len(tabella_excel.modifiche(tab, fogli, base)[1]) + len(tabella_excel.indirizzi_plc(json.loads(json.dumps(M)), fogli, base, rinumera))
            except ValueError:
                n = -1
            if n:
                return {"chiedi": "Nella tabella Excel ci sono %s. Esportando di nuovo viene rifatta e si perdono. Continuo?" % ("%d modifiche non ancora lette" % n if n > 0 else "dati che non riesco a leggere o a verificare")}
        segno = scrivi_excel(fx, tab)
        scrivi_file(fj, json.dumps(dict(segno=segno, grigie=tabella_excel.grigie(tab), base=tabella_excel.valori(tab)), ensure_ascii=False).encode("utf-8"))
        salva_tabella_io(f, M)
        if x.get("apri", True):
            apri(fx)
        return {"messaggio": "Creata la tabella %s nella cartella %s. Compila le colonne con il titolo blu, salvala e poi premi \"Importa da Excel\"." % (fx.name, cartella_di(fx))}
    fogli, mem, base = leggi()
    avvisi = []
    tabella_excel.controlla_ordine(tab, fogli, base, mem.get("grigie", {}), avvisi)
    mod, righe, altri = tabella_excel.modifiche(tab, fogli, base)
    righe = tabella_excel.indirizzi_plc(M, fogli, base, rinumera) + righe
    letta = tabella_excel.come_letta(tab, fogli, base)
    canali = tabella_excel.canali_plc(M)
    for (chiave, _, p), v in mod.items():
        canali[chiave][2][p] = v
    altri = [a.replace("valori dello schema", "valori della scheda PLC").replace("nello schema", "nella scheda PLC") for a in altri]
    return dict(moduli=M, righe=righe, quanti=len(righe), avvisi=avvisi + altri, base=dict(segno=mem["segno"], base=letta), file=fx.name,
                ora=time.strftime("%H:%M", time.localtime(fx.stat().st_mtime)))


class GiaDisegnati(Exception):
    """Some modules to insert are already drawn on pages made by hand: the user must choose. args: (["A8 (pag. 132, 133)", ...], are there other modules to insert?)."""


def plc(cosa, x, f, c=None):
    """Requests of the PLC tab. c: the checked diagram, needed only by plc_inserisci."""
    mod, M = tabella("moduli_plc"), x.get("m") or []
    if cosa == "plc_preferito":
        preferito_plc(str(x["codice"]), bool(x.get("si")))
    if cosa in ("plc_preferito", "plc_preferiti"):
        return {"preferiti": sorted(preferiti_plc())}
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
    if cosa == "plc_inserisci":     # the diagram first: if it cannot be done, nothing is written
        pronti = genera_plc.prepara(genera_plc.righe(M), mod, REGOLE)
        try:
            dati, n = c.inserisci_plc(pronti, prima=righe_salvate(f), doppi=x.get("doppi"), crea=lambda v, uscite, numero: genera_plc.genera(v, not x.get("stabile"), uscite=uscite, numero=numero, basi=basi_plc(), elenco=pronti, articoli=articoli_plc()))
        except GiaDisegnati as e:       # nothing is written: the page asks, then sends the request again with the answer
            return {"disegnati": e.args[0], "altri": e.args[1]}
        out = scrivi_copia(c, f, dati)
    t = salva_tabella_io(f, M)
    if x.get("base"):       # the changes read from Excel are now saved: the next reading starts from here
        fj = file_excel_plc(f)[1]
        mem = json.loads(fj.read_text(encoding="utf-8")) if fj.exists() else {}
        if mem.get("segno") == x["base"]["segno"]:
            scrivi_file(fj, json.dumps(dict(mem, base=x["base"]["base"]), ensure_ascii=False).encode("utf-8"))
    if cosa == "plc_salva":
        return {"messaggio": "Salvata in %s." % breve(t)}
    if cosa == "plc_inserisci":
        d = Controllo(out, c.con_standard)
        d.esegui()
        a, b = (collections.Counter(e[0] for e in z.esiti) for z in (c, d))
        r = ["Aggiornato %s: %d pagine PLC (%d moduli)." % (out.name, n["nuove"], n["moduli"])]
        if n["sostituite"]:
            r.append("Sostituite %d pagine PLC create in precedenza." % n["sostituite"])
        if n["ritoccate"]:
            r.append("Pagine ritoccate a mano, tenute e aggiornate solo nei testi: %s." % ", ".join(n["ritoccate"]))
        if n["di_prima"]:
            r.append("Moduli già disegnati con la disposizione di prima: pagine lasciate com'erano, aggiornate solo nei testi (%s). Per averli con quella nuova cancella le loro pagine in QElectroTech e inserisci di nuovo." % ", ".join(n["di_prima"]))
        r.append("Segnalazioni: errori da %d a %d, da verificare da %d a %d." % (a[ERR], b[ERR], a[ATT], b[ATT]))
        if n["collegate"]:
            r.append("Frecce di alimentazione collegate a quelle dello schema: %d." % n["collegate"])
        avvisi = []
        if n["da_fare"]:
            avvisi.append("Da sistemare a mano nelle pagine lasciate com'erano: %s." % "; ".join(n["da_fare"]))
        if n["rinumerati"] and any(GENERATA.match(z.titolo) for z in d.pagine):
            avvisi.append("Sono cambiati i numeri di alcuni fili: inserisci di nuovo le morsettiere.")
        if n["persi"]:
            avvisi.append("Frecce di rimando da ricollegare, il loro filo non c'è più nelle pagine PLC: %s." % ", ".join(n["persi"]))
        if n["fermi"]:
            avvisi.append("Non inseriti, perché già disegnati in pagine fatte a mano: %s. Le modifiche alla tabella per questi moduli vanno riportate a mano." % "; ".join(n["fermi"]))
        if n["doppi"]:
            avvisi.append("Moduli ora disegnati due volte, nelle pagine nuove e in quelle fatte a mano: %s. Sposta nelle pagine nuove quello che ti serve, poi cancella quelle a mano in QElectroTech." % "; ".join(n["doppi"]))
        if n["usate"]:
            avvisi.append("Sigla già usata da un altro simbolo: %s." % "; ".join(n["usate"]))
        return {"messaggio": " ".join(r), "avvisi": avvisi}
    pronti = genera_plc.prepara(genera_plc.righe(M), mod, REGOLE)
    P = genera_plc.genera(pronti, not x.get("stabile"), basi=basi_plc(), articoli=articoli_plc())
    out = accanto(f, "_plc.qet")
    if out.exists():
        scrivi_file(copia_di(out), out.read_bytes())
    scrivi_file(out, P.xml().encode("utf-8"))
    dubbi = sorted({b["c"]["Codice"] for g in pronti.values() for b in g.values() if "VERIF" in b["c"]["Fonte pin"]})
    return {"messaggio": "Creato %s: %d moduli, %d pagine. Tabella salvata in %s.%s" % (
        breve(out), len(M), len(P.pag), t.name, " Pin da verificare sul manuale: %s." % ", ".join(dubbi) if dubbi else "")}


def modifica_parametri(c, f, regole, scrivi):
    """Parameters tab: preview, or changes applied to the working copy."""
    mod, righe, avvisi = blocco.modifiche(c, regole)
    r = dict(righe=righe[:300], quanti=len(righe), avvisi=avvisi)
    if not scrivi:
        return r
    if not mod:
        raise ValueError("niente da cambiare con queste scelte")
    out = scrivi_copia(c, f, c._scrivi(mod))
    return dict(r, messaggio="Aggiornato %s: %d modifiche." % (out.name, len(righe)))


LATI = dict(sinistra="AlignLeft", destra="AlignRight", sopra="AlignTop", sotto="AlignBottom")       # side of the wire numbers, as QElectroTech writes it


def memoria_numeri(f):
    """(file, [[keys hidden together on a page]], {keys shown again by the program}) of the wire numbers of a diagram."""
    fj = accanto(f, "_numeri.json")
    try:
        d = json.loads(fj.read_text(encoding="utf-8"))
        return fj, [[str(k) for k in v] for v in d["nascosti"]], {str(k) for k in d.get("mostrati", [])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return fj, [], set()


def lato_progetto(c):
    """The side of the wire numbers set in the project (QElectroTech: project properties, new diagrams, conductors): the page starts from it.
    Without the setting QElectroTech uses right and below.
    """
    e = c.root.find("newdiagrams/conductors")
    e = {} if e is None else e
    return "sinistra" if e.get("vertical-alignment") == "AlignLeft" else "destra", "sopra" if e.get("horizontal-alignment") == "AlignTop" else "sotto"


def numeri_in_ordine(c, f, x, scrivi):
    """Wire numbers (Parameters tab), all in one go: hides the superfluous ones, shows again the ones that are missing, puts them beside their wire on the side asked for.
    Preview, or written in the diagram. <name>_numeri.json remembers which were hidden and which shown again: what the user then changes in QElectroTech stays as it is.
    """
    fj, memoria, mostrati = memoria_numeri(f)
    pag = blocco.pagine(x.get("pagine") or "", {p.folio for p in c.pagine})
    soli = [n for n in re.split(r"[,;\s]+", blocco.scelti(x.get("numeri")).upper()) if n]
    scelto = lambda n: blocco._filo_scelto(n, soli)
    tenuti = numeri_fili.rimostrati(c, memoria)
    tolti = {k for k in (numeri_fili.chiave(w[4]) for w in c.fili if w[4].get("displaytext") == "0") if k in mostrati}
    v = numeri_fili.doppi(c, num, lambda p: TITOLI_ESCLUSI.search(p.titolo), pag, scelto, tenuti, {k for z in memoria for k in z}, tolti)
    via, mostra = ([w for z in v for w in z[k]] for k in (3, 4))
    # the places are chosen on the numbers that will be visible. The PLC pages made by the program and not changed by hand are left out: they are already tidy
    d = Controllo(c.file, c.con_standard, c._scrivi({(w[4], "attr", "displaytext"): t for z, t in ((via, "0"), (mostra, "1")) for w in z})) if via or mostra else c
    elenchi, riepiloghi, canali, toccate = d.pagine_plc()
    nostre = (elenchi | riepiloghi | set(canali)) - toccate
    lati = (LATI.get(x.get("verticali") or ""), LATI.get(x.get("orizzontali") or ""))
    saltata, fissi = lambda p: p.i in nostre or TITOLI_ESCLUSI.search(p.titolo), []
    sposta = numeri_fili.fuori_posto(d, num, genera_plc.largo, saltata, pag, scelto, lati, fissi)
    # the side is also written in the wires, and in the pages for the ones still to be drawn
    mod, qui = {}, lambda p: not saltata(p) and (pag is None or p.folio in pag)
    dove = [w[4] for w in d.fili if qui(w[0]) and (not soli or scelto(num(w[1])))]
    if not soli:
        dove += [e for p in d.pagine if qui(p) for e in p.xml.findall("defaultconductor")] + ([] if pag is not None else d.root.findall("newdiagrams/conductors"))
    for nome, val in zip(("vertical-alignment", "horizontal-alignment"), lati):
        mod.update({(e, "attr", nome): val for e in dove if val and e.get(nome) != val})
    fili, nuovi = len({e for e, *_ in mod if e.tag == "conductor"}), any(e.tag != "conductor" for e, *_ in mod)
    per = {}
    riga = lambda p, n: per.setdefault((p.i, n), dict(pagina=p.folio, numero=n, nascondi=0, mostra=0, sposta=0, vicino=[]))
    for p, n, a, z, m in v:
        k = riga(p, n)
        k["nascondi"], k["mostra"] = k["nascondi"] + len(z), k["mostra"] + len(m)
        k["vicino"] += [" - ".join(s.sigla or s.pos for s in (c.simboli[e[0]] for e in w[2:4])) for w in a]
    for w, *_, s in sposta:
        k = riga(w[0], num(w[1]))
        k["sposta"] += 1
        if not k["nascondi"] and not k["mostra"]:
            k["vicino"].append(s.sigla or s.pos)
    righe = [dict(k, vicino=", ".join(k["vicino"][:6]) + (", ..." if len(k["vicino"]) > 6 else "")) for _, k in sorted(per.items())]
    r = dict(nascosti=len(via), mostrati=len(mostra), spostati=len(sposta), fili=fili, nuovi=nuovi, restano=len(fissi), tenuti=len(tenuti), tolti=len(tolti), gruppi=len(righe), righe=righe[:300],
             avvisi=["In questo schema è attiva l'opzione di QElectroTech \"un solo testo per potenziale\": spegnila, altrimenti decide QElectroTech quali numeri mostrare."]
             if any(e.get("onetextperfolio") == "1" for t in ("defaultconductor", "newdiagrams/conductors") for e in c.root.findall(t) + c.root.findall("diagram/" + t)) else [])
    if not scrivi:
        return r
    if not (via or mostra or sposta or mod):
        raise ValueError("i numeri dei fili sono già in ordine con queste scelte")
    for w, a, b, g, _ in [z for z in sposta if z[1] is not None] + [z for z in fissi if mod and z[0][4].get("userx") is None]:       # without a position they would follow the new side
        mod.update({(w[4], "attr", "userx"): "%g" % a, (w[4], "attr", "usery"): "%g" % b, (w[4], "attr", "rotation"): "%g" % g})
    out = scrivi_copia(c, f, d._scrivi(mod))
    if via or mostra:
        pagine = collections.defaultdict(list)
        for w in via:
            pagine[w[0].i].append(numeri_fili.chiave(w[4]))
        adesso = {numeri_fili.chiave(w[4]) for w in mostra}
        memoria = [k for k in ([k for k in z if k not in adesso] for z in memoria) if k] + list(pagine.values())
        scrivi_file(fj, json.dumps(dict(nascosti=memoria, mostrati=sorted((mostrati | adesso) - {numeri_fili.chiave(w[4]) for w in via}))).encode("utf-8"))
    return dict(r, messaggio="Aggiornato %s: %d numeri nascosti, %d rimessi visibili, %d spostati." % (out.name, len(via), len(mostra), len(sposta)))


def file_excel(f):
    """(Excel file, JSON with what it contained when it was exported) of the Parameters tab."""
    return accanto(f, "_parametri.xlsx"), accanto(f, "_parametri.json")


def cartella_di(p):
    """Folder to show to the user: from TOOLKIT_DATA on, or the name of the one of the diagram."""
    return breve(p).rsplit("/", 1)[0] if "/" in breve(p) else p.resolve().parent.name


def scrivi_excel(fx, c):
    """Writes the table, keeping a .bak of the previous one. Returns the mark that identifies this export."""
    if fx.exists():
        scrivi_file(copia_di(fx), fx.read_bytes())
    segno = secrets.token_hex(8)
    try:
        scrivi_file(fx, tabella_excel.scrivi_xlsx(c, segno))
    except PermissionError:
        raise ValueError("non riesco a scrivere la tabella: se è aperta in Excel, chiudila e riprova")
    return segno


def leggi_excel(file):
    """file: the table and its memory -> (bytes, sheets, memory). The memory says how the diagram was at export time: it is needed to know what the user changed."""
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
    """Starting values: after an "Undo" they go back to the previous ones, so the changes in the table can be applied again."""
    return next((s["base"] for s in reversed(mem["strati"]) if s["v"] == versione(c)), mem["strati"][-1]["base"])


def excel(cosa, x, c, f):
    """Parameters tab, Excel table: export, read (preview), apply to the working copy."""
    fx, fj = file_excel(f)
    if cosa == "excel_esporta":
        tabella_excel.non_aperta(fx)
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
        return {"messaggio": "Creata la tabella %s nella cartella %s. Modificala, salvala e poi premi \"Importa da Excel\"." % (fx.name, cartella_di(fx))}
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
    return dict(r, messaggio="Aggiornato %s: %d modifiche dalla tabella Excel." % (out.name, len(righe)))


def apri(p):
    """Opens a file or a folder with the program chosen on the computer."""
    if sys.platform == "win32":
        os.startfile(str(p))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def apri_qet(p):
    """Opens the diagram in QElectroTech even when .qet files are associated with this program."""
    if sys.platform.startswith("linux"):
        try:
            suo = subprocess.run(["xdg-mime", "query", "default", "application/x-qet-project"], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            suo = ""
        if "controlla-qet" in suo:
            flatpak = ["flatpak", "run", "org.qelectrotech.QElectroTech"]
            cmd = [shutil.which("qelectrotech")] if shutil.which("qelectrotech") else flatpak if shutil.which("flatpak") and not subprocess.run(
                ["flatpak", "info", flatpak[-1]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode else None
            if not cmd:
                raise ValueError("non trovo QElectroTech: apri tu il file %s" % p)
            subprocess.Popen(cmd + [str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return
    apri(p)


def apri_cartella(d):
    """Opens a folder, creating it if needed."""
    d.mkdir(exist_ok=True)
    apri(d)


def versione(c):
    """Fingerprint of the diagram shown: a page left behind cannot apply changes to a different diagram."""
    return hashlib.sha1(c.dati).hexdigest()[:12]


def confronta(cosa, x, stato, f):
    """Compare tab. x: {nome, dati (base64)} of another revision, or {originale}; prima = the other one is the older."""
    if cosa == "confronto_excel":
        if not stato.get("confronto"):
            raise ValueError("prima confronta due schemi")
        fx = accanto(f, "_confronto.xlsx")
        tabella_excel.non_aperta(fx)
        scrivi_excel(fx, confronto.fogli(stato["confronto"]))
        if x.get("apri", True):
            apri(fx)
        return {"messaggio": "Creata la tabella %s nella cartella %s. La colonna Fatto serve a spuntare i lavori." % (fx.name, cartella_di(fx))}
    try:
        if x.get("originale"):
            originale = coppia(f)[0]
            altro, nome = Controllo(originale), originale.name
        else:
            nome = x["nome"]
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "altro.qet"
                p.write_bytes(base64.b64decode(x["dati"]))
                altro = Controllo(p)
    except (OSError, ET.ParseError, ValueError) as e:
        raise ValueError("non riesco a leggere l'altro schema: %s" % e)
    altro.esegui()
    due = [(altro, nome), (stato["c"], stato["c"].file.name)]
    if not x.get("prima", True):
        due.reverse()
    stato["confronto"] = v = confronto.confronta(due[0][0], due[1][0], lambda t: bool(TITOLO_MORSETTIERE.search(t)), testo_html)
    return dict(righe=v, gruppi=confronto.GRUPPI, da=due[0][1], a=due[1][1])


def resta_campi(c, campi):
    """Bill of materials fields filled in on the page and not yet in the diagram."""
    r = {u: {k: x for k, x in v.items() if c.simboli[u].info.get(k, "").strip() != x} for u, v in campi.items() if u in c.simboli}
    return {u: v for u, v in r.items() if v}


def striscia(f, chiedi=True):
    """For the bar at the top: (which file is being worked on, buttons to go back and to open QET, warning to show below).
    chiedi: for a job of the previous versions, ask whether to tidy up its files.
    """
    h = html.escape
    originale, lavoro = coppia(f)
    old, c_e, avviso, b = vecchio(f), lavoro.exists(), "", ""
    if not old:
        torna = originale.exists() and (not c_e or lavoro.read_bytes() != originale.read_bytes())
        r = "Schema <b translate=no title=\"%s\">%s</b><br>" % (h(str(lavoro), True), h(lavoro.name)) + (
            "Se è aperto in QET, chiudilo prima di modificare qui." if originale.exists() else "Prima di modificare qui chiudilo in QET. L'originale viene conservato in TOOLKIT_DATA.")
    elif c_e:
        torna = True
        r = "Copia <b translate=no title=\"%s\">%s</b><br>Se è aperta in QET, chiudila prima di modificare qui." % (h(str(lavoro), True), h(lavoro.name))
        if originale.stat().st_mtime > lavoro.stat().st_mtime:
            avviso = "<p class=attenzione>L'originale è stato salvato dopo la copia: per partire da quello nuovo premi \"Riparti dall'originale\".</p>"
    else:
        torna = False
        r = "Originale <b translate=no>%s</b><br>Non viene mai toccato: la prima modifica crea una copia." % h(originale.name)
    if precedente(f).exists():
        b += "<button class='i i-annulla' id=cp_ann>Annulla ultima modifica</button>"
    if torna:
        b += "<button class='via i i-riparti' id=cp_rip title='Toglie tutte le modifiche. Si recuperano con Annulla ultima modifica.'>Riparti dall'originale</button>"
    b += "<button id=cp_nome data-nome=\"%s\" title='Rinomina lo schema e tutti i file collegati'>Rinomina</button>" % h(nome_lavoro(f), True)
    if old:
        passi, usato, nuovi = piano(f)
        if chiedi:
            avviso += "<div class=riq id=cp_dom><p><b>Vuoi mettere in ordine i file di questo lavoro?</b> Accanto resta solo lo schema <b translate=no>%s</b>, tutto il resto va nella cartella TOOLKIT_DATA. Non si cancella niente.</p>" % h(nome_lavoro(f) + ".qet")
            if usato.name != nome_lavoro(f) + ".qet":
                avviso += "<p>Prende questo nome la versione su cui stai lavorando: <b translate=no>%s</b></p>" % h(usato.name)
            if nuovi:
                avviso += "<p class=attenzione>Questi file sono più recenti di quello su cui stai lavorando e finirebbero in TOOLKIT_DATA/BACKUP: <b translate=no>%s</b></p>" % h(", ".join(p.name for p in nuovi))
            avviso += "<p>Prima chiudi lo schema in QElectroTech e le tabelle in Excel.</p><p class=att><button class=p data-ord=1>Metti in ordine</button><button data-ord=''>Lascia così</button></p></div>"
        else:
            b += "<button data-ord=1 title='Lascia accanto solo lo schema e sposta il resto nella cartella TOOLKIT_DATA. Non si cancella niente.'>Metti in ordine</button>"
    return r, b + "<button class='fine i i-apri' id=cp_qet title='Chiude QET Toolkit e apre %s in QElectroTech'>Chiudi e apri in QET</button>" % h(attivo(f).name, True), avviso


ALTRE = {}      # pages of the other programs started from here: {name: (address, [time of the last request])}


def vai_a(risposta, nome):
    """Starts, the first time, the "catalogo", "dati", "aggiorna" or "nuovo" page and sends the browser there."""
    if nome not in ALTRE:
        ALTRE[nome] = archivio.avvia() if nome == "catalogo" else avvia_dati() if nome == "dati" else aggiornamenti.avvia() if nome == "aggiorna" else nuovo_progetto.avvia(nuovo_progetto.cartella_documenti())
    risposta.send_response(302)
    risposta.send_header("Location", ALTRE[nome][0])
    risposta.send_header("Cache-Control", "no-store")
    risposta.send_header("Content-Length", "0")
    risposta.end_headers()


AZIONI_DATI = ("confronta_csv", "controlla_dati", "versione_dati", "salva_dati", "ripristina_dati", "apri_dati")


def azione_dati(cosa, x):
    """Requests of the tables editor, the same for the tab of a diagram and for the Data page."""
    if cosa == "confronta_csv":
        return dict(csv_da_confrontare(x["nome"], base64.b64decode(x["dati"])), ok=True)
    if cosa == "controlla_dati":
        return {"ok": True, "errori": errori_righe(x["nome"], x["righe"], 1) if x["nome"] in SCHEMI else []}
    if cosa == "versione_dati":
        return {"ok": True, "righe": versione_dati(x["nome"], x["file"])}
    if cosa == "apri_dati":
        PERSONALE.mkdir(exist_ok=True)
        apri_cartella(PERSONALE)
        return {"ok": True, "cartella": str(PERSONALE)}
    if cosa == "salva_dati":
        salva_tabella(x["nome"], x["righe"])
    else:
        ripristina_tabella(x["nome"])
    GIRO[0] += 1
    return {"ok": True}


PAGINA_DATI = """<!DOCTYPE html><html lang=it><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Gestione dati</title>__LINGUA__
<link rel=icon href='__ICONA__'><style>__CSS__</style>__TESTATA____CORPO__<script>const T=__T__,D=__DATI__,el=i=>document.getElementById(i),q=(s,e=document)=>[...e.querySelectorAll(s)];
const esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
async function invia(p,d){try{return await(await fetch('/'+T+'/'+p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)})).json()}catch(_){return{ok:false,errore:'Il programma non risponde: riavvialo.'}}}
function esito(id,tono,titolo,testo){const e=el(id);e.className='esito '+tono;q('b',e)[0].textContent=titolo;q('.tx span',e)[0].textContent=testo||''}
setInterval(()=>invia('vivo',{}),20000);
__JS_DATI__</script></html>"""


def avvia_dati():
    """Starts the page with all the tables. Returns (address, [time of the last request])."""
    gettone, ultimo = secrets.token_urlsafe(16), [time.time()]

    class Pagina_dati(http.server.BaseHTTPRequestHandler):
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
            pezzi = dict(LINGUA=lingua.script(), ICONA=stile.icona(), CSS=CSS, TESTATA=stile.testata("Gestione dati", "Tabelle e regole del programma, valide per tutti gli schemi."), T=json.dumps(gettone),
                         CORPO=HTML_DATI.replace("<div id=vg hidden>", "<div id=vg>"), JS_DATI=JS_DATI, DATI=json.dumps({"giro": GIRO[0], "cartella": str(PERSONALE), "dati": dati_pagina()}).replace("<", "\\u003c"))
            self._invia(re.sub("__(%s)__" % "|".join(pezzi), lambda m: pezzi[m.group(1)], PAGINA_DATI), "text/html")

        def do_POST(self):
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            cosa = self.path.rsplit("/", 1)[1]
            try:
                x = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                r = {"ok": True, "giro": GIRO[0]} if cosa == "vivo" else azione_dati(cosa, x) if cosa in AZIONI_DATI else {"ok": False, "errore": "richiesta sconosciuta"}
            except Exception as e:
                r = {"ok": False, "errore": str(e)}
            self._invia(json.dumps(r), "application/json")

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pagina_dati)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/%s/" % (s.server_port, gettone), ultimo


def cambia_lingua(corpo):
    """Language chosen at the top right of the page."""
    lingua.scegli(json.loads(corpo)["l"])
    return {"ok": True}


def in_uso(ultimo):
    """Is any page still open? Each one gives a sign of life every 20-30 seconds."""
    return time.time() - max([ultimo[0]] + [u[0] for _, u in ALTRE.values()]) < 180


HTML_RETE = "<div class=rete><small>Serve internet</small><button class='i i-giu' id=u title='Cerca e scarica le versioni nuove di QElectroTech'>Aggiorna QElectroTech</button></div>"
PAGINA_AVVIO = """<!DOCTYPE html><html lang=it><meta charset=utf-8><meta name=viewport content='width=device-width'><title>QET Toolkit</title>__LINGUA__
<link rel=icon href='__ICONA__'><style>__CSS__
body{max-width:1000px}.avvio{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:16px;margin:18px 0}.avvio .riq{margin:0;padding:22px}.avvio button{font-size:1.125rem;padding:14px 20px;width:100%}#m:not(:empty){background:var(--es);color:var(--t);border-radius:12px;padding:14px 20px}#m.errore{color:var(--e)}.rete{display:grid;gap:4px;justify-items:center}.rete small{font-size:.75rem;color:#d5efec}</style>
__TESTATA__<h2 class=tit>Da dove vuoi partire?</h2>
<div class=avvio><div class=riq><button class="p i i-schema" id=s>Apri uno schema</button><p>PLC, morsettiere, parametri, distinta, controllo. Una copia dell'originale resta sempre da parte.</p></div>
<div class=riq><button class="i i-piu" id=n>Nuovo progetto</button><p>Crea uno schema nuovo con la copertina già compilata.</p></div>
<div class=riq><button class="i i-distinta" id=k>Apri il catalogo</button><p>Cerca, modifica e aggiungi i codici dei materiali.</p></div>
<div class=riq><button class="i i-dati" id=g>Gestione dati</button><p>Moduli PLC, termiche, fusibili, impostazioni, copertina e le altre tabelle del programma.</p></div></div><p id=m role=status></p>
<script>const el=i=>document.getElementById(i);el('n').onclick=()=>open('nuovo');el('k').onclick=()=>open('catalogo');el('g').onclick=()=>open('dati');if(el('u'))el('u').onclick=()=>open('aggiorna');
el('s').onclick=async()=>{el('s').disabled=true;el('m').className='';el('m').textContent='Scegli il file nella finestra che si è aperta. Se non la vedi, è dietro al browser.';
 try{const r=await(await fetch('scegli',{method:'POST'})).json();if(r.url){el('m').textContent='Apro lo schema...';location.href=r.url;return}el('m').className=r.errore?'errore':'';el('m').textContent=r.errore||'Nessuno schema scelto.'}
 catch(e){el('m').className='errore';el('m').textContent='Il programma non risponde: riavvialo.'}el('s').disabled=false};
addEventListener('pageshow',()=>{el('s').disabled=false;el('m').textContent=''});setInterval(()=>fetch('vivo',{method:'POST'}).catch(()=>{}),30000)</script></html>"""


def avvio(standard=False):
    """Program opened without a diagram: page with diagram, new project and catalogue.
    The file dialog is opened by the main thread, as tkinter requires on Windows.
    """
    gettone, ultimo, chiede, risposta = secrets.token_urlsafe(16), [time.time()], threading.Event(), queue.Queue()
    occupato = threading.Lock()

    class Pagina_avvio(http.server.BaseHTTPRequestHandler):
        """Local web server of the start page. The random token in the address keeps other programs and sites out."""
        def log_message(self, *a):
            pass

        def _ok(self):
            """Accepts only requests for this computer that contain the token."""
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
            nome = self.path.rsplit("/", 1)[1]
            if nome in ("nuovo", "catalogo", "dati") or nome == "aggiorna" and aggiornamenti:
                return vai_a(self, nome)
            self._invia(PAGINA_AVVIO.replace("__CSS__", CSS).replace("__TESTATA__", stile.testata(NOME, VERSIONE, HTML_RETE if aggiornamenti and aggiornamenti.DISPONIBILE else "")).replace("__ICONA__", stile.icona()).replace("__LINGUA__", lingua.script(True)), "text/html")

        def do_POST(self):
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            r = {}
            if self.path.endswith("/lingua"):
                r = cambia_lingua(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
            elif self.path.endswith("/scegli"):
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
    print(T("Pagina di avvio:"), url, flush=True)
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
    """Saves the static report."""
    out = accanto(f, RAPPORTO)
    scrivi_file(out, rapporto(c, f.stem).encode("utf-8"))
    return out


def servi(c, f, mostra=webbrowser.open):
    """Local page, visible only from this computer, with the buttons that apply the corrections. Ends when no page is open any more."""
    gettone, ultimo = secrets.token_urlsafe(16), [time.time()]
    f = principale(f)
    file_m = accanto(f, "_lavoro.json")

    def leggi_mors():
        """Work saved in <name>_lavoro.json: ({strip: choices}, bill of materials fields)."""
        try:
            v = json.loads(file_m.read_text(encoding="utf-8"))
            return {m["nome"]: m for m in v["m"]}, v.get("campi") or {}
        except (OSError, ValueError, KeyError, TypeError):
            return {}, {}

    def non_ordinare():
        """Did the user answer that the files of this old job stay as they are?"""
        try:
            return json.loads(file_m.read_text(encoding="utf-8")).get("ordina") is False
        except (OSError, ValueError, AttributeError):
            return False

    def salva_lavoro(d, no=None):
        """Writes <name>_lavoro.json, keeping the answer about tidying up."""
        no = non_ordinare() if no is None else no
        scrivi_file(file_m, json.dumps(dict(d, ordina=False) if no else d, ensure_ascii=False).encode("utf-8"))

    def dati_mors(c):
        """Everything the script of the page needs, sent as JSON."""
        zero = c.morsettiere_iniziali()
        mors, campi = leggi_mors()
        return dict(punti=c.punti, pos=c.posizioni(), zero=zero, m=c.morsettiere_iniziali(mors), senza=SENZA_NOME, dist=c.componenti(), quanti=[len(c.pagine), len(c.simboli), len(c.fili)], dati=dati_pagina(False), giro=GIRO[0], cartella=str(PERSONALE), quadro=REGOLE["posizioni_quadro"], plc=plc_pagina(f), testi=dict(par=blocco.PARAMETRI, ora=blocco.attuali(c), colori=[T(x) for x in blocco.COLORI]), v=versione(c),
                    campi=resta_campi(c, campi))
    stato = {"c": c, "giro": GIRO[0]}

    class Pagina_web(http.server.BaseHTTPRequestHandler):
        """Local web server of the main page: GET gives the page, POST does one action and answers {"ok": ..., "errore": ...}."""
        def log_message(self, *a):
            pass

        def _ok(self):
            """Accepts only requests for this computer that contain the token."""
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
            """The page. The diagram is read again when the file changed on disk, e.g. it was saved in QET."""
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            nome = self.path.rsplit("/", 1)[1]
            if nome in ("catalogo", "dati"):
                return vai_a(self, nome)
            vuole = self.path.endswith("?standard=1")
            try:
                cambiato = stato["c"].file != attivo(f) or attivo(f).read_bytes() != stato["c"].dati
            except OSError:
                cambiato = True
            # read the file again only when needed: checking a large diagram takes a second or two
            if cambiato or stato["c"].con_standard != vuole or stato["giro"] != GIRO[0]:
                try:
                    giro = GIRO[0]
                    n = Controllo(attivo(f), vuole)
                    n.esegui()
                    stato["c"], stato["giro"] = n, giro
                except (OSError, ET.ParseError, ValueError) as e:
                    return self._invia("Non riesco a rileggere lo schema: %s" % e, "text/plain", 500)
            self._invia(rapporto(stato["c"], f.stem, gettone, dati_mors(stato["c"]), striscia(f, not non_ordinare())), "text/html")

        def do_POST(self):
            """One action of the page: the last part of the address is its name, the body its data in JSON."""
            nonlocal f, file_m
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            cosa = self.path.rsplit("/", 1)[1]
            corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                # these actions depend on the diagram shown: refuse them if the file changed in the meantime
                if cosa in ("applica", "blocco_prova", "blocco_scrivi", "numeri_prova", "numeri_scrivi", "plc_inserisci", "excel_esporta", "excel_leggi", "excel_scrivi") and self.headers.get("X-Versione") != versione(stato["c"]):
                    raise ValueError("questa pagina non è aggiornata: ricaricala e riprova")
                if cosa == "vivo":
                    r = {"giro": GIRO[0]}
                elif cosa == "lingua":
                    r = cambia_lingua(corpo)
                elif cosa in ("annulla", "riparti"):
                    r = {"ok": True, "messaggio": ripristina(f, cosa)}
                elif cosa == "rinomina":
                    f, n = rinomina(f, str(json.loads(corpo)["nome"]))
                    file_m = accanto(f, "_lavoro.json")
                    stato.pop("confronto", None)
                    r = {"ok": True, "messaggio": "Il lavoro ora si chiama %s. File rinominati: %d." % (nome_lavoro(f), n)}
                elif cosa == "ordina":
                    if json.loads(corpo).get("si"):
                        f, n = riordina(f)
                        file_m = accanto(f, "_lavoro.json")
                        stato.pop("confronto", None)
                        r = {"ok": True, "messaggio": "File in ordine: lo schema è %s, gli altri sono in TOOLKIT_DATA. File spostati: %d." % (f.name, n)}
                    else:
                        m, campi = leggi_mors()
                        salva_lavoro({"m": list(m.values()), "campi": campi}, True)
                        r = {"ok": True, "messaggio": "I file restano come sono. Per cambiare idea premi \"Metti in ordine\" in alto."}
                elif cosa == "parola":
                    w = json.loads(corpo)["parola"].strip().lower()
                    PERSONALE.mkdir(exist_ok=True)
                    with open(file_personale("parole_personali.txt"), "a", encoding="utf-8") as d:
                        d.write(w + "\n")
                    GIRO[0] += 1
                    r = {"ok": True, "giro": GIRO[0]}
                elif cosa == "applica":
                    x = json.loads(corpo)
                    r = {"ok": True, "messaggio": applica(stato["c"], f, x)}
                    if x.get("m"):
                        salva_lavoro({"m": x["m"], "campi": leggi_mors()[1]})
                elif cosa == "stato":
                    salva_lavoro(json.loads(corpo))
                    r = {"ok": True}
                elif cosa == "cerca":
                    v, n = cerca_catalogo(str(json.loads(corpo).get("t", "")))
                    r = {"ok": True, "voci": v, "trovate": n, "totale": len(catalogo(True)), "esempio": not file_personale("catalogo.csv").exists()}
                elif cosa == "preferito":
                    x = json.loads(corpo)
                    archivio.segna_preferito(x["codice"], bool(x.get("si")))
                    r = {"ok": True}
                elif cosa == "cataloga":
                    r = {"ok": True, "aggiunte": aggiungi_catalogo(json.loads(corpo)["righe"])}
                elif cosa in AZIONI_DATI:
                    r = azione_dati(cosa, json.loads(corpo))
                elif cosa == "posizione_quadro":
                    r = {"ok": True, "messaggio": posizione_quadro(json.loads(corpo)["p"])}
                    GIRO[0] += 1
                elif cosa == "chiudi_qet":
                    apri_qet(attivo(f))
                    stato["fine"] = True
                    r = {"ok": True, "messaggio": "Apro %s in QElectroTech." % attivo(f).name}
                elif cosa in ("confronta", "confronto_excel"):
                    r = dict(confronta(cosa, json.loads(corpo), stato, f), ok=True)
                elif cosa in ("plc_preferito", "plc_preferiti", "plc_leggi", "plc_nuovo", "plc_controlla", "plc_testo", "plc_excel", "plc_excel_leggi", "plc_salva", "plc_crea", "plc_inserisci"):
                    r = dict(plc(cosa, json.loads(corpo), f, stato["c"]), ok=True)
                elif cosa in ("blocco_prova", "blocco_scrivi"):
                    r = dict(modifica_parametri(stato["c"], f, json.loads(corpo)["r"], cosa == "blocco_scrivi"), ok=True)
                elif cosa in ("numeri_prova", "numeri_scrivi"):
                    r = dict(numeri_in_ordine(stato["c"], f, json.loads(corpo), cosa == "numeri_scrivi"), ok=True)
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

    # port 0 = any free port; only this computer can connect
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pagina_web)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/%s/" % (s.server_port, gettone)
    print(T("Pagina delle correzioni:"), url)
    print(T("Il programma si chiude da solo dopo che chiudi la pagina (oppure Ctrl+C)."), flush=True)
    mostra(url)
    try:
        while in_uso(ultimo):
            time.sleep(1)
            if stato.get("fine"):       # "Close and open in QET": only the other pages still open are kept alive
                ultimo[0] = 0
    except KeyboardInterrupt:
        pass


def correggi_tabella_io(c, f, scelte):
    """The words corrected in the diagram are corrected in the descriptions of the I/O table too, or the next PLC pages would bring the old ones back. Number of descriptions changed."""
    parole = {w: scelte[p["id"]] for p in c.proposte if p["id"] in scelte and isinstance(p["modifiche"], list) for *_, w in p["modifiche"] if w}
    t = file_tabella_io(f)
    if not parole or not t.exists():
        return 0
    M, n = plc_leggi(t.read_bytes()), 0
    # all together, the longest first, so that a corrected word is not corrected again
    cerca = re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(re.escape(w) for w in sorted(parole, key=len, reverse=True)))
    for m in M:
        for g in m["gruppi"]:
            for k in g["canali"]:
                des = cerca.sub(lambda z: parole[z.group()], k.get("des") or "")
                if des != (k.get("des") or ""):
                    k["des"], n = des, n + 1
    if n:
        salva_tabella_io(f, M)
    return n


def rinnova_firme(c, dati, scelte):
    """A PLC page where only words were corrected is not one changed by hand: it gets the fingerprint of its new texts. Any other change keeps the old one. dati: the corrected bytes."""
    _, _, canali, toccate = c.pagine_plc()
    parole = {p["id"]: scelte[p["id"]] for p in c.proposte if p["id"] in scelte and isinstance(p["modifiche"], list)}
    pulite = set(canali) - toccate
    if not parole or not pulite:
        return dati
    d, solo = Controllo(c.file, c.con_standard, dati), Controllo(c.file, c.con_standard, c.correggi(parole))
    mod = {}
    for i in pulite:
        w = pagine_plc.firma(d, i, num, testo_html)
        if w != pagine_plc.firma(c, i, num, testo_html) and w == pagine_plc.firma(solo, i, num, testo_html):
            mod.update({(e, "testo", None): w for s in pagine_plc.portatori(d, i) for e in s.xml.iter("elementInformation") if e.get("name") == pagine_plc.DISEGNO and e.text})
    return d._scrivi(mod) if mod else dati


def applica(c, f, richiesta):
    """Applies the choices of the page (corrections, moved wires, fields, terminal strip pages) and returns the message to show."""
    scelte = {int(k): v for k, v in richiesta.get("scelte", {}).items() if v.strip()}
    mors = richiesta.get("m") or []
    if mors:
        c.punti = c.punti_morsettiera(mors)
    spostati = {u: m["nome"] for m in mors for b in m["blocchi"] for l in b for u in l["p"]
                if u in c.punti and c.punti[u]["m"] != m["nome"] and m["nome"] != SENZA_NOME}
    dati, pagine = rinnova_firme(c, c.correggi(scelte, spostati, richiesta.get("campi")), scelte), 0
    lista = [m for m in mors if m["nome"] in richiesta.get("disegna", [])]
    # the drawings are added to the already corrected bytes, so everything ends up in a single copy
    if lista:
        dati, pagine = c.aggiungi_pagine(dati, lista)
    out = scrivi_copia(c, f, dati)
    try:
        n = correggi_tabella_io(c, f, scelte)
        in_tabella = "\nCorretta anche la tabella I/O della scheda PLC (descrizioni: %d)." % n if n else ""
    except (OSError, ValueError, KeyError, genera_plc.Errore):
        in_tabella = "\nNon sono riuscito a correggere anche la tabella I/O della scheda PLC: correggi lì le descrizioni, o torneranno come prima."
    # check the result again: the message tells how the findings changed
    d = Controllo(out, c.con_standard)
    d.esegui()
    n, v = (collections.Counter(e[0] for e in z.esiti) for z in (d, c))
    fatto = [(len(scelte), "correzione", "correzioni"), (len(spostati), "filo spostato", "fili spostati"),
             (sum(len(v) for v in (richiesta.get("campi") or {}).values()), "campo di distinta", "campi di distinta"),
             (pagine, "pagina di morsettiera inserita in fondo allo schema", "pagine di morsettiera inserite in fondo allo schema")]
    r = "Aggiornato %s: %s." % (out.name, ", ".join("%d %s" % (k, a if k == 1 else b) for k, a, b in fatto if k) or "tolte le pagine di prima")
    if lista:
        r += " Le trovi qui: %s." % ", ".join("pag. %s" % p.folio for p in d.pagine[-pagine:])
    return r + " Segnalazioni: errori da %d a %d, da verificare da %d a %d." % (v[ERR], n[ERR], v[ATT], n[ATT]) + in_tabella


def scegli_windows(titolo):
    """The file dialog of Windows, which needs no tkinter: the reduced Python of the ready-to-use folder has none."""
    import ctypes
    from ctypes import wintypes as w

    class Richiesta(ctypes.Structure):      # OPENFILENAMEW
        _fields_ = [("lStructSize", w.DWORD), ("hwndOwner", w.HWND), ("hInstance", w.HINSTANCE), ("lpstrFilter", w.LPCWSTR),
                    ("lpstrCustomFilter", w.LPWSTR), ("nMaxCustFilter", w.DWORD), ("nFilterIndex", w.DWORD), ("lpstrFile", w.LPWSTR),
                    ("nMaxFile", w.DWORD), ("lpstrFileTitle", w.LPWSTR), ("nMaxFileTitle", w.DWORD), ("lpstrInitialDir", w.LPCWSTR),
                    ("lpstrTitle", w.LPCWSTR), ("Flags", w.DWORD), ("nFileOffset", w.WORD), ("nFileExtension", w.WORD),
                    ("lpstrDefExt", w.LPCWSTR), ("lCustData", w.LPARAM), ("lpfnHook", w.LPVOID), ("lpTemplateName", w.LPCWSTR),
                    ("pvReserved", w.LPVOID), ("dwReserved", w.DWORD), ("FlagsEx", w.DWORD)]
    u, c = ctypes.WinDLL("user32"), ctypes.WinDLL("comdlg32")
    u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
    u.CreateWindowExW.restype, u.DestroyWindow.argtypes, u.SetForegroundWindow.argtypes = w.HWND, [w.HWND], [w.HWND]
    c.GetOpenFileNameW.argtypes, c.GetOpenFileNameW.restype = [ctypes.POINTER(Richiesta)], w.BOOL
    # hidden owner kept on top, or the dialog opens behind the browser
    sopra = u.CreateWindowExW(0x8, "STATIC", titolo, 0x80000000, 0, 0, 0, 0, None, None, None, None)
    u.SetForegroundWindow(sopra)
    nome = ctypes.create_unicode_buffer(32768)
    r = Richiesta(lStructSize=ctypes.sizeof(Richiesta), hwndOwner=sopra, lpstrFilter="QElectroTech (*.qet)\0*.qet\0",
                  lpstrFile=ctypes.cast(nome, w.LPWSTR), nMaxFile=len(nome), lpstrTitle=titolo,
                  Flags=0x81808)            # explorer style, the file and its folder exist, the current folder does not change
    try:
        return nome.value if c.GetOpenFileNameW(ctypes.byref(r)) else ""
    finally:
        u.DestroyWindow(sopra)


def scegli():
    """Dialog to choose the diagram: zenity on Linux, the one of Windows, tkinter elsewhere. "" if nothing is chosen."""
    if sys.platform == "win32":
        try:
            return scegli_windows(T("Scegli lo schema"))
        except (AttributeError, OSError):
            pass
    try:
        r = subprocess.run(["zenity", "--file-selection", "--title=" + T("Scegli lo schema"), "--file-filter=*.qet"], capture_output=True, text=True)
        return r.stdout.strip()
    except OSError:
        pass
    try:
        import tkinter
        from tkinter import filedialog
        w = tkinter.Tk()
        w.withdraw()
        w.attributes("-topmost", True)
        return filedialog.askopenfilename(title=T("Scegli lo schema"), filetypes=[("QElectroTech", "*.qet")])
    except Exception:
        return ""


def errore(t):
    """Shows the error in a window, if possible, and ends the program."""
    t = T(t)
    try:
        subprocess.run(["zenity", "--error", "--no-markup", "--text=" + t])
    except OSError:
        pass
    sys.exit(t)


def installa():
    """Linux: adds the program to the applications menu and to "Open with" on .qet files."""
    d = Path.home() / ".local/share/applications"
    d.mkdir(parents=True, exist_ok=True)
    io = str(Path(__file__).resolve()).replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    (d / "controlla-qet.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=QET Toolkit\nComment=%s\n"
        "Exec=python3 \"%s\" %%f\nIcon=%s\nTerminal=false\nMimeType=application/x-qet-project;\nCategories=Office;\n" % (T("Strumenti per gli schemi QElectroTech: PLC, morsettiere, parametri, distinta, controllo"), io, QUI / "immagini/icona.svg"), encoding="utf-8")
    print(T("Fatto: cerca \"QET Toolkit\" tra le applicazioni. Se sposti la cartella, ripeti questo comando."))


VERSIONE = "2.8.2"      # also the name of the release on GitHub
AIUTO_IT = """Controllo e correzione di uno schema QElectroTech (.qet). Linux e Windows.

Uso:   python3 controlla_qet.py schema.qet
       python3 controlla_qet.py                      (pagina di avvio: apri uno schema, nuovo progetto, catalogo)
       python3 controlla_qet.py schema.qet --rapporto (solo rapporto, senza correzioni)

Le modifiche scelte aggiornano lo schema. Prima della prima modifica l'originale viene messo in
TOOLKIT_DATA/ORIGINALE/<nome>_ORIGINALE.qet e non viene MAI più toccato. In TOOLKIT_DATA vanno anche tabelle e rapporti.
Serve solo Python 3.8 o successivo, nessuna libreria da installare.
La cartella dati e il file dizionario_it_en.txt.gz devono stare nella stessa cartella di questo programma."""
AIUTO = """Checks and edits a QElectroTech diagram (.qet). Linux and Windows.

Usage:  python3 controlla_qet.py diagram.qet
        python3 controlla_qet.py                        (start page: open a diagram, new project, catalogue)
        python3 controlla_qet.py diagram.qet --rapporto (report only, no corrections)
        python3 controlla_qet.py diagram.qet --stampa   (findings in the terminal)
        python3 controlla_qet.py --installa             (Linux: adds the program to the applications menu)

The changes you choose update the diagram. Before the first one the original is put in
TOOLKIT_DATA/ORIGINALE/<name>_ORIGINALE.qet and is NEVER touched again. Tables and reports are in TOOLKIT_DATA too.
Only Python 3.8 or later is needed, there is nothing to install."""


def aiuto():
    """Text of --help in the language in use."""
    return "%s %s\n%s" % (NOME, VERSIONE, AIUTO_IT if lingua.lingua() == "it" else AIUTO)


def main():
    """Command line."""
    for u in (sys.stdout, sys.stderr):
        if hasattr(u, "reconfigure"):
            u.reconfigure(errors="replace")
    if "--help" in sys.argv or "-h" in sys.argv:
        print(aiuto())
        return None
    if "--version" in sys.argv:
        print(NOME, VERSIONE)
        return None
    if "--installa" in sys.argv:
        return installa()
    try:
        carica_regole()
    except ValueError as e:
        errore("Dati non validi in %s. Correggi il file, oppure toglilo dalla cartella personale per tornare ai valori di partenza." % e)
    segna_partenza()
    if (QUI / "regole.json").exists():
        print(T("Nota: regole.json non è più usato, i valori ora stanno nelle cartelle dati e personale."))
    nomi = [a for a in sys.argv[1:] if not a.startswith("--")]
    strane = [a for a in sys.argv[1:] if a.startswith("--") and a not in ("--stampa", "--rapporto", "--standard")]
    if strane:
        sys.exit("%s\n\n%s" % (T("Opzione sconosciuta: %s" % " ".join(strane)), aiuto()))
    solo_rapporto = "--stampa" in sys.argv or "--rapporto" in sys.argv
    if not nomi and not solo_rapporto:
        return avvio("--standard" in sys.argv)
    f = nomi[0] if nomi else scegli()
    if not f:
        sys.exit(T("Nessuno schema scelto.") + "\n\n" + aiuto())
    f = Path(os.path.abspath(f))
    print(T("Controllo %s..." % f.name), flush=True)
    if not solo_rapporto:
        f = attivo(f)
        print(T("Lavoro su %s" % f.name), flush=True)
    try:
        c = Controllo(f, "--standard" in sys.argv)
    except (OSError, ET.ParseError, ValueError) as e:
        errore("Non riesco a leggere %s: %s" % (f, e))
    c.esegui()
    out = scrivi_rapporto(c, f)
    n = collections.Counter(e[0] for e in c.esiti)
    print(T("Errori: %d   Da verificare: %d   Informazioni: %d" % (n[ERR], n[ATT], n[INFO])))
    print(T("Rapporto:"), out)
    for t in c.note:
        print(T(t))
    if "--stampa" in sys.argv:
        for e in c.esiti:
            print(" | ".join(map(T, e)))
    elif "--rapporto" in sys.argv:
        webbrowser.open(out.resolve().as_uri())
    else:
        servi(c, f)


if __name__ == "__main__":
    main()
