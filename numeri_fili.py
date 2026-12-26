"""Wire numbers: which ones stay visible when many wires of a page carry the same number, and where they are written.

Used by the "Parametri" tab of controlla_qet.py. Only the text changes (displaytext, userx, usery, rotation), never the number or the wire.
The code was written with Claude (Anthropic).
"""
import collections
import html
import re

RIMANDI = ("next_report", "previous_report")


def chiave(f):
    """A wire is recognised by its two ends, in any order. f: <conductor>."""
    return "|".join(sorted((f.get("element%s" % k) or "") + (f.get("terminal%s" % k) or "") for k in "12"))


def _gruppi(coppie, tutti):
    """Connected sets. coppie: [(a, b)] things that go together; tutti: every thing."""
    vicini, visti, r = collections.defaultdict(set), set(), []
    for a, b in coppie:
        vicini[a].add(b)
        vicini[b].add(a)
    for x in tutti:
        if x in visti:
            continue
        g, da_fare = [], [x]
        visti.add(x)
        while da_fare:
            y = da_fare.pop()
            g.append(y)
            nuovi = vicini[y] - visti
            visti |= nuovi
            da_fare += nuovi
        r.append(g)
    return r


def _lungo(c, f):
    a, b = (c.simboli[e[0]].term[e[1]] for e in f[2:4])
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])


def _abbina(posti, fili):
    """Gives each place a wire of its own, as far as possible; the first places come first. fili: {place: [wires, the best first]} -> {wire: place}."""
    preso = {}

    def cerca(p, visti):
        for i in fili[p]:
            if i not in visti:
                visti.add(i)
                if i not in preso or cerca(preso[i], visti):
                    preso[i] = p
                    return True
        return False
    for p in posti:
        cerca(p, set())
    return preso


def _posti(c, fili, numero, num):
    """Where the number must be read: [set of wires, one of which stays visible], those of the terminals and those of the arrows. fili: {index: wire} of one number, connected, on one page."""
    a_capo = collections.defaultdict(set)
    for i, f in fili.items():
        a_capo[f[2]].add(i)
        a_capo[f[3]].add(i)
    # wires joined without crossing a terminal: the row of the common side
    v = [list(x) for x in a_capo.values()]
    file_ = {i: frozenset(g) for g in _gruppi([(x[0], y) for x in v for y in x[1:]], fili) for i in g}
    r, frecce = [], []
    for u in {e[0] for e in a_capo}:
        s = c.simboli[u]
        if s.tipo in RIMANDI:
            frecce += [a_capo[e] for e in a_capo if e[0] == u]
        elif s.tipo == "terminal":
            altri = {num(f[1]) for k in range(len(s.term)) for f in c.fili_di[(u, k)]} - {"", numero}
            lati = [e for e in a_capo if e[0] == u]
            # a side joined to other terminals is the common one: a number for the whole row is enough, unless the number changes across the terminal
            comune = [e for e in lati if len(a_capo[e]) > 1 or any(c.simboli[z[0]].tipo == "terminal" for i in a_capo[e] for z in fili[i][2:4] if z[0] != u)]
            for e in lati:
                if altri:           # every wire: one yes and one no along the row would look random
                    r += [{i} for i in a_capo[e]]
                else:
                    r.append(set(file_[next(iter(a_capo[e]))]) if e in comune and len(comune) < len(lati) else a_capo[e])
    return r, frecce


