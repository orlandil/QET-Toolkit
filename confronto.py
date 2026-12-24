"""Differences between two revisions of the same QElectroTech project. Used by the "Confronto" tab of controlla_qet.py.

Works on two "Controllo" objects (already checked projects) and never writes files. Standard library only.
The code was written with Claude (Anthropic)."""
import collections

from lingua import t as T
from tabella_excel import COMPONENTI, FILI

NUOVO, TOLTO, CAMBIATO = "nuovo", "tolto", "cambiato"
# order of the groups on the page and of the sheets in the Excel file
GRUPPI = ("Componenti", "Collegamenti", "Morsettiere", "Canali PLC", "Scritte", "Pagine e cartiglio", "Solo spostati nel disegno")
NOMI_INFO = dict(COMPONENTI, plc_address="Indirizzo PLC", plc_function="Funzione PLC", plc_t1="Pin PLC")
# wire attributes that matter to whoever wires the panel; the others are only looks
CAMPI_FILO = ("num", "conductor_section", "conductor_color", "cable")
CARTIGLIO = (("title", "Titolo"), ("author", "Autore"), ("date", "Data"), ("plant", "Installazione (=)"), ("locmach", "Posizione (+)"),
             ("indexrev", "Indice della revisione"), ("filename", "File"))


def _riga(v):
    return " ".join(str(v or "").split())


class _Lato:
    """One of the two projects, with the names used to describe its parts."""

    def __init__(self, c, escluso, testo):
        self.c, self.testo = c, testo
        # pages that only draw terminal strips are generated again each time: they are compared as strips, not as symbols
        self.simboli = [s for s in c.simboli.values() if not escluso(s.pag.titolo)]
        self.pagine = [p for p in c.pagine if not escluso(p.titolo)]

    def nome(self, s):
        """Label of the symbol; a contact without its own label takes the one of its coil."""
        if s.sigla:
            return s.sigla
        for u in s.link:
            m = self.c.simboli.get(u)
            if m is not None and m.sigla and s.tipo == "slave":
                return m.sigla
        return ""

    def descr(self, s):
        n = self.nome(s)
        return "%s (%s)" % (n, s.nome) if n else s.nome

    def capo(self, t):
        """Wire end as read on the drawing: KM1:A1, X1, or the page of an arrow."""
        s = self.c.simboli[t[0]]
        if s.tipo in ("next_report", "previous_report"):
            return "rimando %s" % s.pos
        m = s.term[t[1]]["nome"]
        return (self.nome(s) or "%s %s" % (s.nome, s.pos)) + (":" + m if m else "")


def _scritte(s):
    """Texts typed by hand on the symbol (rating, model...), without the ones QET copies from the fields."""
    return [_riga(d.findtext("text")) for d in s.xml.findall("dynamic_texts/dynamic_elmt_text")
            if d.get("text_from") == "UserText" and _riga(d.findtext("text")) and _riga(d.findtext("text")) != s.sigla]


def _accoppia(a, b):
    """{uuid of the old symbol: uuid of the new one}. First the same uuid, then the same label and drawing, then the same
    label only: a symbol deleted and drawn again is still the same device."""
    r = {s.uuid: s.uuid for s in a.simboli if s.uuid in {z.uuid for z in b.simboli}}
    chiavi = (lambda l, s: (l.nome(s).upper(), s.tipo_file, tuple(s.indirizzi), s.pag.titolo) if l.nome(s) else None,
              lambda l, s: (l.nome(s).upper(), s.tipo_file, tuple(s.indirizzi)) if l.nome(s) else None,
              lambda l, s: (l.nome(s).upper(), s.tipo) if l.nome(s) and s.tipo in ("simple", "master") else None,
              lambda l, s: (s.tipo_file, s.pag.titolo, s.pos.split("-")[-1]) if not l.nome(s) else None)
    for chiave in chiavi:
        presi, per = set(r.values()), [collections.defaultdict(list), collections.defaultdict(list)]
        for l, d, usati in ((a, per[0], r), (b, per[1], presi)):
            for s in l.simboli:
                k = chiave(l, s)
                if k and s.uuid not in usati:
                    d[k].append(s)
        for k, v in per[0].items():
            w = per[1].get(k, [])
            if len(v) == len(w):        # ambiguous groups are left alone
                ordine = lambda s: (s.pag.i, s.y, s.x)
                r.update((x.uuid, y.uuid) for x, y in zip(sorted(v, key=ordine), sorted(w, key=ordine)))
    return r


