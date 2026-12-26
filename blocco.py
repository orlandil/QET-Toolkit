"""Bulk changes to the parameters of a QET diagram: texts, wires, component data, title block. Used by the "Parametri" tab.

It writes no files: it returns the changes {(element, "attr", name): value}, which controlla_qet.py applies to the diagram.
Symbols, terminals and wires are never moved. The code was written with Claude (Anthropic).
"""
import collections
import datetime
import html
import math
import re

import lingua
from genera_plc import largo
from lingua import originale, t

TIPI = collections.OrderedDict((
    ("sigle", "Sigle dei simboli"),
    ("morsetti", "Numeri dei morsetti"),
    ("indirizzi", "Indirizzi PLC"),
    ("taglie", "Taglie e potenze (A, kW, V...)"),
    ("dati", "Dati dei simboli (codice, descrizione...)"),
    ("rimandi", "Rimandi tra pagine"),
    ("altri", "Altre scritte dei simboli"),
    ("fili", "Numeri dei fili"),
    ("liberi", "Testi liberi"),
))
TAGLIA = re.compile(r"^[\d.,\s÷/x×+-]*(?:\d|…|\.\.\.)\s*(?:[mk]?A|m?V|kV|k?VA|k?W|HP|Hz|mm2|mm²|Vac|Vdc|VAC|VDC)\b", re.I)
CSS_PT = re.compile(r"(font-size:\s*)(\d+(?:\.\d+)?)(pt)")
CSS_FAM = re.compile(r"(font-family:\s*)('[^']*'|\"[^\"]*\"|[^;\"']+)")
MASSIMO = 72


# what can be changed: group -> (title, {parameter: name}). The internal names are those QET writes in the file.
# The titles are those of QET 0.100 in Italian (lang/qet_it.ts)
_TESTO = collections.OrderedDict((("pt", "Dimensione"), ("font", "Carattere"), ("dx", "Sposta a destra"), ("dy", "Sposta in basso")))
FILI = collections.OrderedDict((
    ("conductor_section", "Sezione del filo"), ("conductor_color", "Colore del filo"), ("function", "Funzione"),
    ("tension_protocol", "Tensione / Protocollo"), ("cable", "Cavo"), ("color", "Colore"), ("condsize", "Dimensione del tratto"),
    ("text_color", "Colore del testo"), ("displaytext", "Testo visibile (sì/no)")))
COMPONENTI = collections.OrderedDict((
    ("designation", "Numero dell'articolo"), ("description", "Descrizione testuale"), ("manufacturer", "Costruttore"), ("supplier", "Fornitore"),
    ("quantity", "Quantità"), ("comment", "Commento"), ("function", "Funzione"), ("plant", "Installazione (=)"), ("location", "Posizione (+)")))
PAGINE = collections.OrderedDict((
    ("title", "Titolo"), ("author", "Autore"), ("date", "Data"), ("plant", "Installazione (=)"), ("locmach", "Posizione (+)"),
    ("indexrev", "Indice della revisione"), ("filename", "File")))
PARAMETRI = collections.OrderedDict([("fili", ("Fili", collections.OrderedDict([("pt", "Dimensione del testo")], **FILI))),
                                     ("componenti", ("Dati dei componenti", COMPONENTI)), ("pagine", ("Cartiglio delle pagine", PAGINE))]
                                    + [(k, (v, _TESTO)) for k, v in TIPI.items() if k != "fili"]
                                    + [("simboli", ("Tutti i testi dei simboli", _TESTO)), ("tutti", ("Tutti i testi dello schema", _TESTO))])
COLORI = dict(nero="#000000", bianco="#ffffff", rosso="#ff0000", blu="#0000ff", azzurro="#00a0ff", verde="#008000", giallo="#ffd700",
              arancione="#ff8000", marrone="#8b4513", grigio="#808080", viola="#800080", rosa="#ff80c0")