def doppi(c, num, saltata, pagine=None, numeri=None, rimostrati=(), nostri=(), tolti=()):
    """[(page, number, [wires that stay visible], [wires to hide], [wires to show again])]. num: cleans a wire number; saltata(page) -> leave it alone;
    pagine, numeri: only these (numeri: function); rimostrati: keys of the wires the user has shown again; nostri: keys of those hidden by this program;
    tolti: keys of those shown again by this program and hidden by the user.
    A wire is shown again if its number is no longer visible anywhere, or if a place that needs it has lost the one it had.
    """
    per, r = collections.defaultdict(dict), []
    for i, f in enumerate(c.fili):
        n = num(f[1])
        if n and n != "_" and not saltata(f[0]) and (pagine is None or f[0].folio in pagine) and (numeri is None or numeri(n)):
            per[(f[0].i, n)][i] = f
    for (_, n), fili in sorted(per.items()):
        # connected through their ends, and through the symbols that have the same number on more than one terminal
        a_simbolo = collections.defaultdict(list)
        for i, f in fili.items():
            for e in f[2:4]:
                a_simbolo[e[0]].append(i)
        for g in _gruppi([(v[0], x) for v in a_simbolo.values() for x in v[1:]], fili):
            gruppo = {i: fili[i] for i in g}
            all_inizio = {i for i in g if gruppo[i][4].get("displaytext") != "0"}
            miei = {i for i in all_inizio if chiave(gruppo[i][4]) in rimostrati}      # besides the ones chosen here, not in their place
            pronti = {i for i in set(g) - all_inizio if chiave(gruppo[i][4]) not in tolti and (not all_inizio or chiave(gruppo[i][4]) in nostri)}
            visibili = all_inizio - miei
            if len(visibili) < 2 and not pronti:
                continue
            tutti_posti, tutte_frecce = _posti(c, gruppo, n, num)
            for _ in range(5):          # until nothing changes: a wire shown again may make another one superfluous
                buoni = visibili | pronti
                posti, frecce = ([p & buoni for p in v if p & visibili or (p & pronti and not p & miei)] for v in (tutti_posti, tutte_frecce))
                prima = posti + frecce or ([buoni] if visibili or not miei else [])
                restano = set()
                for p in sorted(posti or prima[:0 if frecce else 1], key=lambda p: (len(p), min(p))):
                    if not p & restano:         # one already visible, then the wire that serves more places, then the longest
                        restano.add(max(p, key=lambda i: (i in visibili, sum(i in q and not q & restano for q in prima), _lungo(c, gruppo[i]), -i)))
                # every arrow has its own number, if there is a wire that is not already the one of a terminal
                liberi = {k: sorted(p - restano, key=lambda i: (i not in visibili, -_lungo(c, gruppo[i]), i)) for k, p in enumerate(frecce)}
                restano |= set(_abbina(sorted(liberi, key=lambda k: (len(liberi[k]), min(frecce[k]))), liberi))
                if restano == visibili:
                    break
                pronti, visibili = (pronti | visibili) - restano, restano
            via, mostra = all_inizio - miei - visibili, visibili - all_inizio
            if via or mostra:
                r.append((gruppo[g[0]][0], n, [gruppo[i] for i in sorted(visibili | miei)], [gruppo[i] for i in sorted(via)], [gruppo[i] for i in sorted(mostra)]))
    return r


def rimostrati(c, memoria):
    """Wires hidden before and now visible: the user wants to see them. memoria: [[keys hidden together on a page]].
    If all of a page are visible again it was an "Undo", or the page was made again: they do not count.
    """
    adesso = {chiave(f[4]): f[4].get("displaytext") != "0" for f in c.fili}
    r, nascosti = set(), {k for k, v in adesso.items() if not v}
    for v in memoria:
        if nascosti & set(v):
            r |= {k for k in v if adesso.get(k)}
    return r


# ---------------- where the numbers are written ----------------
# Orientations of QElectroTech: 0 north, 1 east, 2 south, 3 west
VERSO = ((0, -1), (1, 0), (0, 1), (-1, 0))
MARGINE, STACCO, VICINO, LONTANO = 4, 4, 12, 80     # px: margin QET leaves around a text; gap from terminal or arrow; "next to the wire"; "near the terminal"


SPORGE = 12         # how much a number may stick out over an arrow, px


def _tondo(v):
    """Rounds as C++ does, halves away from zero."""
    return int(v + 0.5) if v >= 0 else -int(-v + 0.5)


