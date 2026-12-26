"""Repeated wire numbers: decides which ones stay visible when many wires of the same page carry the same number.

Used by the "Parametri" tab of controlla_qet.py. Only the visibility of the text changes (displaytext), never the number.
The code was written with Claude (Anthropic).
"""
import collections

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


def _posti(c, fili, numero, num):
    """Where the number must be read: [set of wires, one of which stays visible]. fili: {index: wire} of one number, connected, on one page."""
    a_capo = collections.defaultdict(set)
    for i, f in fili.items():
        a_capo[f[2]].add(i)
        a_capo[f[3]].add(i)
    # wires joined without crossing a terminal: the row of the common side
    v = [list(x) for x in a_capo.values()]
    file_ = {i: frozenset(g) for g in _gruppi([(x[0], y) for x in v for y in x[1:]], fili) for i in g}
    r = []
    for u in {e[0] for e in a_capo}:
        s = c.simboli[u]
        if s.tipo in RIMANDI:
            r += [a_capo[e] for e in a_capo if e[0] == u]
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
    return r


def doppi(c, num, saltata, pagine=None, numeri=None, rimostrati=()):
    """[(page, number, [wires that stay visible], [wires to hide])]. num: cleans a wire number; saltata(page) -> leave it alone;
    pagine, numeri: only these (numeri: function); rimostrati: keys of the wires the user has shown again.
    """
    per, r = collections.defaultdict(dict), []
    for i, f in enumerate(c.fili):
        n = num(f[1])
        if n and not saltata(f[0]) and (pagine is None or f[0].folio in pagine) and (numeri is None or numeri(n)):
            per[(f[0].i, n)][i] = f
    for (_, n), fili in sorted(per.items()):
        # connected through their ends, and through the symbols that have the same number on more than one terminal
        a_simbolo = collections.defaultdict(list)
        for i, f in fili.items():
            for e in f[2:4]:
                if c.simboli[e[0]].tipo not in RIMANDI:
                    a_simbolo[e[0]].append(i)
        for g in _gruppi([(v[0], x) for v in a_simbolo.values() for x in v[1:]], fili):
            gruppo = {i: fili[i] for i in g}
            visibili = {i for i in g if gruppo[i][4].get("displaytext") != "0"}
            miei = {i for i in visibili if chiave(gruppo[i][4]) in rimostrati}      # besides the ones chosen here, not in their place
            visibili -= miei
            if len(visibili) < 2:
                continue
            restano = set()
            posti = [p & visibili for p in _posti(c, gruppo, n, num)]
            posti = [p for p in posti if p] or [visibili]
            for p in sorted(posti, key=lambda p: (len(p), min(p))):
                if not p & restano:         # the wire that serves more places, then the longest
                    restano.add(max(p, key=lambda i: (sum(i in q and not q & restano for q in posti), _lungo(c, gruppo[i]), -i)))
            via = visibili - restano
            if via:
                r.append((gruppo[g[0]][0], n, [gruppo[i] for i in sorted(restano | miei)], [gruppo[i] for i in sorted(via)]))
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