def _piano(h):
    """Plain text of a QET free text stored as HTML."""
    h = re.sub(r"<(style|head).*?</\1>", " ", h, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", h)).split())


def scrivi(v):
    """Coordinate as QET writes it: one decimal, no "-0"."""
    v = round(v, 1)
    return "%g" % (0 if v == 0 else v)


def scelti(testo):
    """What is written in a filter; the word "tutte" or "tutti" ("all" in English) is the same as leaving it empty."""
    t = (testo or "").strip()
    return "" if t.lower() in ("tutte", "tutti") + (("all",) if lingua.lingua() == "en" else ()) else t


def pagine(testo, folio):
    """'3, 5-8' -> set of the page numbers chosen; empty = all of them (None)."""
    testo = scelti(testo)
    if not testo:
        return None
    out = set()
    for pezzo in re.split(r"[,;\s]+", re.sub(r"\s*-\s*", "-", testo.strip())):
        m = re.fullmatch(r"(\d+)-(\d+)", pezzo)
        v = {f for f in folio if f == pezzo or m and f.isdigit() and int(m.group(1)) <= int(f) <= int(m.group(2))}
        if pezzo and not v:
            raise ValueError("la pagina %s non c'è" % pezzo)
        out |= v
    return out


def grandezza(testo):
    """'6' -> fixed value; '+20%', '-10%' -> percentage; '+1', '-2' -> points more or less. Returns a function(old size) -> new size."""
    t = str(testo or "").strip().replace(",", ".").replace(" ", "")
    if not t:
        return None
    m = re.fullmatch(r"([+-]?)(\d+(?:\.\d+)?)(%?)", t)
    if not m or m.group(3) and not m.group(1):
        raise ValueError("grandezza non valida: %s. Scrivi per esempio 6, +1, -1, +20%% oppure -10%%" % testo)
    n = float(m.group(2))
    if m.group(1) == "-":
        n = -n
    if m.group(3):
        f = lambda p: p if not n else round(p * (1 + n / 100)) if round(p * (1 + n / 100)) != round(p) else p + (1 if n > 0 else -1)
    elif m.group(1):
        f = lambda p: p + n
    else:
        f = lambda p: n

    def g(p):
        r = f(p)
        if not 1 <= r <= MASSIMO:
            raise ValueError("un testo da %g punti diventerebbe di %g: il minimo è 1, il massimo %d" % (p, r, MASSIMO))
        return r
    return g


def spostamento(t, nome):
    """Movement in px written by a person, checked."""
    t = str(t or "").strip().replace(",", ".")
    try:
        v = float(t or 0)
    except ValueError:
        v = math.inf
    if not abs(v) <= 500:                    # this also rejects "nan"
        raise ValueError("spostamento %s non valido: %s" % (nome, t))
    return v


def tipo_testo(s, t):
    """Which group (key of TIPI) a text t of the symbol s belongs to."""
    info, v = t.findtext("info_name") or "", (t.findtext("text") or "").strip()
    da = t.get("text_from") or "UserText"
    if s.tipo in ("next_report", "previous_report"):
        return "rimandi"
    if da == "ElementInfo" and info == "label":
        return "sigle"
    if s.e_indirizzo(v):
        return "indirizzi"
    if TAGLIA.match(v):
        return "taglie"
    if len(v) <= 12 and (v in {m["nome"] for m in s.term if m["nome"]} or len(v) <= 5 and _vicino(s, t) < 22 and re.match(r"^[\w.+/-]+$", v)):
        return "morsetti"
    if da == "CompositeText" and "%{label}" in (t.findtext("composite_text") or ""):
        return "sigle"
    return "dati" if da == "ElementInfo" else "altri"


def _leggibile(par, v):
    """Value of the file written the way a person reads it."""
    v = (v or "").strip()
    if par in ("color", "text_color"):
        v = v.lower() or "#000000"
        return next((t(n) for n, x in COLORI.items() if x == v), v)
    if par == "displaytext":
        return t("no" if v == "0" else "sì")
    if par == "condsize":
        return "%g" % float(v or 1)
    if par == "date":
        return "%s/%s/%s" % (v[6:], v[4:6], v[:4]) if re.fullmatch(r"\d{8}", v) else "" if v == "null" else v
    return v


def vuoto(v):
    """The word that clears a value: "vuoto", or its translation."""
    return originale(v.lower(), ("vuoto",)) == "vuoto"


def _valore(par, v):
    """Value written by a person -> value for the file. "vuoto" (empty) clears it."""
    v = str(v).strip()
    if vuoto(v):
        if par in ("condsize", "displaytext"):
            raise ValueError("questo parametro non può essere vuoto")
        return "#000000" if par in ("color", "text_color") else "null" if par == "date" else ""
    if par in ("color", "text_color"):
        c = COLORI.get(originale(v.lower(), COLORI), v.lower())
        if not re.fullmatch(r"#[0-9a-f]{6}", c):
            raise ValueError("colore non valido: %s. Scrivi %s oppure un codice come #ff0000" % (v, ", ".join(COLORI)))
        return c
    if par == "displaytext":
        v = originale(v.lower(), ("sì", "si", "no"))
        if v not in ("sì", "si", "no"):
            raise ValueError("scrivi sì oppure no")
        return "0" if v == "no" else "1"
    if par == "condsize":
        try:
            n = float(v.replace(",", "."))
        except ValueError:
            n = 0
        if not .2 <= n <= 10:
            raise ValueError("spessore non valido: %s. Scrivi un numero da 0,2 a 10; quello normale è 1" % v)
        return "%g" % n
    if par == "date":
        if originale(v.lower(), ("oggi",)) == "oggi":
            return datetime.date.today().strftime("%Y%m%d")
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", v)
        try:
            return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).strftime("%Y%m%d")
        except (AttributeError, ValueError):
            raise ValueError("data non valida: %s. Scrivi giorno/mese/anno, oppure oggi" % v)
    return v