def percorso(c, f):
    """Points of the wire from its first to its second end: the saved segments, otherwise the same route QElectroTech calculates."""
    capi = []
    for u, k in f[2:4]:
        s, t = c.simboli[u], c.simboli[u].term[k]
        o = int(float(s.xml.findall("terminals/terminal")[k].get("orientation") or 0))
        capi.append(((t["x"], t["y"]), (o + s.giri) % 4))
    (p1, o1), (p2, o2) = capi
    seg = f[4].findall("segment")
    # the saved route starts from the tip of the terminal: in the file its point may be 4 px behind
    punta = lambda p, o, n: (p[0] + n * VERSO[o][0], p[1] + n * VERSO[o][1])
    for k1, k2 in ((0, 0), (4, 4), (4, 0), (0, 4)) if seg else ():
        v, fine = [punta(p1, o1, k1)], punta(p2, o2, k2)
        for s in seg:
            n = float(s.get("length") or 0)
            v.append((v[-1][0] + n, v[-1][1]) if s.get("orientation") == "horizontal" else (v[-1][0], v[-1][1] + n))
        if abs(v[-1][0] - fine[0]) < 2 and abs(v[-1][1] - fine[1]) < 2:
            return v

    def esce(p, o):
        """The first 10 px follow the terminal, up to the grid."""
        dx, dy = VERSO[o]
        return (_tondo((p[0] + 10 * dx) / 10) * 10 if dx else p[0], _tondo((p[1] + 10 * dy) / 10) * 10 if dy else p[1])

    def griglia(a, b):
        return int(_tondo(a + b) / 2) // 10 * 10
    if (o1 - o2) % 4 == 2 and (p1[1] == p2[1] if o1 % 2 else p1[0] == p2[0]) and (p2[0] - p1[0]) * VERSO[o1][0] + (p2[1] - p1[1]) * VERSO[o1][1] > 0:
        return [p1, p2]
    n1, n2 = esce(p1, o1), esce(p2, o2)
    gira = n1[0] > n2[0]
    a, b, a0, b0, oa, ob = (n2, n1, p2, p1, o2, o1) if gira else (n1, n2, p1, p2, o1, o2)
    N, E, SUD, O = range(4)
    if a[1] < b[1]:
        if oa == N and ob in (SUD, O) or oa == E and ob == O:
            x = griglia(a[0], b[0])
            v = [(x, a[1]), (x, b[1])] if _tondo(a[0]) != _tondo(b[0]) else []
        elif oa == SUD and ob in (N, E) or oa == O and ob == E:
            y = griglia(a[1], b[1])
            v = [(a[0], y), (b[0], y)]
        else:
            v = [(b[0], a[1])] if oa in (N, E) and ob in (N, E) else [(a[0], b[1])]
    elif oa == O and ob in (E, SUD) or oa == N and ob == SUD:
        y = griglia(a[1], b[1])
        v = [(a[0], y), (b[0], y)] if _tondo(a[1]) != _tondo(b[1]) else []
    elif oa == E and ob in (O, N) or oa == SUD and ob == N:
        x = griglia(a[0], b[0])
        v = [(x, a[1]), (x, b[1])] if _tondo(a[0]) != _tondo(b[0]) else []
    else:
        v = [(a[0], b[1])] if oa in (O, N) and ob in (O, N) else [(b[0], a[1])]
    v = [a0, a] + v + [b, b0]
    return v[::-1] if gira else v


def _tratti(v):
    """Stretches of a route, without the empty ones and with those in line joined."""
    r = []
    for a, b in zip(v, v[1:]):
        if a == b:
            continue
        if r and (r[-1][0][0] == r[-1][1][0] == b[0] or r[-1][0][1] == r[-1][1][1] == b[1]):
            r[-1] = (r[-1][0], b)
        else:
            r.append((a, b))
    return r


def _rett(*p):
    """Rectangle (left, top, right, bottom) around the points."""
    return min(x for x, _ in p), min(y for _, y in p), max(x for x, _ in p), max(y for _, y in p)


def _vuoto(a, b):
    """Distance between two rectangles, 0 when they touch."""
    return max(b[0] - a[2], a[0] - b[2], 0) + max(b[1] - a[3], a[1] - b[3], 0)


def _coperti(a, b, di=0.0):
    """Do two rectangles overlap for more than the share di of the smaller one?"""
    x, y = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if x <= 0.5 or y <= 0.5:
        return False
    return x * y > di * max(1, min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])))


def _a_fianco(q, t):
    """Is the text q beside the stretch t of a wire? Beyond its end it would seem to belong to the next wire."""
    x, y = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
    return _vuoto(q, t) <= VICINO and (t[1] <= y <= t[3] if t[0] == t[2] else t[0] <= x <= t[2])


