"""Interface language. The program is written in Italian; every other language is a CSV file in the "lingue" folder.

lingue/<code>.csv has two columns: the Italian text and its translation. {1}, {2}... stand for the parts that change
(names, numbers); the translation can use them in any order. In the translation {1t} means "translate this part too" and
{1l} "this part is a list separated by , or ; : translate each item". In the Italian text {1n} matches a number only.

The same dictionary is used twice: by t() for what Python writes (Excel files, terminal, drawings) and by the script that
the pages carry in their <head>, which translates every text as soon as it appears. So the rest of the code never has to
think about languages. To add a language copy en.csv, change the name and translate the second column.
Standard library only. The code was written with Claude (Anthropic)."""
import csv
import functools
import json
import locale
import os
import re
import sys
from pathlib import Path

QUI = Path(__file__).resolve().parent
CARTELLA, SCELTA = QUI / "lingue", QUI / "personale" / "lingua.txt"
NOMI = {"it": "Italiano", "en": "English", "fr": "Français", "de": "Deutsch", "es": "Español", "pt": "Português", "nl": "Nederlands", "pl": "Polski", "cs": "Čeština"}
SEGNAPOSTO = re.compile(r"\{(\d)([tln]?)\}")
_attuale, _voci = None, {}


def disponibili():
    """{code: name} of the languages that can be chosen."""
    return {k: NOMI.get(k, k) for k in ["it"] + sorted(f.stem for f in CARTELLA.glob("*.csv"))}


def _del_computer():
    if sys.platform == "win32":
        try:
            import ctypes
            return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        except (AttributeError, OSError):
            return ""
    return next((os.environ[k] for k in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(k)), "")


def lingua():
    """Code in use: the one chosen on the page, otherwise the one of the computer, otherwise English."""
    global _attuale
    if _attuale is None:
        try:
            k = SCELTA.read_text(encoding="utf-8").strip()
        except OSError:
            k = ""
        for k in (k, _del_computer()[:2].lower(), "en", "it"):
            if k in disponibili():
                break
        _attuale = k
    return _attuale


def scegli(k):
    """Remembers the language chosen on the page (personale/lingua.txt)."""
    global _attuale
    if k not in disponibili():
        raise ValueError("lingua sconosciuta")
    SCELTA.parent.mkdir(exist_ok=True)
    SCELTA.write_text(k + "\n", encoding="utf-8")
    _attuale = k


def voci(k=None):
    """[(Italian, translation)] of a language."""
    k = k or lingua()
    if k not in _voci:
        r = []
        if k != "it":
            with open(CARTELLA / (k + ".csv"), encoding="utf-8-sig", newline="") as f:
                r = [(x[0], x[1]) for x in list(csv.reader(f, delimiter=";"))[1:] if len(x) > 1 and x[0] and x[1]]
        fisse = {a: b for a, b in r if not SEGNAPOSTO.search(a)}
        modelli = []
        for a, b in sorted((x for x in r if SEGNAPOSTO.search(x[0])), key=lambda x: -len(SEGNAPOSTO.sub("", x[0]))):     # the most specific first
            ordine = [m.group(1) for m in SEGNAPOSTO.finditer(a)]
            pezzi = re.split(r"(\{\d[tln]?\})", a)
            modelli.append((re.compile("".join(re.escape(z) if i % 2 == 0 else "([\\d.,]+)" if "n" in z else "([\\s\\S]*?)" for i, z in enumerate(pezzi))), ordine, b))
        _voci[k] = r, fisse, modelli
    return _voci[k][0]


def _traduci(s, fisse, modelli):
    """Translation of a text, or None if it is not in the dictionary."""
    if s in fisse:
        return fisse[s]
    for regola, ordine, b in modelli:
        m = regola.fullmatch(s)
        if m:
            parti = dict(zip(ordine, m.groups()))
            return SEGNAPOSTO.sub(lambda z: _parte(parti[z.group(1)], z.group(2), fisse, modelli), b)
    return None


def _parte(v, modo, fisse, modelli):
    if modo == "l":
        return "".join(z if i % 2 else _parte(z, "t", fisse, modelli) for i, z in enumerate(re.split(r"(, |; )", v)))
    return _intera(v, fisse, modelli) if modo else v


def _a_pezzi(s, tagli, fisse, modelli):
    """Translates what it can: sentence by sentence, then the unknown ones at the colon."""
    return "".join(z if i % 2 else _traduci(z, fisse, modelli) or (_a_pezzi(z, tagli[1:], fisse, modelli) if len(tagli) > 1 else z)
                   for i, z in enumerate(re.split(tagli[0], s)))


def _intera(s, fisse, modelli):
    """Whole text; if it is unknown, one sentence at a time."""
    m = re.fullmatch(r"(\s*)([\s\S]*?)(\s*)", s)
    if not re.search(r"[^\W\d_]", m.group(2)):
        return s
    r = _traduci(m.group(2), fisse, modelli) or _traduci(" ".join(m.group(2).split()), fisse, modelli)
    if r is None:
        r = _a_pezzi(m.group(2), (r"((?<=[.?!])\s+|\n)", r"((?<=:)\s+)"), fisse, modelli)
    return m.group(1) + r + m.group(3)


def t(s):
    """The text in the language in use; unchanged when there is no translation."""
    return str(s) if lingua() == "it" else _t(str(s), lingua())


