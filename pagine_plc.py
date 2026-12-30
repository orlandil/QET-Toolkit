"""PLC pages already in the diagram: brings texts and wire numbers in line with the I/O table, without touching the drawing.
Used by Controllo.inserisci_plc in controlla_qet.py, before the pages are made again.

A page is "touched" when somebody changed its drawing (the fingerprint written in its channels no longer matches) or added symbols or shapes to it:
it is never drawn again, only its texts follow the table.
What would change the drawing (a relay instead of a terminal, a component where there was none) is only reported.
Every channel carries the row of the table it was drawn from (elementInformation "plc_tabella"), so that a text changed by hand
in QElectroTech is not overwritten: only what has changed in the table is applied.
Works on a "Controllo" object and never writes files. Standard library only. The code was written with Claude (Anthropic)."""
import hashlib
import re

import genera_plc as g
from lingua import t as T

CANALE = re.compile(r"import/plc(?:_\d+)?/canale_(di|do|ai|ao|net|enc)(?:_pin_lungo)?\.elmt$")
MODULO = re.compile(r"import/plc(?:_\d+)?/modulo_\w+\.elmt$")
ALIMENTAZIONE = re.compile(r"import/plc(?:_\d+)?/alimentazione(?:_alto)?(?:_larga)?\.elmt$")
DISEGNO = "plc_disegno"        # fingerprint of the page, see firma
DISPOSIZIONE = "2."            # first characters of the fingerprint: how the pages are laid out. 2 = inputs wired from above (nothing before 2.7.0)
RIMANDI = ("next_report", "previous_report")
TABELLA = "plc_tabella"        # written by genera_plc.riga_tabella


def numeri(sigla, tipo, ad):
    """Numbers of the wires that start from a channel, one per terminal."""
    return [ad + "+", ad + "-"] if tipo in ("AI", "AO") else ["%s-%s" % (sigla, ad)] if tipo in g.COL_NOME else [ad]


def firma(c, i, num, testo):
    """Fingerprint of page i as the program drew it: symbols with place and label, wires with ends and number, free texts.
    Left out, because QElectroTech or the other tabs change them without anybody touching the drawing: links, looks and path of the wires, place of the texts.
    """
    v = []
    qui = {s.uuid: s for s in c.simboli.values() if s.pag.i == i}
    for s in qui.values():
        v.append("s %s %g %g %d %s" % (s.tipo_file.rsplit("/", 1)[-1], s.x, s.y, s.giri % 4, "" if s.tipo in RIMANDI + ("slave",) else s.sigla))
    capo = lambda e: "%g %g %d" % (qui[e[0]].x, qui[e[0]].y, e[1])
    for f in c.fili:
        if f[0].i == i:
            v.append("f %s %s" % (num(f[1]), " ".join(sorted(map(capo, f[2:4])))))
    v += ["t " + re.sub(r"\s+", "", testo(x.get("text"))) for x in c.pagine[i].xml.findall("inputs/input")]
    return DISPOSIZIONE + hashlib.sha1("\n".join(sorted(v)).encode("utf-8")).hexdigest()[:16]


def di_prima(c, i):
    """Was page i drawn by a version with another layout? It is kept as it is: only its texts follow the table."""
    v = {s.info.get(DISEGNO) for s in portatori(c, i)} - {None, ""}
    if v:
        return not any(x.startswith(DISPOSIZIONE) for x in v)
    # pages without fingerprint: the first versions, or made in a separate file. The boxes were 90 px high, the supply terminals 80 wide
    for s in c.simboli.values():
        d = c.defs.get(s.tipo_file) if s.pag.i == i else None
        if d is not None and (re.search(r"/canale_(di|do|ai)\.elmt$", s.tipo_file) and d.get("height") == "90" or s.tipo_file.endswith("/alimentazione.elmt") and d.get("width") == "80"):
            return True
    return False


def morsetti_alim(c, i):
    """{name and terminal} of the supply terminals drawn on page i."""
    return {frozenset((getattr(scritta(c, s, n), "text", None) or "").strip() for n in (0, 1)) for s in c.simboli.values() if s.pag.i == i and ALIMENTAZIONE.search(s.tipo_file)}


def portatori(c, i):
    """Symbols of page i that keep its fingerprint: the channels, or the supply terminals of a page without channels."""
    v = [s for s in c.simboli.values() if s.pag.i == i]
    return [s for s in v if CANALE.search(s.tipo_file)] or [s for s in v if ALIMENTAZIONE.search(s.tipo_file)]


def voci(riga):
    """[component, termination, common]. QElectroTech drops the spaces at the ends when it saves."""
    return ([x.strip() for x in riga.split("|")] + ["", ""])[:3]


def scritta(c, s, n):
    """<text> of the n-th text in the definition of the symbol: 0 = address, 1 = pin."""
    d = c.defs.get(s.tipo_file)
    v = [x.get("uuid") for x in d.iter("dynamic_text")] if d is not None else []
    for x in s.xml.findall("dynamic_texts/dynamic_elmt_text"):
        if n < len(v) and x.get("uuid") == v[n]:
            return x.find("text")
    return None


