#!/usr/bin/env python3
# Copyright (C) 2026 the QET Toolkit authors. SPDX-License-Identifier: GPL-2.0-or-later
"""Makes PLC pages for QElectroTech from an I/O table.
usage: python3 genera_plc.py table.csv output.qet [--stabile]
  normal    : for QET 0.200 (native PLC table and links)
  --stabile : for QET 0.100 (same connections, texts written in the pages)
It never overwrites an existing file. The code was written with Claude (Anthropic).
"""
import csv,os,re,sys,uuid
from xml.sax.saxutils import escape as X, quoteattr as A
import lingua
from lingua import t as T_
QUI=os.path.dirname(os.path.abspath(__file__))
F='Liberation Sans,%d,-1,5,50,0,0,0,0,0,Regular'
class Errore(Exception):pass
# Types of a module: I/O channels, network ports and encoder signals (NET, ENC: the "address" is the name of the port or signal) and modules without channels (MOD: only the supply, or nothing)
TIPI=('DI','DO','AI','AO','NET','ENC','MOD')
SENZA_IO=('NET','ENC','MOD')
# BaseUnits of the ET 200SP modules: an accessory of the module (auxiliary article 1 of QET), not another device. Only the light one has the supply terminals
BASETTE={'6ES7193-6BP00-0DA0':'BaseUnit chiara, con alimentazione','6ES7193-6BP00-0BA0':'BaseUnit scura, senza alimentazione'}
CHIARA,SCURA=BASETTE
def con_basetta(codice):return bool(re.match(r'6ES713\d-6',codice))
COL_NOME=('NET','ENC')      # channels with a name instead of an address
def stile_fili():
    """Placement of the wire numbers as set in QElectroTech (Settings > New diagrams > Conductors).
    If it is not found: the defaults of QET (sources/conductorproperties.cpp: 270, 0, AlignRight, AlignBottom).
    """
    v={'vertirotatetext':'270','horizrotatetext':'0','vertical-alignment':'AlignRight','horizontal-alignment':'AlignBottom'}
    h=os.path.expanduser('~')
    for f in (os.path.join(h,'.var/app/org.qelectrotech.QElectroTech/config/QElectroTech/QElectroTech.conf'),os.path.join(h,'.config/QElectroTech/QElectroTech.conf')):
        try:
            for r in open(f,encoding='utf-8',errors='replace'):
                k,_,w=r.strip().partition('=')
                if k.startswith('defaultconductor') and k[16:] in v and w:v[k[16:]]=w
            break
        except OSError:pass
    else:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\QElectroTech\QElectroTech\diagrameditor') as c:
                for k in v:
                    try:v[k]=str(winreg.QueryValueEx(c,'defaultconductor'+k)[0])
                    except OSError:pass
        except (ImportError,OSError):pass
    return ' '.join(f'{k}="{w}"' for k,w in v.items())
FILI=stile_fili()
def dati(nome):
    """Rows of a data table: personal folder first, then dati (the same as controlla_qet.py)."""
    f=os.path.join(QUI,'personale',nome+'.csv')
    return leggi(f if os.path.exists(f) else os.path.join(QUI,'dati',nome+'.csv'))
def impostazioni():
    """{setting: value}: generic ones overridden by the personal ones."""
    v={}
    for d in ('dati','personale'):
        f=os.path.join(QUI,d,'impostazioni.csv')
        if os.path.exists(f):v.update({x['Voce']:x['Valore'] for x in leggi(f) if x['Valore']})
    return v
def leggi(f):
    """Rows of a CSV file, without the explanation lines."""
    with open(f,encoding='utf-8-sig',newline='') as h:return [{(k or '').strip():(v or '').strip() for k,v in r.items() if isinstance(v,(str,type(None)))} for r in csv.DictReader([x for x in h if not re.match(r'\s*"?#',x)],delimiter=';')]
COMPATTO=re.compile(r'^([A-Z]+)(\d+)(\d\d)$')      # letters, channel, two digits: I000, Q515
def regola_indirizzi(regole,codice,t,codici):
    """First row of the table indirizzi_plc that fits: series of the module, type of channel, and the series it must be together with. None = usual addresses."""
    serie=lambda v,k:any(k.startswith(x[:-1]) if x.endswith('*') else k==x for x in v.split())
    if codice.startswith('CJ2M-MD'):return None      # pulse modules have fixed channels
    return next((r for r in regole or () if r['Tipo']==t and serie(r['Serie'],codice) and (not r['Insieme a'] or any(serie(r['Insieme a'],k) for k in codici))),None)
def indirizzo(p,k,passo,conta=''):
    """Address of the k-th channel starting from p: Siemens (I0.0, 8 bits), Omron CJ/CP (0.00, 16 bits or passo), or a plain number (I001).
    conta, from the table indirizzi_plc: canale = letters, channel and two digits, a new channel every 16 (or passo); continuo = the channel never changes."""
    m=conta in ('canale','continuo') and COMPATTO.match(p)
    if m:q=(passo or 16) if conta=='canale' else 100;n=int(m[3])+k;return f'{m[1]}{int(m[2])+n//q}{n%q:02d}'
    m=re.match(r'^(%?[IQEA])(\d+)\.([0-7])$',p)
    if m:n=int(m[2])*8+int(m[3])+k;return f'{m[1]}{n//8}.{n%8}'
    m=re.match(r'^(\d+)\.(\d\d)$',p)
    if m:q=passo or 16;n=int(m[2])+k;return f'{int(m[1])+n//q}.{n%q:02d}'
    m=re.match(r'^(.*?)(\d+)$',p)
    if m:return m[1]+str(int(m[2])+k).zfill(len(m[2]))
    raise Errore(f'indirizzo di partenza non riconosciuto: "{p}"')
def trova(cat,codice,t):
    """Module with that part number and type; part numbers ending with * stand for the whole series."""
    return cat.get((codice,t)) or next((v for (k,q),v in cat.items() if q==t and della_serie(codice,k)),None)
def della_serie(codice,serie):
    """CP1E-N30DR* also matches part numbers written without dashes (CP1EN30DR-D)."""
    return serie.endswith('*') and codice.replace('-','').startswith(serie[:-1].replace('-',''))
def spento(codice,bas,pin,comune):
    """'no' if the supply terminal starts without its tick: L+ and M of a dark base (fed by the one on its left), and the terminals for sensors and loads of the ET200SP modules."""
    return 'no' if bas==SCURA and pin in ('L+','M') or comune and con_basetta(codice) else ''