@functools.lru_cache(maxsize=20000)
def _t(s, k):
    voci(k)
    return _intera(s, *_voci[k][1:])


def originale(s, tra):
    """The Italian text whose translation, in any language, is s. tra: the Italian texts to choose from."""
    if s in tra:
        return s
    for k in disponibili():
        for a in tra if k != "it" else ():
            if _t(a, k) == s:
                return a
    return s


# The same rules as t(), for the pages. Watches the document and translates texts and tooltips before they are painted.
# Never touched: what is inside translate=no, editable cells and values of the input boxes, because they are data.
JS = r"""
(()=>{const V=__VOCI__,P=/\{(\d)([tln]?)\}/g,F=new Map(V.filter(x=>!/\{\dn?\}/.test(x[0]))),
M=V.filter(x=>/\{\dn?\}/.test(x[0])).map(([a,b])=>{const w=a.split(/(\{\dn?\})/),z=w.filter((_,i)=>i%2===0);return{r:new RegExp('^'+w.map((x,i)=>i%2?(x.includes('n')?'([\\d.,]+)':'([\\s\\S]*?)'):x.replace(/[.*+?^${}()|[\]\\\/]/g,'\\$&')).join('')+'$'),z:z[0],f:z[z.length-1],n:z.join('').length,o:[...a.matchAll(P)].map(m=>m[1]),b}}).sort((a,b)=>b.n-a.n);
const una=s=>{if(F.has(s))return F.get(s);for(const m of M){if(!s.startsWith(m.z)||!s.endsWith(m.f))continue;const g=m.r.exec(s);if(g){const v={};m.o.forEach((k,i)=>v[k]=g[i+1]);return m.b.replace(P,(_,k,f)=>parte(v[k],f))}}return null};
const parte=(v,f)=>f==='l'?v.split(/(, |; )/).map((z,i)=>i%2?z:parte(z,'t')).join(''):f?tutto(v):v;
const pezzi=(s,T)=>s.split(T[0]).map((z,i)=>i%2||!z?z||'':una(z)??(T[1]?pezzi(z,T.slice(1)):z)).join('');
const tutto=s=>{const m=/^(\s*)([\s\S]*?)(\s*)$/.exec(s);if(!/\p{L}/u.test(m[2]))return s;let r=una(m[2])??una(m[2].replace(/\s+/g,' '));
 if(r===null)r=pezzi(m[2],[/((?<=[.?!])\s+|\n)/,/((?<=:)\s+)/]);return m[1]+r+m[3]};
const C=new Map();window._t=s=>{s=String(s);if(!V.length)return s;if(!C.has(s))C.set(s,tutto(s));return C.get(s)};
if(V.length){document.documentElement.lang=__LINGUA__;const fatti=new WeakMap(),A=['title','placeholder','aria-label'],NO='[translate=no],script,style,textarea,[contenteditable]:not([contenteditable=false])';
 const testo=n=>{if(fatti.get(n)===n.data||!n.parentElement||n.parentElement.closest(NO))return;const o=n.parentElement;if(o.tagName==='OPTION'&&!o.hasAttribute('value'))o.setAttribute('value',o.text);const x=_t(n.data);fatti.set(n,x);if(x!==n.data)n.data=x};
 const attr=(e,a)=>{const v=e.getAttribute(a),k=e['_t_'+a];if(v&&v!==k&&!(a==='placeholder'&&e.closest('table'))&&!e.closest('[translate=no]')){const x=_t(v);e['_t_'+a]=x;if(x!==v)e.setAttribute(a,x)}};
 const giro=n=>{if(n.nodeType===3)return testo(n);if(n.nodeType!==1||n.matches('script,style'))return;A.forEach(a=>attr(n,a));n.childNodes.forEach(giro)};
 new MutationObserver(L=>{for(const m of L)m.type==='characterData'?testo(m.target):m.type==='attributes'?attr(m.target,m.attributeName):m.addedNodes.forEach(giro)}).observe(document,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:A});
 for(const f of['confirm','alert']){const o=window[f].bind(window);window[f]=s=>o(_t(s))}}
const L=__LINGUE__;if(L)addEventListener('DOMContentLoaded',()=>{const m=document.querySelector('.marchio');if(!m)return;const s=document.createElement('select');s.setAttribute('aria-label','Lingua');s.setAttribute('translate','no');s.style.cssText='margin-left:auto;font:inherit;font-size:.875rem;font-weight:400;color:inherit;background:transparent;border:1px solid var(--s);border-radius:4px;padding:3px 6px';
 for(const k in L){const o=new Option(L[k],k);o.style.color='#000';o.style.background='#fff';s.append(o)}s.value=__LINGUA__;s.onchange=async()=>{await fetch('lingua',{method:'POST',body:JSON.stringify({l:s.value})});location.reload()};m.append(s)})})();
"""


def script(scelta=False):
    """<script> for the <head> of a page. scelta: also show the list of languages (the page must accept POST lingua)."""
    f = lambda v: json.dumps(v, ensure_ascii=False).replace("<", "\\u003c")
    return "<script>%s</script>" % JS.replace("__LINGUE__", f(disponibili() if scelta else None)).replace("__LINGUA__", f(lingua())).replace("__VOCI__", f([list(x) for x in voci()]))
