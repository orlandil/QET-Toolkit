"""Where the files of a job are. Used by controlla_qet.py.

Next to the user there is only the diagram, <name>.qet, always the latest version. Everything else is in TOOLKIT_DATA:
    ORIGINALE      <name>_ORIGINALE.qet: the diagram as it was before the first change, never written again
    BACKUP         <name>_PRECEDENTE.qet, for "Undo last change", and the previous tables
    PLC            I/O table and PLC pages made as a separate file
    EXCEL          the Excel tables
    RAPPORTI       the check report
    DATI_INTERNI   what the program needs to remember
More diagrams of the same folder share it: every file begins with the name of its diagram.

Before version 2.2.0 everything was next to the diagram and the changes went into <name>_controllo.qet. Those jobs keep
working as they are until the user accepts to have them tidied up (riordina).
"""
import re
from pathlib import Path

import tabella_excel

CARTELLA = "TOOLKIT_DATA"
CODA = "_controllo"           # working copy of the old layout: <name>_controllo.qet
ORIGINALE, PRECEDENTE, RAPPORTO = "_ORIGINALE.qet", "_PRECEDENTE.qet", "_rapporto.html"
POSTI = {ORIGINALE: "ORIGINALE", PRECEDENTE: "BACKUP", RAPPORTO: "RAPPORTI",
         "_tabella_io.csv": "PLC", "_plc.qet": "PLC",
         "_tabella_io.xlsx": "EXCEL", "_parametri.xlsx": "EXCEL", "_confronto.xlsx": "EXCEL",
         "_lavoro.json": "DATI_INTERNI", "_numeri.json": "DATI_INTERNI", "_tabella_io.json": "DATI_INTERNI", "_parametri.json": "DATI_INTERNI"}
# the files that tell a job already begun: reports and separate PLC files are not enough
PROVE = [k for k in POSTI if k not in (RAPPORTO, "_plc.qet", "_confronto.xlsx")]
# old layout: what may follow the name of a job
DEL_LAVORO = re.compile(r"(_controllo)*(\.qet|\.bak|\.html|-backups)|_plc\.(qet|bak)|_(lavoro|numeri)\.json|_(tabella_io|parametri|confronto)\.(csv|json|bak|xlsx|xlsx\.bak)")


def _iniziato(cartella, nome):
    """Does TOOLKIT_DATA already hold files of this job?"""
    return any((cartella / CARTELLA / POSTI[k] / (nome + k)).exists() for k in PROVE)


def _spoglia(nome):
    """The name without the "_controllo" at the end."""
    while nome.endswith(CODA) and nome != CODA:
        nome = nome[:-len(CODA)]
    return nome


def _lavoro(f):
    """(folder of the diagram, name of the job, is it in the old layout?). f can be any .qet of the job."""
    f = Path(f)
    if f.parent.parent.name == CARTELLA:        # the original or the previous version, opened from inside TOOLKIT_DATA
        for k in (ORIGINALE, PRECEDENTE):
            if f.parent.name == POSTI[k] and f.name.endswith(k) and f.name != k:
                return f.parent.parent.parent, f.name[:-len(k)], False
    nome = _spoglia(f.stem)
    if _iniziato(f.parent, nome):       # here a "_controllo" is only part of the name of another diagram
        return f.parent, f.stem, False
    if _iniziato(f.parent, f.stem):
        return f.parent, f.stem, False
    vecchi = [CODA + ".qet", CODA + ".bak"] + [k for k in PROVE if k not in (ORIGINALE, PRECEDENTE)]
    vecchio = f.stem != nome or any((f.parent / (nome + k)).exists() for k in vecchi)
    return f.parent, nome, vecchio


def vecchio(f):
    """Is the job still in the old layout, with all its files next to the diagram?"""
    return _lavoro(f)[2]


def nome(f):
    """Name of the job."""
    return _lavoro(f)[1]


def accanto(f, coda):
    """File of the job that ends with coda, in its folder of TOOLKIT_DATA; next to the diagram in the old layout."""
    cartella, n, old = _lavoro(f)
    if old:
        return cartella / (n + (CODA + ".html" if coda == RAPPORTO else coda))
    return cartella / CARTELLA / POSTI[coda] / (n + coda)


def copia_di(p):
    """Where the previous version of a table goes: BACKUP, or next to it in the old layout."""
    q = p.with_name(p.name + ".bak" if p.suffix == ".xlsx" else p.stem + ".bak")
    return p.parent.parent / "BACKUP" / q.name if p.parent.parent.name == CARTELLA else q


def breve(p):
    """Path to show to the user: from TOOLKIT_DATA on, or only the name."""
    return "/".join(p.parts[-3:]) if p.parent.parent.name == CARTELLA else p.name


def coppia(f):
    """(original, diagram being worked on). In the new layout the original is there only after the first change."""
    f = Path(f)
    cartella, n, old = _lavoro(f)
    if not old:
        return accanto(f, ORIGINALE), f if f.parent == cartella else cartella / (n + ".qet")
    if f.stem.endswith(CODA) and f.with_name(f.stem[:-len(CODA)] + f.suffix).exists():
        return f.with_name(f.stem[:-len(CODA)] + f.suffix), f
    return f, f.with_name(f.stem + CODA + ".qet")


def attivo(f):
    """The file to read: the one being worked on, or the original when the other is not there."""
    originale, lavoro = coppia(f)
    return lavoro if lavoro.exists() or not originale.exists() else originale