def dato(c, s, campo, n):
    return (s.info.get(campo) or getattr(scritta(c, s, n), "text", None) or "").strip()


def canali(c):
    """{(module, type): [(symbol, address, pin)]} of the channels drawn by the program, in the order of the pages."""
    r = {}
    for s in sorted((s for s in c.simboli.values() if CANALE.search(s.tipo_file) and s.sigla), key=lambda s: (s.pag.i, s.y, s.x)):
        r.setdefault((s.sigla, CANALE.search(s.tipo_file).group(1).upper()), []).append((s, dato(c, s, "plc_address", 0), dato(c, s, "plc_t1", 1)))
    return r


def abbina(disegnati, tabella):
    """{symbol uuid: channel}: same address and pin, then same pin (new addresses), then same address (new pins), then same position."""
    r, liberi, resto = {}, list(tabella), list(disegnati)
    for uguale in (lambda a, p, c: (a, p) == (c["ad"], c["pin"]), lambda a, p, c: p == c["pin"], lambda a, p, c: a == c["ad"]):
        for x in list(resto):
            k = [c for c in liberi if uguale(x[1], x[2], c)]
            if len(k) == 1 and sum(uguale(y[1], y[2], k[0]) for y in resto) == 1:
                r[x[0].uuid] = k[0]
                liberi = [c for c in liberi if c is not k[0]]
                resto.remove(x)
    if len(resto) == len(liberi):
        r.update((x[0].uuid, c) for x, c in zip(resto, liberi))
    return r


def rete(c, s, k, n, num):
    """(wires, symbols in order of distance) reached from terminal k of the symbol s along the wires with number n, across page arrows."""
    coda, viste, fili, simboli = [(s.uuid, k)], set(), {}, []
    while coda and n:
        u = coda.pop(0)
        if u in viste:
            continue
        viste.add(u)
        for f in c.fili_di.get(u, ()):
            if num(f[1]) != num(n) or id(f[4]) in fili:
                continue
            fili[id(f[4])] = f
            for e, _ in f[2:4]:
                z = c.simboli[e]
                if z is s or z in simboli:
                    continue
                simboli.append(z)
                coda += [(e, j) for j in range(len(z.term))]
                if z.tipo in RIMANDI:
                    coda += [(w, j) for w in z.link if w in c.simboli for j in range(len(c.simboli[w].term))]
    return list(fili.values()), simboli