def prepara(righe,mod,imp=None,altri=()):
    """From table rows to modules with all their channels. A row may have '_dove': where to report its errors.
    altri: part numbers of other modules of the same PLC, for the rules of the addresses.
    All the errors are collected and raised together.
    """
    imp=imp or impostazioni();ruolo={'+':imp['plc_positivo'],'-':imp['plc_negativo']}
    cat={}
    for m in mod:
        pin=m['Pin'].split()
        if len(pin)!=int(m['Canali']):raise Errore(f"{m['Codice']}: {len(pin)} pin per {m['Canali']} canali")
        al,com=([(a,b,ruolo.get(c,c)) for a,b,c in (z.split(':') for z in (m.get(k) or '').split())] for k in ('Alimentazioni','Comuni'))
        if 'Comuni' not in m:al,com=[z for z in al if not e_comune(m['Tipo'],z[1])],[z for z in al if e_comune(m['Tipo'],z[1])]     # table saved before the column existed
        cat[m['Codice'],m['Tipo']]=dict(m,pin=pin,passo=int(m['Passo'] or 0),alim=al+com,comuni=set(com))
    M={};err=[];usati={};bas={};scelte={};codici={r['Codice'] for r in righe if r['Codice']}|set(altri)
    for n,r in enumerate(righe,2):
        s,t=r['Modulo'],r['Tipo'].upper();w=r.get('_dove') or f'riga {n}'
        if not s:continue
        g=M.setdefault(s,{});b=r.get('Basetta','').strip().upper()
        if b and b not in BASETTE:err.append(f'{w}: basetta "{b}" non riconosciuta')
        elif b and bas.setdefault(s,b)!=b:err.append(f'{w}: modulo {s} ha due basette diverse')
        for z in r.get('Morsetti','').split():        # only the supply terminals that differ from the usual: L+=si M=no
            pin,_,v=z.rpartition('=')
            if not pin or v not in ('si','no'):err.append(f'{w}: Morsetti "{z}" non riconosciuto (esempio: L+=si M=no)')
            else:scelte[s,pin]=v
        if t not in g:
            c=trova(cat,r['Codice'],t)
            if not c:err.append(f"{w}: modulo {s}, codice \"{r['Codice']}\" con tipo {t} non presente in Moduli PLC (moduli_plc.csv)");continue
            pin=c['pin']
            if t in COL_NOME:a,pin=zip(*[(z.split(':')+[''])[:2] for z in pin]) if pin else ((),())      # port:connector, e.g. X1.P3:RJ45
            else:
                reg=regola_indirizzi(imp.get('indirizzi_plc'),r['Codice'],t,codici) or {}
                try:a=[indirizzo(r['Partenza'],k,c['passo'],reg.get('Conteggio','')) for k in range(len(pin))]
                except Errore as e:err.append(f'{w}: {e}');continue
            g[t]=dict(c=dict(c,Codice=r['Codice']),can=[dict(ad=x,pin=p,tipo=t,des='',campo='',mors='',com='',dis='') for x,p in zip(a,pin)])
            for x in a if t not in COL_NOME else ():     # two CPUs may well have the same port names
                if x in usati:err.append(f'{w}: indirizzo {x} già usato dal modulo {usati[x]}');break
                usati[x]=s
        elif r['Codice'] and r['Codice']!=g[t]['c']['Codice']:err.append(f"{w}: modulo {s} ha due codici diversi")
        L=g[t]['can']
        if t=='MOD':continue
        if not r['Canale'].isdigit() or int(r['Canale'])>=len(L):err.append(f"{w}: canale \"{r['Canale']}\" inesistente su {s} (0-{len(L)-1})");continue
        z=L[int(r['Canale'])]
        if z['des']:err.append(f"{w}: canale {r['Canale']} di {s} già assegnato a \"{z['des']}\"");continue
        if r.get('Disegna','').strip().lower() in ('no','n','0'):z['dis']='no'
        if t=='DI' and e_rele(r['Morsettiera']):err.append(f'{w}: RELAY vale solo per le uscite. Per un ingresso dal contatto di un relè lascia vuota la Terminazione e scrivi la sigla in Componente')
        z.update(des=r['Descrizione'] or ('?' if t in ('DI','DO') and (r['Campo'] or r.get('Comune')) else ''),campo=r['Campo'],mors=r['Morsettiera'],com='' if t in ('AI','AO')+COL_NOME else r.get('Comune') or imp['plc_comune_ingressi' if t=='DI' else 'plc_comune_uscite'])
    if err:raise Errore('\n'.join(err))
    for s,g in M.items():
        for b in g.values():
            b['bas']=bas.get(s,'');b['pm']=ruolo['+'],ruolo['-']        # names of the usual positive and negative
            qui=lambda z:(z[0],z[1],z[2].replace('%',s))        # % = label of the module: a potential of this module only
            b['propri']=[z[2].replace('%',s) for z in b['c']['alim'] if '%' in z[2]]
            b['c'].update(alim=[qui(z) for z in b['c']['alim']],comuni={qui(z) for z in b['c']['comuni']})
            b['alim']=[dict(pin=a,nome=n,pot=v,comune=(a,n,v) in b['c']['comuni'],dis={'si':'','no':'no'}[scelte[s,a]] if (s,a) in scelte else spento(b['c']['Codice'],b['bas'],a,(a,n,v) in b['c']['comuni'])) for a,n,v in b['c']['alim']]
            b['c']['alim']=[z for z,a in zip(b['c']['alim'],b['alim']) if a['dis']!='no']
    return M
# --- I/O table edited on screen (PLC tab of controlla_qet.py): list of modules, each with all its channels
CAMPI=(('des','Descrizione'),('campo','Campo'),('mors','Morsettiera'),('com','Comune'))
COLONNE=['Modulo','Codice','Tipo','Partenza','Canale']+[c for _,c in CAMPI]+['Basetta','Disegna','Morsetti']
def leggi_testo(t):
    """Rows of an I/O table given as text, with the compulsory columns checked."""
    prima=t.lstrip('\ufeff').split('\n',1)[0]
    v=[{(k or '').strip():(w or '').strip() for k,w in r.items() if isinstance(w,(str,type(None)))} for r in csv.DictReader(t.lstrip('\ufeff').splitlines(),delimiter=max(';,\t',key=prima.count))]
    manca=[c for c in COLONNE[:6] if v and c not in v[0]]
    if manca or not v:raise Errore('tabella vuota' if not v else 'nella tabella mancano le colonne: '+', '.join(manca))
    v=[dict({c:'' for c in COLONNE},**{{'Componente':'Campo','Terminazione':'Morsettiera'}.get(k,k):w for k,w in r.items()}) for r in v]      # names of the page accepted too
    for r in v:     # DQ and AQ are the Siemens names; the tables of the previous versions have addresses like AO1
        r['Tipo']={'DQ':'DO','AQ':'AO'}.get(r['Tipo'].upper(),r['Tipo'])
        if r['Tipo'].upper()=='AO':r['Partenza']=re.sub(r'^AO(?=\d)','AQ',r['Partenza'])
    return v
def moduli(righe,mod,imp,altri=()):
    """Rows -> [{sigla,codice,gruppi:[{tipo,partenza,canali:[{ad,pin,des,campo,mors,com,dis}]}], alim:[{pin,nome,pot,comune,dis}]}]. dis 'no' = not drawn"""
    norm={'DI':imp['plc_comune_ingressi'],'DO':imp['plc_comune_uscite']}
    return [dict(sigla=s,codice=next(iter(g.values()))['c']['Codice'],bas=next(iter(g.values()))['bas'],alim=[dict(a) for b in g.values() for a in b['alim']],gruppi=[dict(tipo=t,partenza=b['can'][0]['ad'] if b['can'] else '',canali=[
        dict(ad=c['ad'],pin=c['pin'],des='' if c['des']=='?' else c['des'],campo=c['campo'],mors=c['mors'],com='' if c['com']==norm.get(t) else c['com'],dis=c['dis']) for c in b['can']]) for t,b in g.items()])
        for s,g in prepara(righe,mod,imp,altri).items()]
def righe(M):
    """The opposite of moduli(): only the channels filled in, plus the first of each group, which carries part number and start address."""
    v=[]
    for i,m in enumerate(M,1):
        s=str(m.get('sigla','')).strip()
        al=' '.join(f"{a['pin']}={'no' if a.get('dis')=='no' else 'si'}" for a in m.get('alim') or [] if (a.get('dis')=='no')!=bool(spento(m['codice'].strip(),m.get('bas'),a['pin'],a.get('comune'))))
        for g in m['gruppi']:
            if not g['canali']:v.append(dict({c:'' for c in COLONNE},Modulo=s,Codice=m['codice'].strip(),Tipo=g['tipo'],Basetta=m.get('bas') or '',Morsetti=al,_dove=f"modulo {s or i}"))
            for k,c in enumerate(g['canali']):
                w={n:' '.join(str(c.get(x,'')).split()) for x,n in CAMPI};w['Disegna']='no' if c.get('dis')=='no' else ''
                if k==0 or any(w.values()):v.append(dict(w,Modulo=s,Codice=m['codice'].strip() if k==0 else '',Tipo=g['tipo'],Partenza=g['partenza'].strip() if k==0 else '',Canale=str(k),Basetta=(m.get('bas') or '') if k==0 else '',Morsetti=al if k==0 else '',_dove=f"modulo {s or i}, {g['tipo']}, canale {k}"))
    return v
def verifica(M,mod,imp):
    """Errors of the table on screen ([] if it is fine)."""
    err=[];S=[str(m.get('sigla','')).strip() for m in M]
    if not M:err.append('aggiungi almeno un modulo')
    err+=[f'modulo {i}: manca la sigla' for i,s in enumerate(S,1) if not s]
    err+=[f'la sigla {s} è usata su {S.count(s)} moduli' for s in dict.fromkeys(S) if s and S.count(s)>1]
    if not err:
        try:prepara(righe(M),mod,imp)
        except Errore as e:err=str(e).split('\n')
    return err