def principale(f):
    """The path that stands for the job in the program."""
    originale, lavoro = coppia(f)
    return originale if vecchio(f) else lavoro


def precedente(f):
    """The version before the last change."""
    return coppia(f)[1].with_suffix(".bak") if vecchio(f) else accanto(f, PRECEDENTE)


def _sposta(passi, rinominando):
    """Renames the files (from, to), all or none: if one fails, those already done go back."""
    liberi = set()
    for a, b in passi:
        if a.suffix == ".xlsx":
            tabella_excel.non_aperta(a)
        if b.exists() and b not in liberi and not b.samefile(a):
            if rinominando:
                raise ValueError("esiste già %s: scegli un altro nome" % b.name)
            raise ValueError("esiste già %s: spostalo e riprova" % breve(b))
        liberi.add(a)
    fatti, nuove = [], []
    try:
        for a, b in passi:
            for d in (b.parent.parent, b.parent):
                if not d.exists():
                    d.mkdir()
                    nuove.append(d)
            a.rename(b)
            fatti.append((a, b))
    except OSError as e:
        for x, y in reversed(fatti):
            y.rename(x)
        for d in reversed(nuove):
            d.rmdir()
        if rinominando:
            raise ValueError("non riesco a rinominare %s: forse è aperto in un altro programma. Non ho cambiato nulla" % a.name) from e
        raise ValueError("non riesco a spostare %s: forse è aperto in un altro programma. Non ho cambiato nulla" % a.name) from e


def rinomina(f, nuovo):
    """Renames the diagram and all the files of the same job. -> (new path of the diagram, how many files)"""
    f = Path(f) if vecchio(f) else coppia(f)[1]
    cartella, n, old = _lavoro(f)
    nuovo = " ".join(nuovo.split())
    if nuovo.lower().endswith(".qet"):
        nuovo = nuovo[:-4].rstrip()
    if not nuovo or re.search(r'[\\/:*?"<>|\x00-\x1f]', nuovo) or nuovo[0] == "." or nuovo[-1] == ".":
        raise ValueError("nome non valido: non può essere vuoto, iniziare o finire con un punto, né contenere \\ / : * ? \" < > |")
    if nuovo.endswith(CODA):
        raise ValueError("il nome non può finire con _controllo: è riservato ai lavori delle versioni precedenti")
    if nuovo == n:
        raise ValueError("il nome è già questo")
    if old:
        miei = [p for p in sorted(cartella.iterdir()) if p.name.startswith(n) and DEL_LAVORO.fullmatch(p.name[len(n):])]
    else:
        miei = [p for p in (f, cartella / (n + "-backups")) if p.exists()]
        miei += [p for p in (accanto(f, k) for k in POSTI) if p.exists() and p not in miei]
        b = cartella / CARTELLA / "BACKUP"
        miei += [p for p in (sorted(b.iterdir()) if b.is_dir() else []) if p not in miei and p.name.startswith(n) and DEL_LAVORO.fullmatch(p.name[len(n):])]
    altro = lambda p: p.with_name(nuovo + p.name[len(n):])
    if not old and _iniziato(cartella, nuovo):
        raise ValueError("esiste già un lavoro con questo nome: scegline un altro")
    # the files inside a backup folder first, then the folder
    passi = [(x, altro(x)) for p in miei if p.is_dir() for x in sorted(p.iterdir()) if x.name.startswith(n)]
    _sposta(passi + [(p, altro(p)) for p in miei], True)
    return altro(f), len(miei)


def piano(f):
    """What tidying up an old job does: (steps, version that keeps the name of the diagram, newer versions that go into BACKUP)."""
    cartella, n, _ = _lavoro(f)
    originale, copia = coppia(f)
    lavoro = attivo(f)
    dati, finale = cartella / CARTELLA, cartella / (n + ".qet")
    passi, visti = [], {lavoro}

    def metti(a, b):
        if a.exists() and a not in visti:
            visti.add(a)
            passi.append((a, b))
    metti(originale, dati / "ORIGINALE" / (n + ORIGINALE))
    for p in (copia.with_suffix(".bak"), lavoro.with_suffix(".bak")):
        if CODA in p.stem[len(n):] and not any(b.name == n + PRECEDENTE for _, b in passi):
            metti(p, dati / "BACKUP" / (n + PRECEDENTE))
    altri = []
    for p in sorted(cartella.iterdir()):
        k = p.name[len(n):]
        if not p.name.startswith(n) or not DEL_LAVORO.fullmatch(k) or p in visti or k in (".bak", ".html"):
            continue
        if k.endswith("-backups"):      # QElectroTech looks for it next to the diagram: it stays if its diagram stays
            if k == "-backups" and lavoro == finale:
                continue
        elif p.suffix == ".qet" and k != "_plc.qet":
            altri.append(p)
        if k == CODA + ".html":
            metti(p, dati / "RAPPORTI" / (n + RAPPORTO))
        else:
            metti(p, dati / POSTI.get(k, "BACKUP") / p.name)
    if lavoro != finale:
        passi.append((lavoro, finale))
    ora = lavoro.stat().st_mtime
    return passi, lavoro, [p for p in altri if p.stat().st_mtime > ora]


def riordina(f):
    """Moves an old job to the new layout: nothing is deleted, all or none. -> (path of the diagram, how many files)"""
    if not vecchio(f):
        raise ValueError("i file di questo lavoro sono già in ordine")
    cartella, n, _ = _lavoro(f)
    passi = piano(f)[0]
    _sposta(passi, False)
    return cartella / (n + ".qet"), len(passi)