def _filo_scelto(num, filtri):
    """filtri: wire numbers; L* = all those starting with L."""
    return not filtri or any(re.fullmatch(".*".join(map(re.escape, k.split("*"))), num.strip().upper()) for k in filtri)


def _scelto(s, c, sigle, nome):
    """Does the symbol s pass the filters by label and by kind of symbol?"""
    nomi = [s.sigla] + [c.simboli[u].sigla for u in s.link if s.tipo == "slave" and u in c.simboli]
    if sigle and not any(x and re.match(re.escape(k) + (r"(?![A-Z])" if k.isalpha() else r"(?!\d)" if k[-1].isdigit() else ""), x.upper().lstrip("-+=")) for k in sigle for x in nomi):
        return False
    return not nome or nome in (s.nome + " " + s.tipo_file).lower()


def _oggetti(c, tipo, par):
    """(symbol or None, page, position, text, element, key of the change, value in the file) for the parameters that are not texts."""
    if tipo == "fili":
        for p in c.pagine:
            for f in p.xml.findall("conductors/conductor"):
                n = (f.get("num") or "").strip()
                yield None, p, p.folio, "" if n == "_" else n, f, (f, "attr", par), f.get(par) or ""
    elif tipo == "pagine":
        for p in c.pagine:
            yield None, p, p.folio, p.xml.get("title") or "", p.xml, (p.xml, "attr", par), p.xml.get(par) or ""
    elif tipo == "componenti":
        for s in c.simboli.values():
            if s.tipo == "slave" or not s.sigla or s.tipo in ("next_report", "previous_report"):
                continue                             # contacts take their data from the coil
            e = next((i for i in s.xml.findall("elementInformations/elementInformation") if i.get("name") == par), None)
            yield s, s.pag, s.pos, s.sigla, s.xml, ((s.xml, "info", par) if e is None else (e, "testo", None)), (e.text or "") if e is not None else ""


def _punto(t):
    """Position (x, y) of an element."""
    return float(t.get("x") or 0), float(t.get("y") or 0)


def _morsetti(s):
    """Positions of the terminals of a symbol, relative to it."""
    return [_punto(m) for m in s.xml.findall("terminals/terminal")] or [(0.0, 0.0)]


def _riquadro(testo, pt):
    """Width and height of a QET text, which has a 4 px margin on each side."""
    righe = (testo or "").split("\n")
    return max(largo(r, pt) for r in righe) + 8, len(righe) * pt * 96 / 72 * 1.15 + 8


def _vicino(s, t):
    """Distance between the centre of a text and the nearest terminal: a short text close to it is a terminal number."""
    x, y = _punto(t)
    w, h = _riquadro(t.findtext("text"), punti(t.get("font")) or 9)
    r = math.radians(float(t.get("rotation") or 0))
    cx, cy = x + (w * math.cos(r) - h * math.sin(r)) / 2, y + (w * math.sin(r) + h * math.cos(r)) / 2
    return min(math.dist((cx, cy), m) for m in _morsetti(s))


def punti(font):
    """Size in points of a Qt font string ("family,size,..."), None if it is given in pixels."""
    try:
        v = float((font or "").split(",")[1])
        return v if v > 0 else None
    except (IndexError, ValueError):
        return None


def nuovo_font(font, pt=None, famiglia=None):
    """The Qt font string with another size or family."""
    p = font.split(",")
    if pt is not None:
        p[1] = "%g" % pt
    if famiglia:
        p[0] = famiglia
    return ",".join(p)