def partenza_da_regola(M,codice,t,regole,sigla=''):
    """First free address according to the table indirizzi_plc, or None if no row fits."""
    codici=[m['codice'] for m in M]+[codice];r=regola_indirizzi(regole,codice,t,codici)
    if not r:return None
    def usati(tipo,reg):        # addresses already taken by the modules that follow the same row
        return [c['ad'] for m in M if m.get('sigla')!=sigla and regola_indirizzi(regole,m['codice'],tipo,codici) is reg for g in m['gruppi'] if g['tipo']==tipo for c in g['canali']]
    canali=lambda v:[int(x[2]) for x in map(COMPATTO.match,v) if x]
    numeri=lambda v:[int(re.search(r'\d+$',x)[0]) for x in v if re.search(r'\d+$',x)]
    dopo=re.match(r'^(DI|DO)\+1$',r['Primo'])
    if dopo:        # analogue words that go on after the digital channels
        d=regola_indirizzi(regole,codice,dopo[1],codici);v=canali(usati(dopo[1],d)) if d else []
        return ('AI' if t=='AI' else 'AQ')+str(max(v+numeri(usati(t,r))+([] if v or not d else canali([d['Primo']])),default=0)+1)
    if r['Conteggio']=='parola':
        p,n=re.match(r'^(\D+)(\d+)$',r['Primo']).groups();n=int(n)
        if r['Salto']:n+=int(r['Salto'])*sum(m.get('sigla')!=sigla and any(regola_indirizzi([dict(r,Tipo=x)],m['codice'],x,codici) for x in ('AI','AO')) for m in M)     # one slot or unit for every module
        else:n=max([n-1]+numeri(usati(t,r)))+1
        return p+str(n)
    p,ch,n=COMPATTO.match(r['Primo']).groups();v=usati(t,r)
    if r['Conteggio']=='continuo':return p+ch+f"{max([int(n)-1]+[int(x[3]) for x in map(COMPATTO.match,v) if x and x[2]==ch])+1:02d}"
    a=regola_indirizzi(regole,codice,{'DI':'AI','DO':'AO'}.get(t,''),codici)       # the words taken by the analogue modules that share these channels
    return p+str(max([int(ch)-1]+canali(v)+(numeri(usati(a['Tipo'],a)) if a and a['Primo']==t+'+1' else []))+1)+n
def partenza(M,codice,t,regole=None,sigla=''):
    """First free address after those already used, in the style of the brand (Siemens, Omron NX, Omron CJ/CP)."""
    if t in SENZA_IO:return ''
    r=partenza_da_regola(M,codice,t,regole,sigla)
    if r:return r
    usati=[(g['tipo'],c['ad'].lstrip('%')) for m in M for g in m['gruppi'] for c in g['canali'] if c.get('ad')]
    if codice.startswith('NX'):
        p={'DI':'I','DO':'Q'}.get(t,t);v=[x[len(p):] for q,x in usati if q==t and re.match(p+r'\d+$',x)]
        return p+(str(max(map(int,v))+1).zfill(max(map(len,v))) if v else '001')
    if t in ('AI','AO'):p='AI' if t=='AI' else 'AQ';return p+str(max([int(x[2:]) for q,x in usati if re.match(p+r'\d+$',x)],default=0)+1)
    if codice.startswith('C'):
        comuni=codice.startswith('CJ')      # CJ: inputs and outputs share the same channels
        v=[int(x.split('.')[0]) for q,x in usati if re.match(r'\d+\.\d\d$',x) and (comuni or q==t)]
        if codice.startswith('CJ2M-MD'):    # pulse modules: fixed channels, 2960/2961 for the first and 2962/2963 for the second
            k=2960 if t=='DI' else 2961;return f"{k+2 if k in v else k}.00"
        v=[x for x in v if x<2960]
        return f"{max(v)+1 if v else 0 if comuni or t=='DI' else 100}.00"
    p='I' if t=='DI' else 'Q';v=[int(x[1:].split('.')[0]) for q,x in usati if q==t and re.match(r'[IQEA]\d+\.[0-7]$',x)]
    return f'{p}{max(v,default=-1)+1}.0'
def nuovo(M,sigla,codice,mod,imp,tipi=None):
    """Empty module (all spares) with the suggested addresses; tipi: only these groups. Every digital channel already has its terminal strip."""
    cat={(m['Codice'],m['Tipo']):m for m in mod};r=[]
    bas='' if not con_basetta(codice) else SCURA if any(m.get('bas') for m in M) else CHIARA     # the first feeds the ones after it
    for t in tipi or TIPI:
        if trova(cat,codice,t):r.append(dict(Modulo=sigla,Codice=codice,Tipo=t,Partenza=partenza(M,codice,t,imp.get('indirizzi_plc'),sigla),Canale='0',Descrizione='',Campo='',Morsettiera='',Comune='',Basetta=bas))
    if not r:raise Errore(f'il codice "{codice}" non è nella tabella Moduli PLC: mancano i suoi pin. Si aggiunge in Gestione dati, Moduli PLC')
    m=moduli(r,mod,imp,[x['codice'] for x in M])[0]
    for x in m['gruppi']:
        for c in x['canali']:c['mors']=imp.get({'DI':'plc_terminazione_ingressi','DO':'plc_terminazione_uscite'}.get(x['tipo']),'')
    return m
st='line-style:normal;line-weight:normal;filling:none;color:black'
def ln(a,b,c,d):return f'<line x1="{a}" y1="{b}" x2="{c}" y2="{d}" end1="none" end2="none" length1="1.5" length2="1.5" style="{st}" antialias="false"/>'
def rt(x,y,w,h):return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="0" ry="0" style="{st}" antialias="false"/>'
def largo(t,pt):   # approximate width in px of a Liberation Sans text (Arial metrics, thousandths of an em)
    return max((sum(278 if c in ' .,:;|!iIl\'' else 333 if c in '-()/[]f t' else 556 if c.isdigit() or c.islower() else 778 if c in 'MW' else 722 if c in 'CDGHNOQRU' else 667 for c in r) for r in t.split('\n')),default=0)*pt*96/72/1000
def a_capo(t,pt,w):
    r=['']
    for v in t.split():
        if r[-1] and largo(r[-1]+' '+v,pt)>w:r.append('')
        r[-1]=(r[-1]+' '+v).strip()
    return r
LARGHI=dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ '-",(667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,191,333)))
def preciso(t,pt):return sum(LARGHI[c]*pt*96/72/1000 if c in LARGHI else largo(c,pt) for c in t)      # exact for capitals: needed to centre a text
def sopra(t,w=114,alto=42):
    """Lines, size and step of a channel description: three lines above the block, smaller if it is longer, cut only as a last resort (the summary has it whole)."""
    for pt,passo in ((8,14),(7,12),(6,10)):
        r=a_capo(t,pt,w)
        if len(r)*passo<=alto and max(preciso(v,pt) for v in r)<=w:return r,pt,passo
    n=alto//passo
    if len(r)>n:r=r[:n];r[-1]+='...'
    for i,v in enumerate(r):
        if preciso(v,pt)>w:
            while preciso(v+'...',pt)>w:v=v[:-1]
            r[i]=v.rstrip('. ')+'...'
    return r,pt,passo
# page reference arrows of QElectroTech (10_electric/10_allpole/100_folio_referencing, same drawing and same uuids):
# name: (uuid, title, version, size attributes, drawing, uuid of the text, x and alignment of the text, terminal)
def tri(a,b):return f'<polygon x1="{a}" y1="-4" x2="{a}" y2="4" x3="{b}" y3="0" antialias="true" style="{st}"/>'
FRECCE={'01coming_arrow':('previous_report','{52169153-2558-21ab-63ec-96ce53bfc7c1}','Rimando da pagina precedente',6,tri(-1,9)+ln(9,0,12,0),'{8ec41ce2-36d6-4fe3-b299-c8a48cb2182c}',-12,'AlignRight',('{d7fd0bec-9f05-4651-a50b-29d7ffabeb41}',13,0,'e','1')),
 '02going_arrow':('next_report','{5ec3a096-68e7-9b2c-d1b8-b960176e2512}','Rimando a pagina successiva',23,tri(-9,2)+ln(-9,0,-12,0),'{93888a84-3ffd-438d-acef-5396acba0750}',6,'AlignLeft',('{975add6f-4ba5-44af-a4c0-e1f1c2024601}',-13,0,'w','1'))}
# other symbols of the collection, terminal and relay coil. The coil is a master, so that the contacts can be linked to it.
# name: (link type, uuid, box, kind, names it/en/fr, texts, drawing, terminals); text: (uuid, x, y, size, source, value, how it is written on the page or None)
DI_QET={'borne_continuite':('terminal','{bf19dfb4-0788-4a3f-b565-fcabc5a23978}',(-10,-20,20,40),(('type','generic'),('function','generic')),('Terminale di unione','Terminal block','Borne continuité'),
  (('{4fd10592-5123-45bd-8350-1728f89bcab3}',5,-2.5,7,'UserText','_',None),('{7c991418-29d1-42a3-af6e-bae38c949416}',5,-18,10,'ElementInfo','',('{7c991418-29d1-42a3-af6e-bae38c949416}',3,-9,8,0,'ElementInfo','label'))),
  ln(0,10,0,3)+ln(0,-10,0,-3)+f'<ellipse x="-2.5" y="-2.5" width="5" height="5" style="{st}" antialias="true"/>',
  [('{396041da-b0d7-480a-8c0b-5bf2b1cca6f5}',0,-10,'n',''),('{ce25d169-cbfd-4df9-8f1a-b808b4167e9d}',0,10,'s','')]),
 'bobine3':('master','{793302b1-e96a-f7f8-70bc-dec53eeaab5b}',(-20,-32,40,60),(('type','coil'),),('Bobina','Coil','Bobine'),
  tuple((i,x,y,pt,da,v,(i,x,y,pt,0,da,'label' if da=='ElementInfo' else '')) for i,x,y,pt,da,v in (('{7e98ddfe-fde0-4715-a926-9f60cf750078}',2,-24.67,4,'UserText','A1'),('{0a58bdda-9173-48ba-acaa-35f2dc00c4bb}',2,11.33,4,'UserText','A2'),('{3ef105d2-add6-4c4b-a4cd-120c40096202}',25,-9.17,9,'ElementInfo',''))),
  rt(-14,-8,28,16)+ln(0,-20,0,-8)+ln(0,8,0,20),[('{8d0fa333-2d98-4a75-8a4e-21c81cce7ec3}',0,-20,'n','A1'),('{c5376fd7-bdf1-4c10-985a-0d7d5f52c8f9}',0,20,'s','A2')])}