def _pagine(a, b, coppie):
    """{index of the old page: index of the new one}: the page with most symbols in common, otherwise the one with the same title."""
    voti = collections.Counter()
    for u, w in coppie.items():
        voti[(a.c.simboli[u].pag.i, b.c.simboli[w].pag.i)] += 1
    r = {}
    for (i, j), _ in voti.most_common():
        if i not in r and j not in r.values():
            r[i] = j
    for p in a.pagine:
        if p.i not in r:
            j = next((q.i for q in b.pagine if q.i not in r.values() and q.titolo == p.titolo), None)
            if j is not None:
                r[p.i] = j
    return r


def confronta(vecchio, nuovo, escluso, testo):
    """[dict(g=group, t=NUOVO/TOLTO/CAMBIATO, cosa, dove, prima, dopo)], sorted by group.
    escluso(title) -> True for the pages to skip; testo(html) -> plain text."""
    a, b = _Lato(vecchio, escluso, testo), _Lato(nuovo, escluso, testo)
    righe = []

    def segna(g, t, cosa, dove, prima="", dopo=""):
        righe.append(dict(g=g, t=t, cosa=cosa, dove=dove, prima=prima, dopo=dopo))

    coppie = _accoppia(a, b)
    pagine, arrivati = _pagine(a, b, coppie), set(coppie.values())
    gruppo = lambda s: "Canali PLC" if s.tipo == "slave" and s.e_plc else "Componenti"
    rimando = ("next_report", "previous_report")

    # ---- symbols
    for s in a.simboli:
        if s.uuid not in coppie and s.tipo not in rimando:
            segna(gruppo(s), TOLTO, a.descr(s), s.pos, prima=" · ".join(_scritte(s)))
    for z in b.simboli:
        if z.uuid not in arrivati and z.tipo not in rimando:
            segna(gruppo(z), NUOVO, b.descr(z), z.pos, dopo=" · ".join(_scritte(z)))
    for u, w in coppie.items():
        s, z = a.c.simboli[u], b.c.simboli[w]
        if s.tipo in rimando:
            continue
        for k in sorted(set(s.info) | set(z.info)):
            x, y = _riga(s.info.get(k)), _riga(z.info.get(k))
            if x != y and k != "formula":
                segna(gruppo(z), CAMBIATO, "%s: %s" % (b.descr(z), NOMI_INFO.get(k, k)), z.pos, x, y)
        x, y = collections.Counter(_scritte(s)), collections.Counter(_scritte(z))
        if x != y:
            segna(gruppo(z), CAMBIATO, "%s: scritte" % b.descr(z), z.pos, " · ".join((x - y).elements()), " · ".join((y - x).elements()))
        if s.tipo_file != z.tipo_file and s.nome != z.nome:
            segna(gruppo(z), CAMBIATO, "%s: simbolo" % b.descr(z), z.pos, s.nome, z.nome)
        if pagine.get(s.pag.i) != z.pag.i or s.pos.split("-")[-1] != z.pos.split("-")[-1]:
            segna("Solo spostati nel disegno", CAMBIATO, b.descr(z), z.pos, s.pos, z.pos)

    # ---- wires: the same wire joins the same two terminals
    # a terminal without a name is known by its place on the symbol: QET may write the terminals in a different order
    def posto(s, k):
        v = [(float(t.get("y")), float(t.get("x")), i) for i, t in enumerate(s.xml.findall("terminals/terminal"))]
        return s.term[k]["nome"] or [i for _, _, i in sorted(v)].index(k)

    def fili(l, trad):
        r = collections.defaultdict(list)
        for p, _, x, y, e in l.c.fili:
            if p in l.pagine:
                r[frozenset((trad.get(t[0], "-" + t[0]), posto(l.c.simboli[t[0]], t[1])) for t in (x, y))].append((p, x, y, e))
        return r
    fa, fb = fili(a, coppie), fili(b, {z.uuid: z.uuid for z in b.simboli})
    valori = lambda e: {k: _riga(e.get(k)) if _riga(e.get(k)) != "_" else "" for k in CAMPI_FILO}
    dati = lambda e: ", ".join(v for v in (valori(e)[k] for k in CAMPI_FILO[1:]) if v)
    filo = lambda e: "Filo %s" % (valori(e)["num"] or "senza numero")
    for l, qui, altri, t in ((a, fa, fb, TOLTO), (b, fb, fa, NUOVO)):
        for k, v in qui.items():
            for p, x, y, e in v[len(altri.get(k, ())):]:
                r = " – ".join(sorted((l.capo(x), l.capo(y)))) + (" (%s)" % dati(e) if dati(e) else "")
                segna("Collegamenti", t, filo(e), "pag. " + p.folio, **{"prima" if t == TOLTO else "dopo": r})
    for k, v in fa.items():
        for (_, _, _, e), (p, x, y, f) in zip(v, fb.get(k, ())):
            for c in CAMPI_FILO:
                m, n = valori(e)[c], valori(f)[c]
                if m != n:
                    segna("Collegamenti", CAMBIATO, "%s – %s: %s" % (*sorted((b.capo(x), b.capo(y))), "Numero del filo" if c == "num" else FILI.get(c, c)), "pag. " + p.folio, m, n)

    # ---- terminal strips: terminals and their order
    ma, mb = ({m["nome"]: [_riga(l["n"]) for blocco in m["blocchi"] for l in blocco if _riga(l["n"])] for m in l.c.morsettiere_iniziali()} for l in (a, b))
    for n in sorted(set(ma) | set(mb)):
        x, y = ma.get(n), mb.get(n)
        if x is None or y is None:
            segna("Morsettiere", NUOVO if x is None else TOLTO, "Morsettiera %s" % n, n, " ".join(x or ()), " ".join(y or ()))
            continue
        meno, piu = collections.Counter(x) - collections.Counter(y), collections.Counter(y) - collections.Counter(x)
        for d, t in ((meno, TOLTO), (piu, NUOVO)):
            for v in d.elements():
                segna("Morsettiere", t, "Morsetto %s" % v, n, **{"prima" if t == TOLTO else "dopo": v})
        if not meno and not piu and x != y:
            segna("Morsettiere", CAMBIATO, "Ordine dei morsetti", n, " ".join(x), " ".join(y))

    # ---- pages, title blocks and free texts
    for p in a.pagine:
        if p.i not in pagine:
            segna("Pagine e cartiglio", TOLTO, "Pagina %s" % (p.titolo or "senza titolo"), "pag. " + p.folio)
    for p in b.pagine:
        if p.i not in pagine.values():
            segna("Pagine e cartiglio", NUOVO, "Pagina %s" % (p.titolo or "senza titolo"), "pag. " + p.folio)
    uguali = collections.OrderedDict()      # the same change on many pages becomes one row
    for i, j in sorted(pagine.items(), key=lambda v: v[1]):
        p, r = a.c.pagine[i], b.c.pagine[j]
        for k, t in CARTIGLIO:
            x, y = (_riga(z.xml.get(k)).replace("null", "") for z in (p, r))
            if x != y:
                uguali.setdefault((t, x, y), []).append(r.folio)
        xa, xb = ({(z.get("x"), z.get("y")): _riga(testo(z.get("text"))) for z in q.xml.findall("inputs/input")} for q in (p, r))
        for k in [k for k in xa if k in xb]:
            x, y = xa.pop(k), xb.pop(k)
            if x != y:
                segna("Scritte", CAMBIATO, "Testo sul foglio", "pag. " + r.folio, x, y)
        x, y = collections.Counter(xa.values()), collections.Counter(xb.values())       # moved texts are not a change
        for v in (x - y).elements():
            segna("Scritte", TOLTO, "Testo sul foglio", "pag. " + p.folio, prima=v)
        for v in (y - x).elements():
            segna("Scritte", NUOVO, "Testo sul foglio", "pag. " + r.folio, dopo=v)
    for (t, x, y), v in uguali.items():
        segna("Pagine e cartiglio", CAMBIATO, t, "pag. " + ", ".join(v), x, y)
    tipi = (NUOVO, TOLTO, CAMBIATO)
    return sorted(righe, key=lambda r: (GRUPPI.index(r["g"]), tipi.index(r["t"])))


def fogli(righe):
    """Sheets for tabella_excel.scrivi_xlsx: one per group, with an empty "Fatto" column to tick off while wiring."""
    r = []
    for g in GRUPPI:
        voci = collections.OrderedDict((str(n), ([T(x["t"]), T(x["cosa"]), T(x["dove"]), x["prima"], x["dopo"], ""], "", "", None, ()))
                                       for n, x in enumerate((x for x in righe if x["g"] == g), 1))
        if voci:
            r.append((g, [(t, None) for t in ("Tipo", "Cosa", "Dove", "Prima", "Adesso")] + [("Fatto", "fatto")], voci))
    return r
