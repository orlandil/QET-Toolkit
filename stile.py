"""Look of all the pages: colours, buttons, boxes, top bar and result box. Light and dark follow the computer.

THREE IDEAS
  - The coloured bar at the top never changes; in the page colour is used only for what needs attention.
  - Each tab has one main button (class p). The others are grey, the ones that throw work away are red (class via).
  - The result box (esito) is the biggest text of the page: it says what was found. The explanation above it is quieter.

Icons are drawn with CSS, so a script can change the text of a button without losing its icon: class "i i-ok".
Standard library only. The code was written with Claude (Anthropic).
"""
import base64
import html
import urllib.parse
from pathlib import Path

NOME = "QET Toolkit"
# The browser itself refuses whatever is not on this page or on the program that serves it: no address outside this computer, not even by mistake.
REGOLE = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src %s; form-action 'none'; base-uri 'none'"
PROTEZIONE = (("Content-Security-Policy", REGOLE % "'self'" + "; frame-ancestors 'none'"), ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"))
# for the report saved as a file, which no program serves
PROTEZIONE_FILE = '<meta http-equiv=Content-Security-Policy content="%s">' % REGOLE % "'none'"
# drawings 24 x 24, lines only
ICONE = {
    "ok": "M5 13l4 4L19 7",
    "apri": "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
    "annulla": "M9 14l-5-5 5-5M4 9h10a6 6 0 0 1 0 12h-3",
    "riparti": "M4 5v5h5M5 15a8 8 0 1 0 1-8l-2 3",
    "errore": "M12 7v6M12 17h.01M12 2.5a9.5 9.5 0 1 0 0 19a9.5 9.5 0 1 0 0-19",
    "motore": "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18M8 16V8l4 5 4-5v8",
    "plc": "M4 5h16v14H4zM9 5v14M13 9h3M13 12h3M13 15h3M6.5 9v0M6.5 12v0M6.5 15v0",
    "morsetti": "M3 7h18v10H3zM9 7v10M15 7v10M6 3v4M12 3v4M18 3v4M6 17v4M12 17v4M18 17v4",
    "schema": "M6 3h9l4 4v14H6zM15 3v4h4M9 12h7M9 16h7",
    "distinta": "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
    "confronto": "M8 4L4 8l4 4M4 8h15M16 12l4 4-4 4M20 16H5",
    "dati": "M4 5h16v14H4zM4 10h16M4 14.5h16M10 5v14",
    "piu": "M12 5v14M5 12h14",
    "giu": "M12 4v11M7 10l5 5 5-5M5 20h14",
    "su": "M12 15V4M7 9l5-5 5 5M5 20h14",
    "salva": "M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6",
}


def _disegno(d):
    """Address of an icon, to be used as a CSS mask."""
    return "url(\"data:image/svg+xml,%s\")" % urllib.parse.quote(
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='#000' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'><path d='%s'/></svg>" % d)


# --f page, --c1 boxes, --es result box, --c2 buttons and fields, --c3 the same under the mouse, --t text, --s quiet text, --b lines,
# --e errors, --a to be checked, --i links and information, --v main colour (--vt text on it), --et text on --e
_CHIARO = "--f:#f2f6f6;--c1:#fff;--es:#dde8e8;--c2:#e2eaea;--c3:#d0dcdc;--t:#15201f;--s:#56676a;--b:#d3dede;--e:#b3261e;--et:#fff;--a:#8a5a00;--i:#1c6791;--v:#0f766e;--vt:#fff"
_SCURO = "--f:#14181a;--c1:#1c2225;--es:#2a3337;--c2:#2a3337;--c3:#364146;--t:#eef2f3;--s:#97a4a9;--b:#2f393d;--e:#ff7a6e;--et:#2a0703;--a:#ffb020;--i:#7cc4e8;--v:#2cc4b1;--vt:#04211d"

BASE = """:root{color-scheme:light dark;%s}@media(prefers-color-scheme:dark){:root{%s}}@media print{:root{color-scheme:light;--f:#fff;--c1:#fff;--es:#fff;--c2:#fff;--t:#000;--s:#444;--b:#bbb}}
body{background:var(--f);color:var(--t);font:16px/1.5 system-ui,sans-serif;max-width:1280px;margin:0 auto;padding:0 24px 40px}
h1{font-size:1.5rem;margin:0}h2{font-size:1.125rem;margin:0 0 2px}h2.tit{font-size:1.375rem;margin:32px 0 10px}p{margin:6px 0;color:var(--s)}small{color:var(--s);display:block}code{overflow-wrap:anywhere}[hidden]{display:none!important}
table{border-collapse:collapse;width:100%%}td,th{text-align:left;vertical-align:top;padding:8px 10px 8px 0;border-bottom:1px solid var(--b);overflow-wrap:anywhere}th{color:var(--s);font-weight:500;font-size:.8125rem}
button,.bot{font:inherit;font-weight:500;padding:8px 16px;border:0;border-radius:8px;background:var(--c2);color:var(--t);cursor:pointer}button:hover:not(:disabled){background:var(--c3)}
button.m{padding:5px 11px;font-size:.9rem}button:disabled{opacity:.45;cursor:default}:focus-visible{outline:2px solid var(--i);outline-offset:2px}
button.p{background:var(--v);color:var(--vt);font-weight:650;padding:10px 20px}button.p:hover:not(:disabled){background:color-mix(in srgb,var(--v) 85%%,var(--t))}
.i::before{content:"";display:inline-block;width:18px;height:18px;margin-right:8px;vertical-align:-3.5px;background:currentColor;-webkit-mask:var(--d) center/contain no-repeat;mask:var(--d) center/contain no-repeat}
input:not([type=checkbox]),select,textarea{font:inherit;color:inherit;background:var(--c2);border:1px solid transparent;border-radius:6px;padding:6px 10px;box-sizing:border-box}::placeholder{color:var(--s);opacity:.8}select{cursor:pointer}option{background:var(--c1);color:var(--t)}
input[type=checkbox]{width:18px;height:18px;margin:2px 0 0;vertical-align:middle;accent-color:var(--v)}label{cursor:pointer}summary{cursor:pointer;color:var(--i);margin:6px 0}
.marchio{display:flex;align-items:center;gap:12px;background:#0f766e;color:#fff;margin:0 0 10px;padding:14px 0;box-shadow:0 0 0 100vmax #0f766e;clip-path:inset(0 -100vmax)}
.marchio img{width:40px;height:40px;border-radius:10px;box-shadow:0 0 0 1px #ffffff30}.marchio .nm{flex:1;min-width:0}.marchio h1{font-size:1.4rem;line-height:1.2;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.marchio p{margin:2px 0 0;font-size:.875rem;line-height:1.35;color:#d5efec}.marchio p b{color:#fff;font-weight:600;overflow-wrap:anywhere}.marchio button{padding:8px 13px;background:#0a5a54;color:#fff}.marchio button:hover:not(:disabled){background:#084a45}
.marchio button.via{background:transparent;color:#ffe1dd;box-shadow:inset 0 0 0 1px #ffe1dd90}.marchio button.via:hover{background:#7a1f18}.marchio button.fine{background:#ffb020;color:#2b1a00;font-weight:650;margin-left:12px}.marchio button.fine:hover:not(:disabled){background:#ffc354}
.marchio :focus-visible{outline-color:#fff}.marchio select{background:transparent;color:#fff;font-size:.875rem;padding:4px 6px;margin-left:auto}.marchio button~select{margin-left:0}@media(max-width:1000px){.marchio{flex-wrap:wrap}.marchio .nm{flex-basis:70%%}.marchio button.fine{margin-left:0}}
.spi{font-size:.9rem;margin:14px 0 12px}.riq{background:var(--c1);border-radius:14px;padding:16px 20px 12px;margin:0 0 16px}.riq>p{font-size:.9rem}.riq tr:last-child td{border-bottom:0}
.esito{display:flex;align-items:center;gap:20px;background:var(--es);border-radius:14px;padding:18px 24px;margin:0 0 16px}.esito .ic{flex:none;display:grid;place-items:center;width:52px;height:52px;border-radius:50%%;color:var(--s);background:color-mix(in srgb,currentColor 16%%,transparent)}
.esito .i::before{width:32px;height:32px;margin:0}.esito.v .ic{color:var(--v)}.esito.a .ic{color:var(--a)}.esito.e .ic{color:var(--e)}.esito b{display:block;font-size:1.75rem;line-height:1.2;font-weight:700;letter-spacing:-.01em}.esito .tx span{display:block;margin-top:4px;color:color-mix(in srgb,var(--t) 78%%,var(--es))}
.esito .conti{margin-left:auto;display:flex;gap:28px;text-align:center;font-size:.875rem}.esito .conti i{display:block;font-style:normal;font-size:1.75rem;font-weight:700;line-height:1.15}@media(max-width:800px){.esito{flex-wrap:wrap}.esito .conti{margin-left:0}}
.errore{color:var(--e)}.attenzione{color:var(--a)}.info{color:var(--i)}.fatto{color:var(--v);font-weight:600}.piede{font-size:.8125rem;margin-top:28px}
@media print{body{font-size:11pt;max-width:none;padding:0}.marchio{background:none;color:#000;box-shadow:none;clip-path:none;padding:0}.marchio p,.marchio p b{color:#000}.marchio button,.marchio select{display:none}.riq,.esito{padding:0;margin-bottom:12pt}tr{break-inside:avoid}}
""" % (_CHIARO, _SCURO) + "".join(".i-%s{--d:%s}" % (k, _disegno(d)) for k, d in ICONE.items()) + "\n"


def icona():
    """Icon of the program as an address to embed in the page ("" if the file is missing)."""
    f = Path(__file__).resolve().parent / "immagini/icona.svg"
    return "data:image/svg+xml;base64," + base64.b64encode(f.read_bytes()).decode() if f.exists() else ""


def testata(titolo, sotto="", pulsanti="", dati=False):
    """Coloured bar at the top. sotto, pulsanti: HTML; dati: the title is a name of the user, not to be translated."""
    x = icona()
    return "<div class=marchio>%s<div class=nm><h1%s>%s</h1>%s</div>%s</div>" % (
        "<img src='%s' alt='%s'>" % (x, NOME) if x else "", " translate=no" if dati else "", html.escape(titolo), "<p>%s</p>" % sotto if sotto else "", pulsanti)


def esito(tono, icona_, titolo, testo="", conti=(), id_=""):
    """Result box. tono: "" nothing to say, "v" fine, "a" to be checked, "e" errors; conti: [(number, name, class)] on the right."""
    return "<div class='esito %s'%s><div class='ic i i-%s'></div><div class=tx><b>%s</b><span>%s</span></div>%s</div>" % (
        tono, " id=" + id_ if id_ else "", icona_, html.escape(titolo), html.escape(testo),
        "<div class=conti>%s</div>" % "".join("<div><i class=%s>%d</i>%s</div>" % (k, n, html.escape(t)) for n, t, k in conti) if conti else "")