ARRIVA,PARTE=FRECCE
def e_rimando(v):
    """Termination of a channel: RIMANDO (REFERENCE) = page arrow; RELAY (RELÈ) = coil of an interface relay; any other name is a terminal strip; empty = no wire."""
    return v.strip().upper().startswith('RIMAND') or v.strip().upper()=='REFERENCE'
def e_rele(v):return v.strip().upper().rstrip("'") in ('RELAY','RELE','RELÈ','RELÉ')
def sigla_rele(c):return c['campo'] or 'KA'+c['ad'].lstrip('%Q')      # KA + number of the output, e.g. KA4.0 for Q4.0, unless the table gives another label
def riga_tabella(c):
    """What a channel has in the table, kept in its symbol to know later what has changed: component | termination | common."""
    if c['tipo'] not in ('DI','DO'):return ' |  | '
    return ' | '.join((sigla_rele(c) if c['tipo']=='DO' and e_rele(c['mors']) else c['campo'],c['mors'],c['com']))
def riferimento(n,x,y):
    """Text of a page reference as QET calculates it (%f-%l%c) for the arrow at x,y of page n."""
    return '%d-%s%d'%(n,chr(65+max(0,int((y-25.5)//80))),max(1,int((x-30)//60)+1))
def x_scritta(nome,t):return round(-12-largo(t,9),1) if nome==ARRIVA else 6
def tipo_modulo(g):
    """Short name of the kind of module for the page titles, the same on all its pages. g: its channel groups."""
    des=next(iter(g.values()))['c']['Descrizione']
    if re.match(r'(SIPLUS )?CPU\b',des):return 'CPU'
    if 'ENC' in g:return 'TM COUNT'
    if 'NET' in g:return 'BUS ADAPTER'
    v=[n for n,(i,o) in (('DIGITAL',('DI','DO')),('ANALOG',('AI','AO'))) if i in g or o in g]
    if v:return ' + '.join(n+' '+'/'.join(w for w,t in (('INPUT',n[0]+'I'),('OUTPUT',n[0]+'O')) if t in g) for n in v)
    return T_('ALIMENTATORE') if des.startswith('Alimentatore') else T_(des).upper()
def tipo_breve(des,tipi):
    """Kind of module in a few letters, for the PLC tab: CPU, DI, DQ, AI, AQ, DI/DQ... Empty when nothing short says it."""
    if re.match(r'(SIPLUS )?CPU\b',des):return 'CPU'
    if 'ENC' in tipi:return 'TM COUNT'
    if 'NET' in tipi:return 'BUS ADAPTER'
    return '/'.join(b for a,b in (('DI','DI'),('DO','DQ'),('AI','AI'),('AO','AQ')) if a in tipi) or ('ALIM' if des.startswith('Aliment') else '')
def u():return '{%s}'%uuid.uuid4()
def e_comune(t,nm):
    """Only for tables without the column Comuni: terminal of a group of channels (1M, COM, 1L, 3L+, 00-03), not of the supply of the module (L+, M, 24V, L1, PE)."""
    return bool(re.match(r'\d+M$|COM|\d\d($|-)',nm)) if t=='DI' else t=='DO' and nm not in ('L+','M','PE')
def larga(z):return largo(z[1],8)>34 or largo(z[0],6)>34      # supply terminal whose name or number needs a box of 80 px instead of 40
def posti(al):return sum(2 if larga(z) else 1 for z in al)      # places of 40 px taken by the supply terminals
def posto_alim(np,n):
    """(place of the first channel, step) with np places of supply terminals before n channels. None if they do not fit with a step of at least 100."""
    x=110 if not np else 200 if np==1 else 150+40*np;passo=min(120,(970-x)//max(n-1,1)//10*10)
    return (x,passo) if passo>=100 else None
def da_otto(L):
    """The channels page by page, at most 8. The channels of one byte (I1.0-I1.7, 0.08-0.15) stay on the same page."""
    v=[]
    for k,c in enumerate(L):
        m=re.fullmatch(r'(.*)\.(\d+)',c['ad']) if c['tipo'] in ('DI','DO') else None
        b=(m[1],int(m[2])//8) if m else k//8
        if v and v[-1][0]==b:v[-1][1].append(c)
        else:v.append((b,[c]))
    r=[]
    for _,g in v:
        if r and len(r[-1])+len(g)<=8:r[-1]=r[-1]+g
        else:r.append(g)
    return r
class Prog:
    """A .qet project under construction. nat: QET 0.200 with native PLC tables, otherwise QET 0.100."""
    def __init__(s,nat):s.nat=nat;s.def_={};s.pag=[]
    def defi(s,nome,titolo,link,kind,box,term,dis,testi):
        if nome in s.def_:return
        x,y,w,h=box;T=[(u(),)+t for t in term];D=[(u(),)+t for t in testi]
        s.def_[nome]=dict(T=T,D=D,link=link,xml=f'<element name="{nome}.elmt"><definition version="0.100.0" type="element" link_type="{link}" width="{w}" height="{h}" hotspot_x="{-x}" hotspot_y="{-y}"><uuid uuid="{u()}"/><names><name lang="it">{X(T_(titolo))}</name><name lang="en">{X(T_(titolo))}</name></names><kindInformations>'+''.join(f'<kindInformation name="{a}">{b}</kindInformation>' for a,b in kind)+'</kindInformations><informations></informations><description>'+dis+''.join(f'<terminal uuid="{i}" name="{n}" x="{a}" y="{b}" orientation="{o}" type="Generic"/>' for i,a,b,o,n in T)+''.join(s.testo('dynamic_text',d,'') for d in D)+'</description></definition></element>')
    def freccia(s,nome):
        if nome in s.def_:return
        link,uu,tit,hx,dis,ut,x,al,T=FRECCE[nome]
        s.def_[nome]=dict(T=[T],D=[],link=link,xml=f'<element name="{nome}.elmt"><definition version="0.100.0" type="element" link_type="{link}" width="30" height="20" hotspot_x="{hx}" hotspot_y="10"><uuid uuid="{uu}"/><names><name lang="it">{tit}</name></names><informations>Author: The QElectroTech team\nLicense: see http://qelectrotech.org/wiki/doc/elements_license</informations><description>{dis}<dynamic_text x="{x}" y="-11.5" z="3" text_width="-1" Halignment="{al}" Valignment="AlignTop" frame="false" rotation="0" text_from="ElementInfo" uuid="{ut}" font="{F%9}"><text></text><info_name>label</info_name></dynamic_text><terminal uuid="{T[0]}" name="{T[4]}" x="{T[1]}" y="{T[2]}" orientation="{T[3]}" type="Generic"/></description></definition></element>')
    def di_qet(s,nome):
        """A symbol of the QElectroTech collection (see DI_QET): same drawing and same uuids."""
        link,uu,box,tipo,nomi,testi,dis,T=DI_QET[nome];x,y,w,h=box
        tt=lambda i,x,y,pt,da,v,k:f'<dynamic_text x="{x}" y="{y}" z="{k}" text_width="-1" Halignment="AlignLeft" Valignment="AlignTop" frame="false" rotation="0" keep_visual_rotation="false" text_from="{da}" uuid="{i}" font="{F%pt}"><text>{v}</text>'+('<info_name>label</info_name>' if da=='ElementInfo' else '')+'</dynamic_text>'
        s.def_[nome]=dict(T=T,D=[t[6] for t in testi if t[6]],link=link,xml=f'<element name="{nome}.elmt"><definition version="0.100.0" type="element" link_type="{link}" width="{w}" height="{h}" hotspot_x="{-x}" hotspot_y="{-y}"><uuid uuid="{uu}"/><names>'+''.join(f'<name lang="{k}">{v}</name>' for k,v in zip(('it','en','fr'),nomi))+'</names><kindInformations>'+''.join(f'<kindInformation name="{a}">{b}</kindInformation>' for a,b in tipo)+'</kindInformations><informations>Author: The QElectroTech team\nLicense: see http://qelectrotech.org/wiki/doc/elements_license</informations><description>'
            +''.join(tt(*t[:6],k) for k,t in enumerate(testi,1))+dis+''.join(f'<terminal uuid="{i}" name="{n}" x="{a}" y="{b}" orientation="{o}" type="Generic"/>' for i,a,b,o,n in T)+'</description></definition></element>')
    def testo(s,tag,d,val):
        i,x,y,dim,rot,fonte,info=d
        return f'<{tag} x="{x}" y="{y}" z="5" text_width="-1" Halignment="AlignLeft" Valignment="AlignTop" frame="false" rotation="{rot}" keep_visual_rotation="false" text_from="{fonte}" uuid="{i}" font="{F%dim}"><text>{X(val)}</text>'+(f'<info_name>{info}</info_name>' if fonte=='ElementInfo' else '')+f'</{tag}>'
    def pagina(s,t):s.pag.append(dict(t=t,e=[],c=[],i=[]));return s.pag[-1]
    def metti(s,p,nome,x,y,info=(),val=(),extra='',giro=0):
        e=dict(n=nome,x=x,y=y,u=u(),info=dict(info),val=list(val),lk=[],extra=extra,giro=giro);p['e'].append(e);return e
    def filo(s,p,a,i,b,j,num,scritto=1):p['c'].append((a['u'],s.def_[a['n']]['T'][i][0],b['u'],s.def_[b['n']]['T'][j][0],num,scritto))
    def xml(s):
        o=['<project title="Pagine PLC" version="0.100.0"><properties/><newdiagrams><xrefs><xref type="coil" displayhas="contacts" snapto="bottom" xrefpos="AlignBottom" showpowerctc="false" offset="0" master_label="%f-%l%c" slave_label="(%f-%l%c)"/></xrefs></newdiagrams>'];z=0
        dove={e['u']:(n,e['x'],e['y']) for n,p in enumerate(s.pag,1) for e in p['e']}
        for n,p in enumerate(s.pag,1):
            o.append(f'<diagram title={A(p["t"])} order="{n}" cols="17" colsize="60" rows="8" rowsize="80" displaycols="true" displayrows="true" height="640" version="0.100.0"><defaultconductor num="" type="multi" displaytext="1" numsize="7" {FILI}/><elements>')
            for e in p['e']:
                d=s.def_[e['n']];tt=[]
                for i,a,b,r,nm in d['T']:dx,dy={'n':(0,4),'s':(0,-4),'e':(-4,0),'w':(4,0)}[r];tt.append(f'<terminal x="{a+dx}" y="{b+dy}" id="{z}" orientation="{"nesw".index(r)}" uuid="{i}" name="{nm}" number="_" nameHidden="0"/>');z+=1
                v=iter(e['val']);dt=''.join(s.testo('dynamic_elmt_text',t,next(v,'') if t[5]=='UserText' else e['info'].get(t[6],'')) for t in d['D'])
                if e['n'] in FRECCE:
                    f=FRECCE[e['n']];t=riferimento(*dove[e['lk'][0][0]]) if e['lk'] else ''
                    dt=f'<dynamic_elmt_text x="{x_scritta(e["n"],t)}" y="-11.5" z="3" text_width="-1" Halignment="{f[7]}" Valignment="AlignTop" frame="false" rotation="0" keep_visual_rotation="false" text_from="ElementInfo" uuid="{f[5]}" font="{F%9}"><text>{t}</text><info_name>label</info_name></dynamic_elmt_text>'
                o.append(f'<element type="embed://import/plc/{e["n"]}.elmt" x="{e["x"]}" y="{e["y"]}" z="10" uuid="{e["u"]}" orientation="{e["giro"]}" prefix="" freezeLabel="false"><terminals>{"".join(tt)}</terminals><inputs/><links_uuids>'+''.join(f'<link_uuid uuid="{k}"'+(f' group_index="{g}"' if g is not None else '')+'/>' for k,g in e['lk'])+'</links_uuids><elementInformations>'+''.join(f'<elementInformation show="1" name="{k}">{X(w)}</elementInformation>' for k,w in e['info'].items() if w)+f'</elementInformations>{e["extra"]}<dynamic_texts>{dt}</dynamic_texts><texts_groups/></element>')
            o.append('</elements><conductors>'+''.join(f'<conductor element1="{a}" terminal1="{b}" element2="{c}" terminal2="{d}" type="multi" num={A(w)} displaytext="{k}" numsize="7" x="0" y="0" {FILI}/>' for a,b,c,d,w,k in p['c'])+'</conductors><inputs>'+''.join(f'<input x="{x}" y="{y}" z="5" text={A(t)} font="{F%c}" rotation="0" color="#000000"/>' for x,y,c,t in p['i'])+'</inputs></diagram>')
        return ''.join(o)+'<collection><category name="import"><names><name lang="it">Importati</name></names><category name="plc"><names><name lang="it">PLC da tabella</name></names>'+''.join(d['xml'] for d in s.def_.values())+'</category></category></collection></project>\n'
ALTEZZE=(580,600,620)      # lines of the usual positive, of the usual negative and of the earth: the same on every page. The others go above
def ordine(v):
    """Lines from top to bottom: mains, positives, negative, earth."""
    return (3 if v.upper()=='PE' else 2 if v.startswith('-') or v.upper() in ('0V','M') else 1 if v.startswith('+') or '24' in v else 0)
def altezze(nomi,pm,propri=(),su=False):
    """{potential: height of its line}: a potential keeps the same height on every page.
    propri: for each module, the potentials that only it has. Two modules use the same heights for them. su: inputs, where only 4 lines fit above the positive: the others go below the earth."""
    nomi=list(dict.fromkeys(nomi));miei=[[v for v in dict.fromkeys(L) if v in nomi] for L in propri];tolti={v for L in miei for v in L}
    r=dict(zip(pm,ALTEZZE));altri=sorted((v for v in nomi if v not in r and v not in tolti and ordine(v)<3),key=lambda v:-ordine(v))
    posto=dict({v:k for k,v in enumerate(altri,1)},**{v:len(altri)+k for L in miei for k,v in enumerate(L,1)});n=max(posto.values(),default=0)
    passo=20 if n<3 else 10
    return dict({v:ALTEZZE[2] for v in nomi if v not in r and ordine(v)==3},**r,**{v:ALTEZZE[2]+10*(k-3) if su and tolti and k>4 else ALTEZZE[0]-passo*k for v,k in posto.items()})
def linee_alimentazione(P,usi,pm,uscite=(),propri=()):
    """One horizontal line per potential at the bottom of every page, from arrow to arrow, linked page after page.
    usi: [(page, {potential: [(element, terminal)]})]; pm: usual positive and negative; uscite: potentials that go on after the last page.
    """
    catene={};alte,alto=(altezze([k for p,v in usi if bool(p['su'])==su for k in v],pm,propri,su) for su in (False,True))      # inputs: the same lines, 480 px higher
    for p,v in usi:
        for pot in sorted(v,key=ordine):catene.setdefault(pot,[]).append((p,alto[pot]-480 if p['su'] else alte[pot],v[pot]))
    for pot,L in catene.items():
        prima=None
        for k,(p,y,capi) in enumerate(L):
            a=P.metti(p,ARRIVA,80,y);segue=k<len(L)-1 or pot in uscite;capo=segue or not capi       # a line without drops goes from side to side, ready for the wiring
            if prima:a['lk'].append((prima['u'],None));prima['lk'].append((a['u'],None))
            if capo:prima=P.metti(p,PARTE,1000,y);P.filo(p,a,0,prima,0,pot)
            lontano=max(capi,key=lambda c:c[0]['x'],default=None)
            for c in capi:P.filo(p,*c,a,0,pot,int(not segue and c is lontano))      # the number is written once per line
ELENCO=26         # part numbers per page of the list
def codici(M,basi=None):
    """The pieces to list: [(label, part number, description)], every BaseUnit below its module, without label."""
    r=[]
    for s,g in M.items():
        b=next(iter(g.values()));r.append((s,b['c']['Codice'],' + '.join(dict.fromkeys(T_(z['c']['Descrizione']) for z in g.values()))))
        if b['bas']:r.append(('',b['bas'],((basi or {}).get(b['bas']) or ('',))[0] or T_(BASETTE[b['bas']])))
    return r
def pagine_codici(P,righe):
    """Pages with the table label / part number / description. The grid is a symbol, so that the page is recognised and made again.
    A row without label belongs to the one above: indented, with a branch like in a tree, and always on the same page."""
    fogli=[[]]
    for i,r in enumerate(righe):
        if len(fogli[-1])+1+(i+1<len(righe) and not righe[i+1][0])>ELENCO and r[0]:fogli.append([])
        fogli[-1].append(r)
    col=((0,100,T_('Sigla')),(100,240,T_('Codice')),(340,640,T_('Descrizione')))
    for q,v in enumerate(fogli,1):
        n=len(v);h=(n+1)*20;p=P.pagina(T_('ELENCO CODICI PLC')+(f' {q}' if len(fogli)>1 else ''))
        P.defi(f'elenco_codici_{q}','Elenco codici PLC','simple',[],(-10,-10,1000,h+20),[],rt(0,0,980,h)+''.join(ln(0,i*20,980,i*20) for i in range(1,n+1))+''.join(ln(x,0,x,h) for x,_,_ in col[1:])+''.join(ln(110,i*20,110,i*20+10)+ln(110,i*20+10,124,i*20+10) for i,r in enumerate(v,1) if not r[0]),[])
        P.metti(p,f'elenco_codici_{q}',30,50)
        for i,r in enumerate([[z for _,_,z in col]]+v):
            for (x,w,_),t in zip(col,r):
                k=9
                if not r[0] and x==100:x+=24;w-=24
                if not t:continue
                while k>6 and largo(t,k)>w-12:k-=1
                if largo(t,k)>w-12:
                    while largo(t+'...',k)>w-12:t=t[:-1]
                    t+='...'
                p['i'].append((36+x,50+i*20,k,t))
def genera(M,nat,frecce=True,uscite=(),numero=lambda k,c=None:str(k),basi=None,elenco=None,articoli=None):
    """The project with summary and channel pages, 8 channels per page. frecce=False: layout with potential marks instead of arrows (only for those who replace them).
    numero: from the position among these pages (1, 2...) and the channel (module, type, address) to the number written in the Page column of the summary.
    basi: {part number of a BaseUnit: (description, brand)}, to use the texts of the catalogue.
    articoli: {part number: code of the catalogue}. The code may have a prefix (SIE.6ES7...): it goes in the parts list,
    the drawing shows the part number.
    elenco: the modules for the list of part numbers, when they are more than those to draw.
    """
    P=Prog(nat);R=[];ris=[];usi=[]
    for c in (c for g in M.values() if 'DO' in g for c in g['DO']['can'] if e_rele(c['mors'])):c['campo']=sigla_rele(c)
    MORS='borne_continuite' if frecce else 'morsetto'
    X0,YC=(110,150) if frecce else (90,130)     # first drop and height of the channels
    if frecce:
        for z in FRECCE:P.freccia(z)
    fonte=lambda i:('ElementInfo',i) if nat else ('UserText','')
    if frecce:      # inputs: terminal on top, the wire comes from the supply lines above
        SIG=(-38,-47,9,0)+fonte('label')      # fixed text in QET 0.100: it does not show the label of a contact that is not linked
        C=[(-8,-47,9,0)+fonte('plc_address'),(4,-12,7,0)+fonte('plc_t1')]
        SIGI=(-38,12,9,0)+fonte('label');CI=[(-8,12,9,0)+fonte('plc_address'),(7,-9,6,0)+fonte('plc_t1')]
        for t,nome in (('DI','Canale PLC ingresso'),('DO','Canale PLC uscita')):
            dis=rt(-40,-50,80,60)+ln(0,10,0,20)+ln(-8,-4,0,4)+ln(0,4,8,-4) if t=='DO' else rt(-40,-10,80,60)+ln(0,-20,0,-10)+ln(-8,-4,0,4)+ln(0,4,8,-4)
            P.defi('canale_'+t.lower(),nome,'slave',[('type','plc' if nat else 'simple'),('state','NO'),('number','1')],(-50,-60,100,120),[(0,20,'s','1') if t=='DO' else (0,-20,'n','1')],dis,(C+[SIG]) if t=='DO' else CI+[SIGI])
        for t,nome in (('AI','Canale PLC ingresso analogico'),('AO','Canale PLC uscita analogica')):   # two ends: + and -
            onda=lambda y:(rt(-40,-50,80,60)+ln(-10,10,-10,20)+ln(10,10,10,20) if t=='AO' else rt(-40,-10,80,60)+ln(-10,-20,-10,-10)+ln(10,-20,10,-10))+''.join(ln(-14+i*8,y-2+4*(i%2),-10+i*8,y-2+4*((i+1)%2)) for i in range(3));dis=onda(0)
            P.defi('canale_'+t.lower(),nome,'slave',[('type','plc' if nat else 'simple'),('state','NO'),('number','1')],(-50,-60,100,120),[(-10,20,'s','+'),(10,20,'s','-')] if t=='AO' else [(-10,-20,'n','+'),(10,-20,'n','-')],dis,C+[SIG] if t=='AO' else [CI[0],(-14,28)+CI[1][2:],SIGI])
            P.defi('canale_'+t.lower()+'_pin_lungo',nome+' (pin lunghi)','slave',[('type','plc' if nat else 'simple'),('state','NO'),('number','1')],(-50,-60,100,90),[(-10,20,'s','+'),(10,20,'s','-')],dis,[C[0],(-14,-31,6,0)+fonte('plc_t1'),SIG])   # X10.4/X10.5: below the address, inside the box
    else:
        SIG=(-43,-47,9,0)+fonte('label')      # fixed text in QET 0.100: it does not show the label of a contact that is not linked
        C=[(-6 if frecce else 0,-47,9,0)+fonte('plc_address'),(4,-12,7,0)+fonte('plc_t1')]
        for t,nome in (('DI','Canale PLC ingresso'),('DO','Canale PLC uscita')):
            dis=rt(-45,-50,90,60)+ln(0,10,0,20)+(ln(-8,-4,0,4)+ln(0,4,8,-4) if t=='DO' else ln(-8,4,0,-4)+ln(0,-4,8,4))
            P.defi('canale_'+t.lower(),nome,'slave',[('type','plc' if nat else 'simple'),('state','NO'),('number','1')],(-50,-60,100,90),[(0,20,'s','1')],dis,C+[SIG])
        for t,nome in (('AI','Canale PLC ingresso analogico'),('AO','Canale PLC uscita analogica')):   # two ends: + and -
            onda=lambda y:rt(-45,-50,90,60)+ln(-10,10,-10,20)+ln(10,10,10,20)+''.join(ln(-14+i*8,y-2+4*(i%2),-10+i*8,y-2+4*((i+1)%2)) for i in range(3));dis=onda(0)
            P.defi('canale_'+t.lower(),nome,'slave',[('type','plc' if nat else 'simple'),('state','NO'),('number','1')],(-50,-60,100,90),[(-10,20,'s','+'),(10,20,'s','-')],dis,C+[SIG])
            P.defi('canale_'+t.lower()+'_pin_lungo',nome+' (pin lunghi)','slave',[('type','plc' if nat else 'simple'),('state','NO'),('number','1')],(-50,-60,100,90),[(-10,20,'s','+'),(10,20,'s','-')],onda(6),[C[0],(-43,-17)+C[1][2:],SIG])   # X10.4/X10.5: below the address, inside the box
    # network port: the socket. The texts are always written in the page, also in QET 0.200, where the PLC table has only inputs and outputs
    P.defi('canale_net','Porta di rete','slave',[('type','simple'),('state','NO'),('number','1')],(-50,-60,100,90),[(0,20,'s','1')],rt(-45,-50,90,60)+ln(0,10,0,20)+rt(22,-10,16,12)+ln(27,2,27,-2)+ln(33,2,33,-2)+ln(27,-2,33,-2),
        [(-43,-32,8,0,'UserText',''),(-43,-19,7,0,'UserText',''),(-43,-47,9,0,'UserText','')])
    # encoder signal: same box, with a square wave
    P.defi('canale_enc','Segnale encoder','slave',[('type','simple'),('state','NO'),('number','1')],(-50,-60,100,90),[(0,20,'s','1')],rt(-45,-50,90,60)+ln(0,10,0,20)+ln(20,2,24,2)+ln(24,2,24,-6)+ln(24,-6,30,-6)+ln(30,-6,30,2)+ln(30,2,36,2)+ln(36,2,36,-6)+ln(36,-6,40,-6),
        [(-43,-32,8,0,'UserText',''),(-43,-19,7,0,'UserText',''),(-43,-47,9,0,'UserText','')])
    if frecce:P.di_qet('borne_continuite')
    else:P.defi('morsetto','Morsetto','terminal',[('type','generic'),('function','generic')],(-10,-20,30,40),[(0,-10,'n','1'),(0,10,'s','2')],ln(0,-10,0,-5)+f'<ellipse x="-5" y="-5" width="10" height="10" style="{st}" antialias="true"/>'+ln(0,5,0,10),[(6,-9,8,0,'ElementInfo','label')])
    for w,y2,tit in (('',20,''),('_lungo',90,' (interno quadro)')):
        P.defi('campo_di'+w,'Contatto in campo'+tit,'simple',[],(-20,-30,50,y2//10*10+40),[(0,-20,'n','1'),(0,y2,'s','2')],ln(0,-20,0,-8)+ln(-8,-8,0,10)+ln(0,10,0,y2),[(6,-9,8,0,'ElementInfo','label')])
        P.defi('campo_do'+w,'Utilizzatore'+tit,'simple',[],(-20,-30,60,y2//10*10+40),[(0,-20,'n','1'),(0,y2,'s','2')],ln(0,-20,0,-8)+rt(-12,-8,24,16)+ln(0,8,0,y2),[(14,-9,8,0,'ElementInfo','label')])
    P.di_qet('bobine3')
    if not frecce:P.defi('potenziale','Potenziale','simple',[],(-20,-10,50,40),[(0,0,'n','1')],ln(0,0,0,8)+ln(-7,8,7,8),[(-8,6,11,0,'UserText','')])
    if frecce:
        P.defi('alimentazione','Alimentazione modulo','simple',[],(-20,-60,40,90),[(0,20,'s','1')],rt(-20,-50,40,60)+ln(0,10,0,20),[(-18,-30,8,0,'UserText',''),(-18,-10,6,0,'UserText','')])
        P.defi('alimentazione_alto','Alimentazione modulo','simple',[],(-20,-30,40,90),[(0,-20,'n','1')],rt(-20,-10,40,60)+ln(0,-20,0,-10),[(-18,12,8,0,'UserText',''),(-18,-8,6,0,'UserText','')])
        P.defi('alimentazione_larga','Alimentazione modulo','simple',[],(-40,-60,80,90),[(0,20,'s','1')],rt(-40,-50,80,60)+ln(0,10,0,20),[(-38,-30,8,0,'UserText',''),(-38,-10,6,0,'UserText','')])
        P.defi('alimentazione_alto_larga','Alimentazione modulo','simple',[],(-40,-30,80,90),[(0,-20,'n','1')],rt(-40,-10,80,60)+ln(0,-20,0,-10),[(-38,12,8,0,'UserText',''),(-38,-8,6,0,'UserText','')])
    else:P.defi('alimentazione','Alimentazione modulo','simple',[],(-40,-30,80,60),[(0,20,'s','1')],rt(-32,-22,64,32)+ln(0,10,0,20),[(-31,-24,7,0,'UserText',''),(-31,-10,8,0,'UserText','')])
    maestri=[];pag=[]
    for s,g in M.items():
        natm=nat and any(t not in SENZA_IO for t in g)      # native PLC table only if there is something to put in it
        can=[c for t,b in g.items() for c in b['can'] if not (natm and t in COL_NOME)];c0=next(iter(g.values()))['c'];n=len(can)
        titolo=f"{s}  {c0['Codice']}  "+' + '.join(dict.fromkeys(T_(b['c']['Descrizione']) for b in g.values()))
        largh={0:0,1:70,2:240,3:80,4:80};nb=1 if n<=(24 if natm else 16) else 2;per=-(-n//nb);rows=20 if per<=24 else 17
        nome='modulo_'+re.sub(r'\W+','_',c0['Codice']).lower()
        W=480 if nb==1 else 953 if natm else 985;H=40+(per+1)*rows+2;dis=rt(0,0,W,H)+(f'<plc_table x="5" y="35" style="{st}"/>' if natm else '')
        P.defi(nome,c0['Codice'],'master',[('type','plc' if natm else 'coil')],(-10,-10,W//10*10+30,(H+29)//10*10),[],dis,[(5,3,11,0,'ElementInfo','label'),(60,3,9,0,'ElementInfo','manufacturer_reference'),(230,3,8,0,'ElementInfo','description')])
        maestri.append((s,g,can,c0,nome,titolo,largh,rows,n,nb,per,natm))
    if frecce:pagine_codici(P,codici(elenco or M,basi))
    # two modules per summary page
    ME=[];posto=2;p=None
    for k,m in enumerate(maestri):
        s,g,can,c0,nome,titolo,largh,rows,n,nb,per,natm=m
        if posto+nb>2:p=P.pagina(T_('RIEPILOGO PLC')+' '+s);posto=0
        else:p['t']+=' - '+s
        ex='';bas=next(iter(g.values()))['bas'];aus={}
        if bas:
            d,mar=(basi or {}).get(bas) or ('','')
            aus=dict(auxiliary1=T_('Basetta'),designation_auxiliary1=(articoli or {}).get(bas,bas),manufacturer_reference_auxiliary1=bas,description_auxiliary1=d or T_(BASETTE[bas]),manufacturer_auxiliary1=mar or c0['Marca'])
        if natm:
            ex='<plcMasterData rowHeight="%d"><breakPositions>%s</breakPositions><columnWidths>'%(rows,f'<break>{per}</break>' if nb==2 else '')+''.join(f'<column index="{i}" width="{w}"/>' for i,w in largh.items() if w)+'</columnWidths><columnVisibility>'+''.join(f'<column index="{i}" visible="{"true" if w else "false"}"/>' for i,w in largh.items())+f'</columnVisibility><cellFont family="Liberation Sans" size="7" bold="false"/><columnNames>'+''.join(f'<column index="{i}">{t}</column>' for i,t in enumerate(map(T_,('Tipo','Indirizzo','Funzione','Campo','Pagina'))))+'</columnNames><showHeaders>1</showHeaders><plcIOs>'+''.join(f'<plcIO type="{"entree" if c["tipo"] in ("DI","AI") else "sortie"}_{"analogique" if c["tipo"] in ("AI","AO") else "digitale"}" address={A(c["ad"])} functionText={A(c["des"] or T_("RISERVA"))} comment={A(c["campo"])} crossRef="" terminalCount="1"><terminal>{X(c["pin"])}</terminal></plcIO>' for c in can)+'</plcIOs></plcMasterData>'
        e=P.metti(p,nome,30+posto*500,50,dict(label=s,designation=(articoli or {}).get(c0['Codice'],c0['Codice']),manufacturer_reference=c0['Codice'],description=' + '.join(dict.fromkeys(T_(b['c']['Descrizione']) for b in g.values())),manufacturer=c0['Marca'],**aus),extra=ex);posto+=nb;ME.append((e,p))
    for (s,g,can,c0,nome,titolo,largh,rows,n,nb,per,natm),(e,p0) in zip(maestri,ME):
        posto_={id(c):i for i,c in enumerate(can)};nome=tipo_modulo(g);bas=next(iter(g.values()))['bas']
        for c in can:c['pag']=''        # stays empty for the channels that are not drawn
        # sheets of the module: (channels, supply terminals). A short group goes on the page of the one before, if there is room for all of it
        fogli=[];porta=[]         # [channels, supply terminals, kind]: inputs and outputs are never on the same page
        for t,b in g.items():
            L=[c for c in b['can'] if c['dis']!='no'];alim=porta+b['c']['alim'];porta=[];v=da_otto(L) if frecce else [L[q:q+8] for q in range(0,len(L),8)]
            tipo={'DI':'I','AI':'I','DO':'O','AO':'O'}.get(t,t)
            if frecce and not L:porta=alim;continue      # no channel to draw here: its supply terminals go with the next ones
            if frecce and not posto_alim(posti(alim),len(v[0])):      # no room beside the channels: the supply of the module goes on a page of its own, before them, and the commons stay
                com=[z for z in alim if z in b['c']['comuni']]
                if not posto_alim(posti(com),len(v[0])):com=[]
                sole=[z for z in alim if z not in com]
                fogli+=[([],sole[q:q+10],tipo) for q in range(0,len(sole),10)];alim=com
            for q,v in enumerate(v or ([[]] if alim else [])):
                al=alim if q==0 else []
                if frecce and fogli and fogli[-1][0] and fogli[-1][2]==tipo and len(fogli[-1][0])+len(v)<=8 and posto_alim(posti(fogli[-1][1]+al),len(fogli[-1][0])+len(v)):fogli[-1]=(fogli[-1][0]+v,fogli[-1][1]+al,tipo)
                else:fogli.append((v,al,tipo))
        fogli+=[([],porta[q:q+10],tipo) for q in range(0,len(porta),10)]
        vuoti=0
        for gr,alim,tipo in fogli:
                pezzi=[]
                if frecce:X0,DX=posto_alim(posti(alim),len(gr)) or (110,120)
                for t in dict.fromkeys(c['tipo'] for c in gr):
                    v=[c['ad'] for c in gr if c['tipo']==t];pezzi.append(', '.join(v) if t=='ENC' else ' - '.join(dict.fromkeys((v[0],v[-1]))))
                if not gr:
                    vuoti+=1;pezzi=['' if 'MOD' in g else T_('ALIMENTAZIONE'),str(vuoti) if vuoti>1 else '']
                    pezzi=[' '.join(z for z in pezzi if z)]
                p=P.pagina(f"{s} {nome} {', '.join(pezzi)}".strip());p.update(modulo=s,canali=[(s,c['tipo'],c['ad']) for c in gr],alim=[(nm,pin) for pin,nm,_ in alim])
                su=frecce and tipo=='I';Y=460 if su else YC      # inputs: supply lines on top, channels at the bottom
                p['su']=su;uso={};usi.append((p,uso))
                p['i'].append((30,30,11,f"{s}  {c0['Codice']}  {T_(c0['Descrizione'])}"+(f"  +  {bas}" if bas else '')))
                if frecce and any(c['tipo'] in ('DI','DO') for c in gr):      # digital pages: positive and negative always there, plus the commons written on the channels
                    for pot in g[next(iter(g))]['pm']+tuple(c['com'] for c in gr if c['com']):uso.setdefault(pot,[])
                linee={}
                if frecce:      # at most 7 per page, between one drop and the next
                    for i,z in enumerate(alim):uso.setdefault(z[2],[]).append((P.metti(p,'alimentazione'+('_alto' if su else '')+('_larga' if larga(z) else ''),110+posti(alim[:i])*40+(20 if larga(z) else 0),Y,val=[z[1],z[0]]),0))
                elif alim:
                    p['i'].append((30,520,8,T_('ALIMENTAZIONE E COMUNI')))
                    for i,(pin,nm,pot) in enumerate(alim):
                        z=P.metti(p,'alimentazione',90+i*120,560,val=[pin,nm]);P.filo(p,z,0,P.metti(p,'potenziale',90+i*120,600,val=[pot]),0,pot)
                for i,c in enumerate(gr):
                    t=c['tipo'];io=nat and t not in SENZA_IO;x=X0+i*(DX if frecce else 120);idx=posto_.get(id(c));inf={} if io else dict(label=s,function=c['des'] or T_('RISERVA'))
                    z=P.metti(p,'canale_'+t.lower()+('_pin_lungo' if t=='AO' and largo(c['pin'],7)>40 else ''),x,Y,dict(inf),[] if io else [c['ad'],c['pin'],s])
                    if io:     # QET 0.100: no link, it would draw the cross-reference over the summary, which already has the Page column
                        z['lk'].append((e['u'],None));e['lk'].append((z['u'],idx))
                        z['info'].update(plc_address=c['ad'],plc_function=c['des'] or T_('RISERVA'),plc_t1=c['pin'],label=s)
                    c['pag']=numero(P.pag.index(p)+1,(s,t,c['ad']))
                    if frecce:z['info']['plc_tabella']=riga_tabella(c)
                    prec=(z,0);y=(380 if su else 230) if frecce else 220
                    if t in ('AI','AO'):    # analogue: the two ends go to the sensor/actuator on another page (page arrows)
                        for k,(dx,yy,seg) in enumerate(((-10,YC+120,'+'),(10,YC+160,'-')) if c['des'] else ()):   # spare: no wires
                            if frecce:f=P.metti(p,ARRIVA if t=='AI' else PARTE,x+dx,2*Y-yy-(Y-YC) if su else yy,giro=1)      # vertical, terminal towards the channel
                            else:f=P.metti(p,'potenziale',x+dx,yy,val=[c['ad']+seg])
                            P.filo(p,z,k,f,0,c['ad']+seg)
                        c['campo']=c['mors']=''
                    if t in COL_NOME:       # the cable goes to the device on another page
                        if c['des']:
                            f=P.metti(p,PARTE,x,YC+120,giro=1) if frecce else P.metti(p,'potenziale',x,250,val=[c['ad']])
                            P.filo(p,z,0,f,0,f"{s}-{c['ad']}")
                        c['campo']=c['mors']=''
                    rim=t in ('DI','DO') and e_rimando(c['mors'])
                    if rim:         # the device is on another page: arrow with the number of the channel
                        f=P.metti(p,ARRIVA if t=='DI' else PARTE,x,Y-120 if su else YC+120,giro=1) if frecce else P.metti(p,'potenziale',x,250,val=[c['ad']])
                        P.filo(p,z,0,f,0,c['ad'])
                    rele=t=='DO' and e_rele(c['mors'])
                    mors='' if rim or rele or c['mors']=='-' else c['mors']        # spares too: what is in the table is drawn. Empty = no wire and no terminal
                    if mors:
                        m=P.metti(p,MORS,x,y,dict(label=mors));P.filo(p,*prec,m,int(su),c['ad']);prec=(m,int(not su))
                    if (c['campo'] or rele) and not rim:
                        f=P.metti(p,'bobine3',x,310,dict(label=c['campo'],function=c['des']),['A1','A2']) if rele else P.metti(p,'campo_'+t.lower()+('' if mors or su else '_lungo'),x,300 if su else 310,dict(label=c['campo']));P.filo(p,*prec,f,int(su),c['ad']);fine=(f,int(not su))
                        if mors:
                            m=P.metti(p,MORS,x,220 if su else 390,dict(label=mors));P.filo(p,*fine,m,int(su),c['com']);fine=(m,int(not su))
                        if frecce:uso.setdefault(c['com'],[]).append(fine)
                        elif c['com'] in linee:P.filo(p,*linee[c['com']],*fine,c['com'])
                        else:P.filo(p,*fine,P.metti(p,'potenziale',x,440,val=[c['com']]),0,c['com'])
                        linee[c['com']]=fine
                    if frecce:      # above the block and centred: below it there is only room for the wiring
                        r,pt,passo=sopra(c['des'] or T_('RISERVA'),DX-6)
                        for h,v in enumerate(r):p['i'].append((round(x-preciso(v,pt)/2-4),Y+54+h*passo if su else YC-70-(len(r)-1-h)*passo,pt,v))
                    else:
                        for h,v in enumerate(a_capo(c['des'] or T_('RISERVA'),8,118)):p['i'].append((x-40,460+h*20,8,v))
        if not natm:
            x0,y0=e['x'],e['y']
            T=dict(ad=T_('Indirizzo'),pin='Pin',des=T_('Funzione'),campo=T_('Campo'),pag=T_('Pagina'));tab=[(0,i,v) for i,v in enumerate([T]+can[:per])]+([(1,i,v) for i,v in enumerate([T]+can[per:])] if nb==2 else [])
            for bl,i,v in tab:
                for dx,k,w in ((10,'ad',66),(80,'pin',26),(110,'des',226),(340,'campo',66),(410,'pag',60)):
                    t=str(v[k] or (T_('RISERVA') if k=='des' else '-'));c=7
                    while c>6 and largo(t,c)>w:c-=1        # the text must fit in its column
                    if largo(t,c)>w and k=='pin':t=t.replace('/','/ ')   # long pairs (X10.4/X10.5): new line after the slash
                    if largo(t,c)>w:                       # still too long: two lines in the same table row
                        c=6;r=a_capo(t,c,w)
                        if len(r)>2 or largo('\n'.join(r),c)>w:c=5;r=a_capo(t,c,w)
                        t='<br/>'.join(X(z) for z in r)
                    p0['i'].append((x0+bl*500+dx,y0+30+i*20-(4 if '<br/>' in t else 0),c,t))
    if frecce and usi:linee_alimentazione(P,usi,next(b['pm'] for g in M.values() for b in g.values()),uscite,[[v for b in g.values() for v in b['propri']] for g in M.values()])
    return P
AIUTO_IT = """Genera pagine PLC per QElectroTech da una tabella I/O.
uso: python3 genera_plc.py tabella.csv uscita.qet [--stabile]
  normale   : per QET 0.200 (tabella e collegamenti PLC nativi)
  --stabile : per QET 0.100 (stessi collegamenti, testi scritti nelle pagine)
Non sovrascrive mai un file esistente."""
def main(a):
    nat='--stabile' not in a;a=[x for x in a if not x.startswith('--')]
    if len(a)!=2:print(AIUTO_IT if lingua.lingua()=="it" else __doc__);return 2
    if os.path.exists(a[1]):print(T_('Esiste già, non lo sovrascrivo:'),a[1]);return 1
    try:M=prepara(leggi(a[0]),dati('moduli_plc'))
    except (Errore,OSError,KeyError,ValueError) as e:print(T_('ERRORI NELLA TABELLA, nessun file creato:\n'+str(e)));return 1
    P=genera(M,nat)
    with open(a[1],'w',encoding='utf-8',newline='\n') as h:h.write(P.xml())
    print(T_(f"Creato {a[1]}: {len(M)} moduli, {sum(len(b['can']) for g in M.values() for b in g.values())} canali, {len(P.pag)} pagine"))
    v=sorted({b['c']['Codice'] for g in M.values() for b in g.values() if 'VERIF' in b['c']['Fonte pin']})
    if v:print(T_('ATTENZIONE, pin da verificare sul manuale:'),', '.join(v))
    return 0
if __name__=='__main__':sys.exit(main(sys.argv[1:]))