def _ancora(s, x, y, rot, testo, prima, dopo):
    """New position after a change of size: the side facing the terminals stays still, so a text on the left
    of the symbol grows towards the left and does not end up on top of it.
    """
    w, h = _riquadro(testo, prima)
    w2, h2 = _riquadro(testo, dopo)
    r = math.radians(rot)
    co, si = math.cos(r), math.sin(r)
    M = [((a - x) * co + (b - y) * si, -(a - x) * si + (b - y) * co) for a, b in _morsetti(s)]

    def lato(v, misura):
        a, b = min(v), max(v)
        return 0 if b <= 3 else 1 if a >= misura - 3 else .5
    u, v = (w - w2) * lato([m[0] for m in M], w), (h - h2) * lato([m[1] for m in M], h)
    return x + u * co - v * si, y + u * si + v * co


def modifiche(c, regole):
    """c: Controllo; regole: [{tipo, pagine, sigle, simbolo, ora, pt, font, dx, dy}] applied in order.
    -> (changes, rows for the preview, warnings). Nothing is written: controlla_qet.py applies the changes to the copy.
    """
    mod, visti, avvisi = {}, collections.OrderedDict(), []
    leggi = lambda e, a: mod.get((e, "attr", a), e.get(a))
    folio = [p.folio for p in c.pagine]
    altre = collections.OrderedDict()                # parameters that are not texts: key -> row of the preview

    def segna(e, dove, tipo, testo, nuovi):
        """Records the changes of one text for the preview; 1 if something really changes."""
        nuovi = {a: v for a, v in nuovi.items() if v != leggi(e, a)}
        if not nuovi:
            return 0
        r = visti.setdefault(e, dict(dove=dove, tipo=tipo, testo=testo))
        for a, v in nuovi.items():
            mod[(e, "attr", a)] = v
        return 1

    for n, r in enumerate(regole, 1):
        try:
            par, val = r.get("par"), str(r.get("val") or "").strip()
            if par:
                if par not in PARAMETRI.get(r.get("tipo"), ("", {}))[1]:
                    raise ValueError("scegli cosa cambiare")
                if not val:
                    continue
                if par in _TESTO:
                    r = dict(r, **{par: val})
            if par and par not in _TESTO:
                nuovo, tipo, ora = _valore(par, val), r["tipo"], str(r.get("ora") or "").strip().lower()
                ora = "" if vuoto(ora) else ora or None
                pag = pagine(r.get("pagine") or "", folio)
                sigle = [x.upper() for x in re.split(r"[,;\s]+", scelti(r.get("sigle"))) if x]
                nome, fatti = scelti(r.get("simbolo")).lower(), 0
                if tipo == "pagine" and (sigle or nome) or tipo == "fili" and nome:
                    raise ValueError("qui il filtro per sigla o simbolo non vale: lascialo vuoto")
                for s, p, dove, testo, e, chiave, prima in _oggetti(c, tipo, par):
                    if pag is not None and p.folio not in pag or tipo == "fili" and not _filo_scelto(testo, sigle) or s and not _scelto(s, c, sigle, nome):
                        continue
                    adesso = _leggibile(par, mod.get(chiave, prima))
                    if ora is not None and adesso.lower() != ora or adesso == _leggibile(par, nuovo):
                        continue
                    mod[chiave] = nuovo
                    fatti += 1
                    altre[chiave] = dict(dove=dove, tipo=tipo, nome=PARAMETRI[tipo][0], testo=testo or "senza numero",
                                         cosa="%s: da %s a %s" % (PARAMETRI[tipo][1][par], _leggibile(par, prima) or "vuoto", _leggibile(par, nuovo) or "vuoto"), prima=prima)
                if not fatti:
                    avvisi.append("Riga %d: niente da cambiare: non c'è niente con queste scelte, oppure è già così." % n)
                continue
            tipi = set(TIPI) if r.get("tipo") == "tutti" else set(TIPI) - {"fili", "liberi"} if r.get("tipo") == "simboli" else {r.get("tipo")}
            if not tipi <= set(TIPI):
                raise ValueError("scegli quali testi")
            pag = pagine(r.get("pagine") or "", folio)
            sigle = [x.upper() for x in re.split(r"[,;\s]+", scelti(r.get("sigle"))) if x]
            nome = scelti(r.get("simbolo")).lower()
            ora = str(r.get("ora") or "").strip().replace(",", ".")
            if ora and not re.fullmatch(r"\d+(\.\d+)?", ora):
                raise ValueError("\"Ora\" deve essere un numero, per esempio 9")
            ora = float(ora) if ora else None
            pt, fam = grandezza(r.get("pt")), (r.get("font") or "").strip()
            if re.search(r"[,;'\"<>&]", fam):
                raise ValueError("carattere non valido: %s" % fam)
            dx, dy = spostamento(r.get("dx"), "a destra"), spostamento(r.get("dy"), "in basso")
        except ValueError as e:
            raise ValueError("Riga %d: %s" % (n, e))
        if pt is None and not fam and not dx and not dy:
            continue
        fatti = gruppi = 0
        for s in c.simboli.values():
            if pag is not None and s.pag.folio not in pag or not tipi - {"fili", "liberi"}:
                continue
            if not _scelto(s, c, sigle, nome):
                continue
            in_gruppo = {t.get("uuid") for t in s.xml.findall("texts_groups//text")}
            for t in s.xml.findall("dynamic_texts/dynamic_elmt_text"):
                testo, font = (t.findtext("text") or "").strip(), leggi(t, "font")
                tipo, p = tipo_testo(s, t), punti(font)
                if tipo not in tipi or not testo and tipo != "sigle" or ora is not None and p != ora:
                    continue
                nuovi, (x, y) = {}, (float(leggi(t, "x") or 0), float(leggi(t, "y") or 0))
                x0, y0 = x, y
                if font and (pt or fam):
                    p2 = pt(p) if pt and p else None
                    nuovi["font"] = nuovo_font(font, p2, fam)
                    if p2 and p2 != p and testo:
                        x, y = _ancora(s, x, y, float(t.get("rotation") or 0), testo, p, p2)
                if (dx or dy) and t.get("uuid") in in_gruppo:
                    gruppi += 1
                elif dx or dy:                       # movement on the screen; the text rotates together with the symbol
                    a, b = dx, dy
                    for _ in range(s.giri % 4):
                        a, b = b, -a
                    x, y = x + a, y + b
                if (x, y) != (x0, y0):
                    nuovi.update(x=scrivi(x), y=scrivi(y))
                if testo:
                    fatti += segna(t, s.pos, tipo, testo, nuovi)
                else:                                # label still to be written: ready for when it is filled in
                    mod.update({(t, "attr", k): v for k, v in nuovi.items()})
        num_fili = sigle if tipi == {"fili"} else []        # for wires alone the filter is on the wire number
        solo_simboli = bool(sigle or nome) and not (num_fili and not nome)
        for p in c.pagine:
            if pag is not None and p.folio not in pag or solo_simboli:
                continue
            if "fili" in tipi and pt:
                for f in p.xml.findall("conductors/conductor") + p.xml.findall("defaultconductor"):
                    v = f.get("numsize")
                    g = float(leggi(f, "numsize") or 9)
                    if ora is not None and g != ora:
                        continue
                    if f.tag == "conductor" and not _filo_scelto(f.get("num") or "", num_fili) or f.tag == "defaultconductor" and num_fili:
                        continue
                    if f.tag == "defaultconductor":
                        if v:                        # also the wires that will be drawn later
                            mod[(f, "attr", "numsize")] = "%d" % round(pt(g))
                        continue
                    visibile = f.get("displaytext") != "0" and (f.get("num") or "").strip() not in ("", "_")
                    k = {"numsize": "%d" % round(pt(g))}
                    if visibile:
                        fatti += segna(f, "%s" % p.folio, "fili", f.get("num"), k)
                    else:
                        mod[(f, "attr", "numsize")] = k["numsize"]
            if "liberi" in tipi:
                for t in p.xml.findall("inputs/input"):
                    font, h = leggi(t, "font"), leggi(t, "text") or ""
                    ricco = "<html" in h.lower() or "<!doctype" in h.lower()
                    m = CSS_PT.search(h) if ricco else None
                    g = float(m.group(2)) if m else punti(font)
                    testo = _piano(h) if ricco else " ".join(h.split())
                    if not testo or ora is not None and g != ora:
                        continue
                    nuovi = {}
                    if font and (pt or fam):
                        q = punti(font)
                        nuovi["font"] = nuovo_font(font, pt(q) if pt and q else None, fam)
                    if ricco and (pt or fam):
                        if pt:
                            h = CSS_PT.sub(lambda k: k.group(1) + "%g" % pt(float(k.group(2))) + k.group(3), h)
                        if fam:
                            h = CSS_FAM.sub(lambda k: k.group(1) + "'" + fam + "'", h)
                        nuovi["text"] = h
                    if dx or dy:
                        x, y = float(leggi(t, "x") or 0) + dx, float(leggi(t, "y") or 0) + dy
                        nuovi.update(x=scrivi(x), y=scrivi(y))
                    fatti += segna(t, "%s" % p.folio, "liberi", testo, nuovi)
        if pag is None and not solo_simboli and not num_fili and "fili" in tipi and pt:      # project setting for new pages
            for f in c.root.findall("newdiagrams/conductors") + c.root.findall("newdiagrams/defaultconductor"):
                if f.get("numsize") and (ora is None or float(f.get("numsize")) == ora):
                    mod[(f, "attr", "numsize")] = "%d" % round(pt(float(leggi(f, "numsize"))))
        if not fatti:
            avvisi.append("Riga %d: nessun testo da cambiare: non ce ne sono con queste scelte, oppure sono già così." % n)
        if gruppi:
            avvisi.append("Riga %d: %d testi non spostati perché fanno parte di un gruppo di testi: si sposta il gruppo in QET." % (n, gruppi))
        if solo_simboli and tipi & {"fili", "liberi"}:
            avvisi.append("Riga %d: fili e testi liberi non appartengono a un simbolo, quindi con un filtro sui simboli restano come sono." % n)
        if "fili" in tipi and not solo_simboli and (fam or dx or dy):
            avvisi.append("Riga %d: per i numeri dei fili si può cambiare solo la grandezza." % n)
    mod = {k: v for k, v in mod.items() if (v != k[0].get(k[2]) if k not in altre else v != altre[k]["prima"])}
    toccati = {k[0] for k in mod if k not in altre}
    righe = []
    for e, r in visti.items():
        if e not in toccati:
            continue
        v = {a: mod.get((e, "attr", a), e.get(a)) for a in ("font", "numsize", "x", "y")}
        a, b = (e.get("numsize") or 9, v["numsize"]) if r["tipo"] == "fili" else (punti(e.get("font")), punti(v["font"]))
        cosa = []
        if a and b and float(a) != float(b):
            cosa.append("da %g a %g punti" % (float(a), float(b)))
        if v["font"] and v["font"].split(",")[0] != (e.get("font") or "").split(",")[0]:
            cosa.append("carattere " + v["font"].split(",")[0])
        if not cosa:
            cosa.append("formato" if (e, "attr", "text") in mod else "spostato")
        righe.append(dict(r, nome=TIPI[r["tipo"]], cosa=", ".join(cosa)))
    for k, x in altre.items():
        if k in mod:
            del x["prima"]
            righe.append(x)
    return mod, righe, avvisi