def _ingombro(testo, pt, largo):
    """Width and height of a text as QElectroTech draws it, margin included."""
    return largo(testo, pt) + 2 * MARGINE, pt * 4 / 3 * 1.17 * max(1, len(testo.split("\n"))) + 2 * MARGINE


def _girato(x, y, w, h, gradi):
    """Rectangle of a text written from (x, y) and turned around that point."""
    g = round(gradi / 90) % 4
    return {0: (x, y, x + w, y + h), 1: (x - h, y, x, y + w), 2: (x - w, y - h, x, y), 3: (x, y - w, x + h, y)}[g]


def _numero_di(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _del_numero(v):
    """The stretch of the route v in the middle of which QElectroTech writes the number: the first of the longest segments, those in line not joined."""
    r = _tratti(v)
    return r[0] if len(r) == 1 else max(zip(v, v[1:]), key=lambda t: abs(t[0][0] - t[1][0]) + abs(t[0][1] - t[1][1]), default=None)


def _angolo(e, tratto):
    """Rotation of the number of the wire e. tratto: see _del_numero."""
    a, b = tratto
    return int(_numero_di(e.get("rotation") if e.get("userx") is not None else None, 270 if a[0] == b[0] else 0)) % 360


def _adesso(f, tratto, w, h):
    """Rectangle of the number as it is now: where the user left it, or in the middle of the longest stretch as QElectroTech does."""
    e = f[4]
    a, b = tratto
    if e.get("userx") is not None:
        return _girato(_numero_di(e.get("x"), 0) + _numero_di(e.get("userx"), 0), _numero_di(e.get("y"), 0) + _numero_di(e.get("usery"), 0), w, h,
                       _numero_di(e.get("rotation"), 270 if a[0] == b[0] else 0))
    x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    if a[0] == b[0]:
        x -= h if e.get("vertical-alignment") == "AlignLeft" else 0
        return _girato(x, y + w / 2, w, h, 270)
    y -= h if e.get("horizontal-alignment") == "AlignTop" else 0
    return _girato(x - w / 2, y, w, h, 0)


def _scritte_simboli(simboli, largo):
    """Rectangles of the texts of the symbols: a number must not end up on a label."""
    r = []
    for s in simboli:
        for t in s.xml.findall("dynamic_texts/dynamic_elmt_text"):
            testo = (t.findtext("text") or "").strip()
            if not testo or t.get("visible") == "false":
                continue
            pt = _numero_di(t.get("font_size"), None) or _numero_di(((t.get("font") or "").split(",") + [""])[1], 9)
            w, h = _ingombro(testo, pt, largo)
            x, y = _numero_di(t.get("x"), 0), _numero_di(t.get("y"), 0)
            for _ in range(s.giri % 4):
                x, y = -y, x
            r.append(_girato(s.x + x, s.y + y, w, h, _numero_di(t.get("rotation"), 0) + (0 if t.get("keep_visual_rotation") == "true" else 90 * s.giri)))
    return r


def _scritte_pagina(pagina, largo):
    """Rectangles of the texts written by hand on the page."""
    r = []
    for t in pagina.xml.findall("inputs/input"):
        testo, pt = t.get("text") or "", _numero_di(((t.get("font") or "").split(",") + [""])[1], 9)
        if "<html" in testo.lower():
            corpo = re.sub(r"(?is)^.*?<body[^>]*>|</body>.*$", "", testo)
            pt = max([float(x) for x in re.findall(r"font-size:\s*([\d.]+)pt", corpo)] or [float(x) for x in re.findall(r"font-size:\s*([\d.]+)pt", testo)] or [pt])
            testo = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)</p>\s*|<br\s*/?>", "\n", corpo)))
        if testo.strip():
            r.append(_girato(_numero_di(t.get("x"), 0), _numero_di(t.get("y"), 0), *_ingombro(testo.rstrip("\n"), pt, largo), _numero_di(t.get("rotation"), 0)))
    return r


