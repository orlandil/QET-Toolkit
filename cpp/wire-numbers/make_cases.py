"""Writes cases.json: folios and what numeri_fili.py decides about them, for the test of the C++ version.

    python3 make_cases.py [how many random folios] [file to write]

The folios are those of the example project, with every number visible and with every number hidden, and random ones, always the same.
Written with Claude (Anthropic).
"""
import collections
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace as Obj

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import controlla_qet      # noqa: E402
import numeri_fili        # noqa: E402

KIND = {"terminal": "T", "next_report": "R", "previous_report": "R"}


def case(name, kinds, wires):
    """kinds: "OTR..."; wires: [[number, symbol, point, symbol, point, length, visible]]."""
    page = Obj(i=0, folio="1", titolo="")
    c = Obj(simboli={i: Obj(tipo={"T": "terminal", "R": "next_report"}.get(k, ""), term=range(9)) for i, k in enumerate(kinds)},
            fili=[(page, w[0], (w[1], w[2]), (w[3], w[4]), dict(displaytext=str(w[6]), n=i)) for i, w in enumerate(wires)], fili_di=collections.defaultdict(list))
    for f in c.fili:
        c.fili_di[f[2]].append(f)
        c.fili_di[f[3]].append(f)
    length, numeri_fili._lungo = numeri_fili._lungo, lambda _, f: wires[f[4]["n"]][5]
    try:
        r = numeri_fili.doppi(c, lambda n: n, lambda p: False)
    finally:
        numeri_fili._lungo = length
    hide, show = (sorted(w[4]["n"] for g in r for w in g[k]) for k in (3, 4))
    return dict(name=name, symbols=kinds, wires=wires, hide=hide, show=show)


def of_project(file):
    c = controlla_qet.Controllo(file)
    for p in c.pagine:
        fili = [f for f in c.fili if f[0] is p]
        ids = {u: i for i, u in enumerate(dict.fromkeys(e[0] for f in fili for e in f[2:4]))}
        kinds = "".join(KIND.get(c.simboli[u].tipo, "O") for u in ids)
        for visible in (1, 0) if fili else ():
            yield case("example, folio %s, %s" % (p.folio, "all visible" if visible else "all hidden"), kinds,
                       [[controlla_qet.num(f[1]), ids[f[2][0]], f[2][1], ids[f[3][0]], f[3][1], numeri_fili._lungo(c, f), visible] for f in fili])


def at_random(n):
    for k in range(n):
        g = random.Random(k)
        kinds = "".join(g.choice("OOTTR") for _ in range(g.randint(2, 12)))
        shown, wires = g.choice((0, 0.5, 1)), []
        for _ in range(g.randint(1, 16)):
            a, b = g.sample(range(len(kinds)), 2)
            wires.append([g.choice(("1", "1", "1", "2", "")), a, g.randint(0, 1), b, g.randint(0, 1), g.randint(1, 6) * 10, int(g.random() < shown)])
        yield case("random %d" % k, kinds, wires)


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "cases.json"
    v = [*of_project(HERE.parents[1] / "esempi" / "nastro_di_prova.qet"), *at_random(n)]
    out.write_text("[\n" + ",\n".join(json.dumps(x, separators=(",", ":")) for x in v) + "\n]\n", encoding="utf-8")
    print(len(v), "cases,", sum(bool(x["hide"]) for x in v), "with numbers to hide,", sum(bool(x["show"]) for x in v), "with numbers to show")