def riassunto(c):
    """For each group of texts: how many there are and in which sizes, e.g. {"sigle": {"9": 40}}."""
    n = {k: collections.Counter() for k in TIPI}
    for s in c.simboli.values():
        for t in s.xml.findall("dynamic_texts/dynamic_elmt_text"):
            if (t.findtext("text") or "").strip():
                n[tipo_testo(s, t)]["%g" % (punti(t.get("font")) or 0)] += 1
    for p in c.pagine:
        for f in p.xml.findall("conductors/conductor"):
            if f.get("displaytext") != "0" and (f.get("num") or "").strip() not in ("", "_"):
                n["fili"]["%g" % float(f.get("numsize") or 9)] += 1
        for t in p.xml.findall("inputs/input"):
            m = CSS_PT.search(t.get("text") or "")
            n["liberi"]["%g" % (float(m.group(2)) if m else punti(t.get("font")) or 0)] += 1
    return {k: dict(v.most_common()) for k, v in n.items()}


def attuali(c):
    """{group: {parameter: [[value, how many times], ...]}}: what is there now, shown while choosing."""
    r = collections.OrderedDict()
    testi = riassunto(c)
    for tipo, (_, par) in PARAMETRI.items():
        r[tipo] = {}
        for k in par:
            if k == "pt":
                gruppi = [tipo] if tipo in TIPI else [t for t in TIPI if tipo == "tutti" or t not in ("fili", "liberi")]
                n = collections.Counter()
                for g in gruppi:
                    n.update(testi[g])
            elif k in _TESTO:
                continue
            else:
                n = collections.Counter(_leggibile(k, o[6]) or "vuoto" for o in _oggetti(c, tipo, k))
            r[tipo][k] = [[v[:40], q] for v, q in n.most_common(6)]
    return r