def _assegna(c, fili, numero, buono, num):
    """Which end each number is written at: {wire: end}. First the arrows with only one wire, then the terminals where the number changes,
    then the other arrows, then the other terminals: those can be read on their other side too. Each number serves one end."""
    capi = collections.defaultdict(list)
    for i, f in fili.items():
        for e in f[2:4]:
            t = c.simboli[e[0]].tipo
            if t == "terminal" or t in RIMANDI:
                capi[e].append(i)
    def turno(e):
        s = c.simboli[e[0]]
        if s.tipo in RIMANDI:
            return 1 if len(capi[e]) == 1 else 3
        return 2 if {num(f[1]) for k in range(len(s.term)) for f in c.fili_di[(e[0], k)]} - {"", numero} else 4
    preso = _abbina(sorted(capi, key=lambda e: (turno(e), not any(buono(i, e) for i in capi[e]), str(e))),
                    {e: sorted(v, key=lambda i: (not buono(i, e), i)) for e, v in capi.items()})
    for i, f in fili.items():
        if i not in preso:
            v = [e for e in f[2:4] if e in capi]
            if v:
                preso[i] = v[0]
    return preso


def _confusi(tutti, tratti, num):
    """Wires without a route of their own in the file, with a middle stretch on the same line as another wire: QElectroTech 0.200 spreads them
    while drawing, so only their first and last stretches are certain."""
    def insieme(t, z):
        for k in (0, 1):            # same column or same row, for a part at least
            if t[0][k] == t[1][k] and z[0][k] == z[1][k] and abs(t[0][k] - z[0][k]) < 1:
                return min(max(t[0][1 - k], t[1][1 - k]), max(z[0][1 - k], z[1][1 - k])) - max(min(t[0][1 - k], t[1][1 - k]), min(z[0][1 - k], z[1][1 - k])) > 0
        return False
    return {i for i, f in tutti.items() if len(tratti[i]) > 2 and f[4].find("segment") is None
            and any(insieme(t, z) for j in tutti if num(tutti[j][1]) != num(f[1]) for z in tratti[j] for t in tratti[i][1:-1])}


def _di_lato(q, tratti):
    """The stretch the text q is written beside, and its side: (stretch, "AlignLeft" | "AlignRight" | "AlignTop" | "AlignBottom")."""
    x, y = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
    a, b = min((t for t in tratti if _a_fianco(q, _rett(*t))), key=lambda t: _vuoto((x, y, x, y), _rett(*t)))
    if a[0] == b[0]:
        return (a, b), "AlignLeft" if x < a[0] else "AlignRight"
    return (a, b), "AlignTop" if y < a[1] else "AlignBottom"