def aggiorna(c, moduli, num, prima=None):
    """Changes that bring the pages in line with the table.

    moduli: {label: groups} from genera_plc.prepara; num: function that cleans a wire number;
    prima: {(module, type, address): row} of the table saved before, for the pages drawn by earlier versions.
    Returns (changes for Controllo._scrivi, {symbol: channel}, {symbol: old description}, {symbol: [what is left to do by hand]}, {symbol: old address}).
    """
    mod, chi, testi, resta, vecchi = {}, {}, {}, {}, {}
    for (sigla, tipo), v in canali(c).items():
        if sigla not in moduli:
            continue
        tab = moduli[sigla][tipo]["can"] if tipo in moduli[sigla] else []
        di = abbina(v, tab)
        for s, ad, pin in v:
            x = di.get(s.uuid)
            fare = resta.setdefault(s.uuid, [])
            if x is None:
                fare.append(T("canale non più in tabella"))
                continue
            chi[s.uuid] = x
            vecchi[s.uuid] = ad
            info = {i.get("name"): i for i in s.xml.iter("elementInformation")}

            def scrivi(campo, n, nuovo, sempre=False):
                if campo in info:
                    mod[(info[campo], "testo", None)] = nuovo
                elif sempre:
                    mod[(s.xml, "info", campo)] = nuovo
                t = scritta(c, s, n) if n is not None else None
                if t is not None:
                    mod[(t, "testo", None)] = nuovo
            if ad != x["ad"]:
                scrivi("plc_address", 0, x["ad"])
            if pin != x["pin"]:
                scrivi("plc_t1", 1, x["pin"])
            # description: the old one is the one recorded in the symbol, so a text rewritten by hand on the page stays
            campo = "plc_function" if "plc_function" in info else "function"
            era, des = " ".join(s.info.get(campo, "").split()), x["des"] or T("RISERVA")
            if era != des:
                scrivi(campo, None, des, True)
                testi[s.uuid] = era
            # wires: everything with the number of the channel, on the other pages too
            zs, fili = [], []
            for k, (a, b) in enumerate(zip(numeri(sigla, tipo, ad), numeri(sigla, tipo, x["ad"]))):
                if k < len(s.term):
                    f, z = rete(c, s, k, a, num)
                    fili += f
                    zs += z
                    if a != b:
                        for w in f:
                            mod[(w[4], "attr", "num")] = b
            if tipo not in ("DI", "DO"):
                if x["des"] and T("RISERVA") == era and not any(c.fili_di.get((s.uuid, k)) for k in range(len(s.term))):
                    fare.append(T("da collegare"))
                continue
            # component, termination and common
            ora = g.riga_tabella(x)
            era_ = s.info.get(TABELLA) or (prima or {}).get((sigla, tipo, ad)) or ora
            (campo0, mors0, com0), (campo1, mors1, com1) = (voci(z) for z in (era_, ora))
            qui = [z for z in zs if z.pag.i == s.pag.i]
            morsetti = [z for z in qui if z.tipo == "terminal"]
            pezzi = [z for z in qui if z.tipo not in RIMANDI + ("terminal",) and not CANALE.search(z.tipo_file)]
            oltre = [f for z in pezzi for k in range(len(z.term)) for f in c.fili_di.get((z.uuid, k), ()) if f not in fili]
            morsetti += [z for f in oltre for e, _ in f[2:4] for z in (c.simboli[e],) if z.tipo == "terminal" and z not in morsetti]
            fatto = True

            def sigle(v, nuova):
                for z in v:
                    for e, t, n, w in c._cambia_sigla(z)(nuova):
                        mod[(e, t, n)] = w
            speciale = lambda m: "RIMANDO" if g.e_rimando(m) else "RELAY" if g.e_rele(m) else ""
            if mors0 != mors1 and not (speciale(mors0) and speciale(mors0) == speciale(mors1)):
                suoi = [z for z in morsetti if z.sigla == mors0]
                if mors0 and mors1 and not speciale(mors0) and not speciale(mors1) and suoi:
                    sigle(suoi, mors1)
                elif not (any(z.tipo in RIMANDI for z in qui) if g.e_rimando(mors1) else any(z.tipo == "master" for z in pezzi) if g.e_rele(mors1)
                          else any(z.sigla == mors1 for z in morsetti) if mors1 else not morsetti):
                    fare.append(T("terminazione") + " " + (mors1 or T("vuota")))
                    fatto = False
            if campo0 != campo1 and not g.e_rimando(mors1):
                suoi = [z for z in pezzi if z.sigla == campo0 and z.tipo != "slave"]
                if campo0 and campo1 and suoi:
                    sigle(suoi, campo1)
                elif any(z.sigla == campo0 for z in pezzi) if not campo1 else not any(z.sigla == campo1 for z in pezzi):
                    fare.append(T("componente") + " " + (campo1 or T("vuoto")))
                    fatto = False
            if com0 != com1 and campo1 and not any(num(f[1]) == num(com1) for f in oltre):
                fare.append(T("comune") + " " + com1)
                fatto = False
            if era != des:
                for z in pezzi:
                    for i in z.xml.iter("elementInformation"):
                        if i.get("name") == "function" and " ".join((i.text or "").split()) == (era if era != T("RISERVA") else ""):
                            mod[(i, "testo", None)] = x["des"]
            segno = ora if fatto else era_
            if TABELLA not in s.info or voci(s.info[TABELLA]) != voci(segno):
                scrivi(TABELLA, None, segno, True)
    mod = {k: v for k, v in mod.items() if k[1] != "testo" or (k[0].text or "").strip() != v}
    return mod, chi, testi, resta, vecchi


def descrizione(pagina, x, y, vecchia, nuova, testo, crea, largo=114):
    """Writes the new description of the channel drawn in x, y on the <diagram>. False if the old one cannot be found (moved or deleted by hand).
    largo: room for it; testo: plain text of an <input>; crea: function(x, y, size, text) that makes one.
    """
    v = [(float(i.get("y") or 0), float(i.get("x") or 0), i, testo(i.get("text"))) for i in pagina.findall("inputs/input")]
    centro = lambda p: p[1] + 4 + g.preciso(p[3], float((i_font(p[2]) or "8"))) / 2
    sopra = sorted((p for p in v if y - 125 <= p[0] <= y - 62 and abs(centro(p) - x) <= 12), key=lambda p: p[0])
    entra = sorted((p for p in v if y + 50 <= p[0] <= y + 100 and abs(centro(p) - x) <= 12), key=lambda p: p[0])      # under the inputs
    sotto = sorted((p for p in v if p[0] > y and abs(p[1] + 40 - x) < 20), key=lambda p: p[0])     # where the first versions wrote it
    piatto = lambda s: re.sub(r"\W+", "", s).upper()
    for gruppo in (sopra, entra, sotto):
        if not gruppo:
            continue
        ora = piatto("".join(p[3] for p in gruppo))
        if gruppo is sotto and ora != piatto(vecchia):
            continue
        if ora != piatto(vecchia) and not piatto(vecchia).startswith(ora[:-1] or "?"):
            return False                # rewritten by hand
        padre = pagina.find("inputs")
        for p in gruppo:
            padre.remove(p[2])
        if gruppo is not sotto:
            r, pt, passo = g.sopra(nuova, largo)
            for h, w in enumerate(r):
                padre.append(crea(round(x - g.preciso(w, pt) / 2 - 4), y - 70 - (len(r) - 1 - h) * passo if gruppo is sopra else y + 54 + h * passo, pt, w))
        else:
            for h, w in enumerate(g.a_capo(nuova, 8, 118)):
                padre.append(crea(x - 40, gruppo[0][0] + h * 20, 8, w))
        return True
    return False


def i_font(i):
    """Size in points of an <input>."""
    v = (i.get("font") or "").split(",")
    return v[1] if len(v) > 1 else None