def fuori_posto(c, num, largo, saltata, pagine=None, numeri=None, lati=(None, None), fissi=None):
    """Numbers written far from their own wire, or on top of one another: [(wire, x, y, rotation, symbol they go next to)].
    x, y, rotation: userx, usery and rotation of the wire in the file. A number already in its place is not moved. largo(text, points) -> px.
    lati: side wanted for the vertical wires (AlignLeft, AlignRight) and for the horizontal ones (AlignTop, AlignBottom), None = as they are.
    A number goes to the other side of its wire only if it finds room there. With x None the side of the wire is enough: QElectroTech places the number by itself.
    fissi: list that receives the numbers left on their side because there is no room: same tuples, with the place where they are.
    """
    per_pagina, di_pagina, r = collections.defaultdict(dict), collections.defaultdict(list), []
    for i, f in enumerate(c.fili):
        if not saltata(f[0]):
            per_pagina[f[0].i][i] = f
    for s in c.simboli.values():
        di_pagina[s.pag.i].append(s)
    for p, tutti in sorted(per_pagina.items()):
        if pagine is not None and next(iter(tutti.values()))[0].folio not in pagine:
            continue
        vie = {i: percorso(c, f) for i, f in tutti.items()}
        tratti = {i: _tratti(v) for i, v in vie.items()}
        fili = {i: f for i, f in tutti.items() if tratti[i] and f[4].get("displaytext") != "0" and num(f[1]) not in ("", "_")}
        mis = {i: _ingombro(f[1].strip(), _numero_di(f[4].get("numsize"), 7), largo) for i, f in fili.items()}
        scelto = {i: _del_numero(vie[i]) for i in fili}
        ora = {i: _adesso(f, scelto[i], *mis[i]) for i, f in fili.items()}
        accanto = {i: any(_a_fianco(ora[i], _rett(*t)) for t in tratti[i]) for i in fili}

        def punto(e):
            t = c.simboli[e[0]].term[e[1]]
            return t["x"], t["y"]

        def buono(i, e):
            if not accanto[i] or len(per[num(fili[i][1])]) == 1:       # a number written once can be anywhere on its wire
                return accanto[i]
            if c.simboli[e[0]].tipo in RIMANDI:         # on the stretch that leaves the arrow, if there is room
                t = tratti[i][0 if e == fili[i][2] else -1]
                centro = (ora[i][0] + ora[i][2]) / 2, (ora[i][1] + ora[i][3]) / 2
                # measured from its middle: a text standing on the stretch belongs to the wire that crosses it
                if abs(t[0][0] - t[1][0]) + abs(t[0][1] - t[1][1]) >= mis[i][0] + 2 - SPORGE and not (
                        _a_fianco(ora[i], _rett(*t)) and _vuoto(_rett(centro), _rett(*t)) <= mis[i][1] / 2 + VICINO / 2):
                    return False
            return _vuoto(ora[i], _rett(punto(e))) <= LONTANO
        per, dove = collections.defaultdict(dict), {}
        for i, f in fili.items():
            per[num(f[1])][i] = f
        for n, v in per.items():
            dove.update(_assegna(c, v, n, buono, num))
        def croci(q):
            """How many wires cross the text q."""
            return sum(max(t[0], q[0]) <= min(t[2], q[2]) and max(t[1], q[1]) <= min(t[3], q[3]) for j in tutti for t in (_rett(*t) for t in tratti[j]))

        # those in their place stay; of the ones on top of each other stays the one of the simplest wire, nearest to its end
        confusi = _confusi(tutti, tratti, num)
        incerti = {i for i in confusi if i in fili and fili[i][4].get("userx") is None}        # QElectroTech chooses, on a stretch that is not known here
        restano, attraversati = [], {i for i, (a, b, x, y) in ora.items() if croci((a + 2, b + 2, x - 2, y - 2))}
        for i in sorted(fili, key=lambda i: (len(tratti[i]), _vuoto(ora[i], _rett(punto(dove[i]))) if i in dove else 0, i)):
            if i not in attraversati and i not in incerti and (buono(i, dove[i]) if i in dove else accanto[i]) and not any(_coperti(ora[i], ora[j], 0.3) for j in restano):
                restano.append(i)
        scritti = [ora[i] for i in restano]
        ostacoli = _scritte_simboli(di_pagina[p], largo) + _scritte_pagina(next(iter(tutti.values()))[0], largo)

        def altro_lato(i):
            """Place of a number that is fine but on the wrong side: opposite to where it is, or a little further along the wire. None if there is no room."""
            (a, b), _ = girare[i]
            t, q, inpiedi = _rett(a, b), ora[i], a[0] == b[0]
            w, h = q[2] - q[0], q[3] - q[1]
            for d in (0, 10, -10, 20, -20, 30, -30, 40, -40):
                if inpiedi:
                    x, y = t[0] - (w if lati[0] == "AlignLeft" else 0), q[1] + d
                    if d and not t[1] <= y <= t[3] - h:
                        continue
                else:
                    x, y = q[0] + d, t[1] - (h if lati[1] == "AlignTop" else 0)
                    if d and not t[0] <= x <= t[2] - w:
                        continue
                n = (x, y, x + w, y + h)
                dentro = (x + 2, y + 2, x + w - 2, y + h - 2)
                if d and i in dove and len(per[num(fili[i][1])]) > 1 and _vuoto(n, _rett(punto(dove[i]))) > LONTANO:
                    continue
                if not (any(_coperti(n, ora_[j], 0.05) for j in ora_ if j != i) or any(_coperti(dentro, s) for s in ostacoli) or croci(dentro)):
                    return n, d
            return None
        girare, ora_ = {}, {i: ora[i] for i in restano}
        for i in restano:
            if any(lati) and (numeri is None or numeri(num(fili[i][1]))):
                t, lato = _di_lato(ora[i], tratti[i])
                if lati[t[0][0] != t[1][0]] not in (None, lato) and _angolo(fili[i][4], scelto[i]) in (0, 270):
                    girare[i] = t, lato
        fatto = True
        while girare and fatto:             # a number that moves may leave its room to the one beside
            fatto = False
            for i in sorted(girare):
                z = altro_lato(i)
                if z:
                    (x0, y0, _, y1), d = z
                    f, g = fili[i], _angolo(fili[i][4], scelto[i])
                    da_solo = f[4].get("userx") is None and not d
                    r.append((f, None if da_solo else round(x0 - _numero_di(f[4].get("x"), 0), 1), None if da_solo else round((y1 if g == 270 else y0) - _numero_di(f[4].get("y"), 0), 1),
                              g, c.simboli[dove.get(i, f[2])[0]]))
                    ora_[i], fatto = z[0], True
                    del girare[i]
        for i in girare:
            f, q = fili[i], ora[i]
            if fissi is not None:
                g = _angolo(f[4], scelto[i])
                fissi.append((f, round(q[0] - _numero_di(f[4].get("x"), 0), 1), round((q[3] if g == 270 else q[1]) - _numero_di(f[4].get("y"), 0), 1), g, c.simboli[f[2][0]]))
        scritti = list(ora_.values())
        for i in sorted(set(fili) - set(restano)):
            if numeri is not None and not numeri(num(fili[i][1])):
                scritti.append(ora[i])
                continue
            f, e = fili[i], dove.get(i, fili[i][2])
            v = tratti[i] if e == f[2] else [(b, a) for a, b in reversed(tratti[i])]
            meglio = None
            for k, (a, b) in enumerate(v):          # along the wire starting from its end, on one side and on the other
                if i in confusi and 0 < k < len(v) - 1:
                    continue
                lungo = abs(a[0] - b[0]) + abs(a[1] - b[1])
                inpiedi = a[0] == b[0]
                w, h = mis[i]
                ritto = inpiedi and re.search(r"\w", f[1])       # a "-" on its side would look like another sign
                passo = w if ritto or not inpiedi else h
                # beside an arrow with a short wire the number may start a little before the wire
                corto = lungo - passo - 2
                sporge = k == 0 and not inpiedi and c.simboli[e[0]].tipo in RIMANDI and -SPORGE <= corto < STACCO
                posti = [corto] if sporge else range(STACCO, max(STACCO, int(lungo - passo)) + 1, 10)
                voluto = lati[0 if inpiedi else 1]
                di_qua = (voluto or f[4].get("vertical-alignment" if inpiedi else "horizontal-alignment")) in ("AlignLeft", "AlignTop")
                # the side asked for is tried first, near the end; then both
                for d, prove in ([(d, (0,)) for d in posti if d <= LONTANO / 2] if voluto else []) + [(d, (0, 1)) for d in posti]:
                    for lato in prove:
                        verso = 1 if (b[1] > a[1] if inpiedi else b[0] > a[0]) else -1
                        da = (a[1] if inpiedi else a[0]) + verso * d
                        inizio = da if verso > 0 else da - passo
                        if inpiedi:
                            x = a[0] - ((h if ritto else w) if lato ^ di_qua else 0)
                            z = (x, inizio + passo, 270) if ritto else (x, inizio, 0)
                        else:
                            z = (inizio, a[1] - (h if lato ^ di_qua else 0), 0)
                        q = _girato(z[0], z[1], w, h, z[2])
                        dentro = (q[0] + 2, q[1] + 2, q[2] - 2, q[3] - 2)
                        male = (4 * sum(_coperti(q, s, 0.05) for s in scritti) + 3 * sum(_coperti(dentro, s) for s in ostacoli)
                                + 2 * croci(dentro) + 2 * (lungo < passo + STACCO and not sporge))
                        if meglio is None or (male, k) < meglio[0]:
                            meglio = ((male, k), z, q)
                    if meglio[0][0] == 0:
                        break
                if meglio[0][0] == 0:
                    break
            if i in attraversati - confusi and meglio[0][0] and accanto[i]:        # crossed by a wire, but there is nothing better
                scritti.append(ora[i])
                continue
            (x, y, g), q = meglio[1:]
            scritti.append(q)
            if i in incerti or _vuoto(q, ora[i]) or not _coperti(q, ora[i], 0.9):
                r.append((f, round(x - _numero_di(f[4].get("x"), 0), 1), round(y - _numero_di(f[4].get("y"), 0), 1), g, c.simboli[e[0]]))
    return r
