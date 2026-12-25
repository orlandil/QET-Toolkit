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
def indirizzo(p,k,passo):
    """Address of the k-th channel starting from p: Siemens (I0.0, 8 bits), Omron CJ/CP (0.00, 16 bits or passo), or a plain number (I001)."""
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
def prepara(righe,mod,imp=None):
    """From table rows to modules with all their channels. A row may have '_dove': where to report its errors.
    All the errors are collected and raised together.
    """
    imp=imp or impostazioni();ruolo={'+':imp['plc_positivo'],'-':imp['plc_negativo']}
    cat={}
    for m in mod:
        pin=m['Pin'].split()
        if len(pin)!=int(m['Canali']):raise Errore(f"{m['Codice']}: {len(pin)} pin per {m['Canali']} canali")
        cat[m['Codice'],m['Tipo']]=dict(m,pin=pin,passo=int(m['Passo'] or 0),alim=[(a,b,ruolo.get(c,c)) for a,b,c in (z.split(':') for z in m['Alimentazioni'].split())])
    M={};err=[];usati={}
    for n,r in enumerate(righe,2):
        s,t=r['Modulo'],r['Tipo'].upper();w=r.get('_dove') or f'riga {n}'
        if not s:continue
        g=M.setdefault(s,{})
        if t not in g:
            c=trova(cat,r['Codice'],t)
            if not c:err.append(f"{w}: modulo {s}, codice \"{r['Codice']}\" con tipo {t} non presente in Moduli PLC (moduli_plc.csv)");continue
            pin=c['pin']
            if t in COL_NOME:a,pin=zip(*[(z.split(':')+[''])[:2] for z in pin]) if pin else ((),())      # port:connector, e.g. X1.P3:RJ45
            else:
                try:a=[indirizzo(r['Partenza'],k,c['passo']) for k in range(len(pin))]
                except Errore as e:err.append(f'{w}: {e}');continue
            g[t]=dict(c=dict(c,Codice=r['Codice']),can=[dict(ad=x,pin=p,tipo=t,des='',campo='',mors='',com='') for x,p in zip(a,pin)])
            for x in a if t not in COL_NOME else ():     # two CPUs may well have the same port names
                if x in usati:err.append(f'{w}: indirizzo {x} già usato dal modulo {usati[x]}');break
                usati[x]=s
        elif r['Codice'] and r['Codice']!=g[t]['c']['Codice']:err.append(f"{w}: modulo {s} ha due codici diversi")
        L=g[t]['can']
        if t=='MOD':continue
        if not r['Canale'].isdigit() or int(r['Canale'])>=len(L):err.append(f"{w}: canale \"{r['Canale']}\" inesistente su {s} (0-{len(L)-1})");continue
        z=L[int(r['Canale'])]
        if z['des']:err.append(f"{w}: canale {r['Canale']} di {s} già assegnato a \"{z['des']}\"");continue
        z.update(des=r['Descrizione'] or ('?' if t in ('DI','DO') and (r['Campo'] or r['Morsettiera'] or r.get('Comune')) else ''),campo=r['Campo'],mors=r['Morsettiera'],com='' if t in ('AI','AO')+COL_NOME else r.get('Comune') or imp['plc_comune_ingressi' if t=='DI' else 'plc_comune_uscite'])
    if err:raise Errore('\n'.join(err))
    return M
# --- I/O table edited on screen (PLC tab of controlla_qet.py): list of modules, each with all its channels
CAMPI=(('des','Descrizione'),('campo','Campo'),('mors','Morsettiera'),('com','Comune'))
COLONNE=['Modulo','Codice','Tipo','Partenza','Canale']+[c for _,c in CAMPI]
def leggi_testo(t):
    """Rows of an I/O table given as text, with the compulsory columns checked."""
    prima=t.lstrip('\ufeff').split('\n',1)[0]
    v=[{(k or '').strip():(w or '').strip() for k,w in r.items() if isinstance(w,(str,type(None)))} for r in csv.DictReader(t.lstrip('\ufeff').splitlines(),delimiter=max(';,\t',key=prima.count))]
    manca=[c for c in COLONNE[:6] if v and c not in v[0]]
    if manca or not v:raise Errore('tabella vuota' if not v else 'nella tabella mancano le colonne: '+', '.join(manca))
    return [dict({c:'' for c in COLONNE},**r) for r in v]
def moduli(righe,mod,imp):
    """Rows -> [{sigla,codice,gruppi:[{tipo,partenza,canali:[{ad,pin,des,campo,mors,com}]}]}]"""
    norm={'DI':imp['plc_comune_ingressi'],'DO':imp['plc_comune_uscite']}
    return [dict(sigla=s,codice=next(iter(g.values()))['c']['Codice'],gruppi=[dict(tipo=t,partenza=b['can'][0]['ad'] if b['can'] else '',canali=[
        dict(ad=c['ad'],pin=c['pin'],des='' if c['des']=='?' else c['des'],campo=c['campo'],mors=c['mors'],com='' if c['com']==norm.get(t) else c['com']) for c in b['can']]) for t,b in g.items()])
        for s,g in prepara(righe,mod,imp).items()]
def righe(M):
    """The opposite of moduli(): only the channels filled in, plus the first of each group, which carries part number and start address."""
    v=[]
    for i,m in enumerate(M,1):
        s=str(m.get('sigla','')).strip()
        for g in m['gruppi']:
            if not g['canali']:v.append(dict({c:'' for c in COLONNE},Modulo=s,Codice=m['codice'].strip(),Tipo=g['tipo'],_dove=f"modulo {s or i}"))
            for k,c in enumerate(g['canali']):
                w={n:' '.join(str(c.get(x,'')).split()) for x,n in CAMPI}
                if k==0 or any(w.values()):v.append(dict(w,Modulo=s,Codice=m['codice'].strip() if k==0 else '',Tipo=g['tipo'],Partenza=g['partenza'].strip() if k==0 else '',Canale=str(k),_dove=f"modulo {s or i}, {g['tipo']}, canale {k}"))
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
def partenza(M,codice,t):
    """First free address after those already used, in the style of the brand (Siemens, Omron NX, Omron CJ/CP)."""
    if t in SENZA_IO:return ''
    usati=[(g['tipo'],c['ad'].lstrip('%')) for m in M for g in m['gruppi'] for c in g['canali'] if c.get('ad')]
    if codice.startswith('NX'):
        p={'DI':'I','DO':'Q'}.get(t,t);v=[x[len(p):] for q,x in usati if q==t and re.match(p+r'\d+$',x)]
        return p+(str(max(map(int,v))+1).zfill(max(map(len,v))) if v else '001')
    if t in ('AI','AO'):return t+str(max([int(x[2:]) for q,x in usati if re.match(t+r'\d+$',x)],default=0)+1)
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
    """Empty module (all spares) with the suggested addresses; tipi: only these groups."""
    cat={(m['Codice'],m['Tipo']):m for m in mod};r=[]
    for t in tipi or TIPI:
        if trova(cat,codice,t):r.append(dict(Modulo=sigla,Codice=codice,Tipo=t,Partenza=partenza(M,codice,t),Canale='0',Descrizione='',Campo='',Morsettiera='',Comune=''))
    if not r:raise Errore(f'il codice "{codice}" non è nella tabella Moduli PLC: mancano i suoi pin. Si aggiunge dalla scheda Dati, Moduli PLC')
    return moduli(r,mod,imp)[0]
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
# page reference arrows of QElectroTech (10_electric/10_allpole/100_folio_referencing, same drawing and same uuids):
# name: (uuid, title, version, size attributes, drawing, uuid of the text, x and alignment of the text, terminal)
def tri(a,b):return f'<polygon x1="{a}" y1="-4" x2="{a}" y2="4" x3="{b}" y3="0" antialias="true" style="{st}"/>'
FRECCE={'01coming_arrow':('previous_report','{52169153-2558-21ab-63ec-96ce53bfc7c1}','Rimando da pagina precedente',6,tri(-1,9)+ln(9,0,12,0),'{8ec41ce2-36d6-4fe3-b299-c8a48cb2182c}',-12,'AlignRight',('{d7fd0bec-9f05-4651-a50b-29d7ffabeb41}',13,0,'e','1')),
 '02going_arrow':('next_report','{5ec3a096-68e7-9b2c-d1b8-b960176e2512}','Rimando a pagina successiva',23,tri(-9,2)+ln(-9,0,-12,0),'{93888a84-3ffd-438d-acef-5396acba0750}',6,'AlignLeft',('{975add6f-4ba5-44af-a4c0-e1f1c2024601}',-13,0,'w','1'))}
ARRIVA,PARTE=FRECCE
def riferimento(n,x,y):
    """Text of a page reference as QET calculates it (%f-%l%c) for the arrow at x,y of page n."""
    return '%d-%s%d'%(n,chr(65+max(0,int((y-25.5)//80))),max(1,int((x-30)//60)+1))
def x_scritta(nome,t):return round(-12-largo(t,9),1) if nome==ARRIVA else 6
def u():return '{%s}'%uuid.uuid4()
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
LINEE=(620,20)      # lowest line of the supplies and step upwards
def ordine(v):
    """Lines from top to bottom: mains, positives, negative, earth."""
    return (3 if v.upper()=='PE' else 2 if v.startswith('-') or v.upper() in ('0V','M') else 1 if v.startswith('+') or '24' in v else 0)
def linee_alimentazione(P,usi,uscite=()):
    """One horizontal line per potential at the bottom of every page, from arrow to arrow, linked page after page.
    usi: [(page, {potential: [(element, terminal)]})]; uscite: potentials that go on after the last page.
    """
    catene={}
    for p,v in usi:
        nomi=sorted(v,key=ordine);passo=LINEE[1] if len(nomi)<=5 else 10
        for i,pot in enumerate(nomi):catene.setdefault(pot,[]).append((p,LINEE[0]-passo*(len(nomi)-1-i),v[pot]))
    for pot,L in catene.items():
        prima=None
        for k,(p,y,capi) in enumerate(L):
            a=P.metti(p,ARRIVA,80,y);segue=k<len(L)-1 or pot in uscite
            if prima:a['lk'].append((prima['u'],None));prima['lk'].append((a['u'],None))
            if segue:prima=P.metti(p,PARTE,1000,y);P.filo(p,a,0,prima,0,pot)
            lontano=max(capi,key=lambda c:c[0]['x'])
            for c in capi:P.filo(p,*c,a,0,pot,int(not segue and c is lontano))      # the number is written once per line
def genera(M,nat,frecce=True,uscite=(),numero=str):
    """The project with summary and channel pages, 8 channels per page. frecce=False: layout with potential marks instead of arrows (only for those who replace them).
    numero: from the position among these pages (1, 2...) to the number written in the Page column of the summary.
    """
    P=Prog(nat);R=[];ris=[];usi=[]
    X0,YC=110 if frecce else 90,130      # first drop and height of the channels
    if frecce:
        for z in FRECCE:P.freccia(z)
    fonte=lambda i:('ElementInfo',i) if nat else ('UserText','')
    SIG=(-43,-47,9,0)+fonte('label')      # fixed text in QET 0.100: it does not show the label of a contact that is not linked
    C=[(0,-47,9,0)+fonte('plc_address'),(4,-12,7,0)+fonte('plc_t1')]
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
    P.defi('morsetto','Morsetto','terminal',[('type','generic'),('function','generic')],(-10,-20,30,40),[(0,-10,'n','1'),(0,10,'s','2')],ln(0,-10,0,-5)+f'<ellipse x="-5" y="-5" width="10" height="10" style="{st}" antialias="true"/>'+ln(0,5,0,10),[(6,-9,8,0,'ElementInfo','label')])
    for w,y2,tit in (('',20,''),('_lungo',90,' (interno quadro)')):
        P.defi('campo_di'+w,'Contatto in campo'+tit,'simple',[],(-20,-30,50,y2//10*10+40),[(0,-20,'n','1'),(0,y2,'s','2')],ln(0,-20,0,-8)+ln(-8,-8,0,10)+ln(0,10,0,y2),[(6,-9,8,0,'ElementInfo','label')])
        P.defi('campo_do'+w,'Utilizzatore'+tit,'simple',[],(-20,-30,60,y2//10*10+40),[(0,-20,'n','1'),(0,y2,'s','2')],ln(0,-20,0,-8)+rt(-12,-8,24,16)+ln(0,8,0,y2),[(14,-9,8,0,'ElementInfo','label')])
    if not frecce:P.defi('potenziale','Potenziale','simple',[],(-20,-10,50,40),[(0,0,'n','1')],ln(0,0,0,8)+ln(-7,8,7,8),[(-8,6,11,0,'UserText','')])
    P.defi('alimentazione','Alimentazione modulo','simple',[],(-40,-30,80,60),[(0,20,'s','1')],rt(-32,-22,64,32)+ln(0,10,0,20),[(-31,-24,7,0,'UserText',''),(-31,-10,8,0,'UserText','')])
    maestri=[];pag=[]
    for s,g in M.items():
        natm=nat and any(t not in SENZA_IO for t in g)      # native PLC table only if there is something to put in it
        can=[c for t,b in g.items() for c in b['can'] if not (natm and t in COL_NOME)];c0=next(iter(g.values()))['c'];n=len(can)
        titolo=f"{s}  {c0['Codice']}  "+' + '.join(dict.fromkeys(T_(b['c']['Descrizione']) for b in g.values()))
        largh={0:0,1:70,2:240,3:80,4:80};nb=1 if n<=(24 if natm else 16) else 2;per=-(-n//nb);rows=20 if per<=24 else 17
        nome='modulo_'+re.sub(r'\W+','_',c0['Codice']).lower()
        W=480 if nb==1 else 953 if natm else 985;H=40+(per+1)*rows+2;dis=rt(0,0,W,H)+(f'<plc_table x="5" y="35" style="{st}"/>' if natm else '')
        P.defi(nome,c0['Codice'],'master',[('type','plc' if natm else 'coil')],(-10,-10,W//10*10+30,(H+29)//10*10),[],dis,[(5,3,11,0,'ElementInfo','label'),(60,3,9,0,'ElementInfo','designation'),(230,3,8,0,'ElementInfo','description')])
        maestri.append((s,g,can,c0,nome,titolo,largh,rows,n,nb,per,natm))
    # two modules per summary page
    ME=[];posto=2;p=None
    for k,m in enumerate(maestri):
        s,g,can,c0,nome,titolo,largh,rows,n,nb,per,natm=m
        if posto+nb>2:p=P.pagina(T_('RIEPILOGO PLC')+' '+s);posto=0
        else:p['t']+=' - '+s
        ex=''
        if natm:
            ex='<plcMasterData rowHeight="%d"><breakPositions>%s</breakPositions><columnWidths>'%(rows,f'<break>{per}</break>' if nb==2 else '')+''.join(f'<column index="{i}" width="{w}"/>' for i,w in largh.items() if w)+'</columnWidths><columnVisibility>'+''.join(f'<column index="{i}" visible="{"true" if w else "false"}"/>' for i,w in largh.items())+f'</columnVisibility><cellFont family="Liberation Sans" size="7" bold="false"/><columnNames>'+''.join(f'<column index="{i}">{t}</column>' for i,t in enumerate(map(T_,('Tipo','Indirizzo','Funzione','Campo','Pagina'))))+'</columnNames><showHeaders>1</showHeaders><plcIOs>'+''.join(f'<plcIO type="{"entree" if c["tipo"] in ("DI","AI") else "sortie"}_{"analogique" if c["tipo"] in ("AI","AO") else "digitale"}" address={A(c["ad"])} functionText={A(c["des"] or T_("RISERVA"))} comment={A(c["campo"])} crossRef="" terminalCount="1"><terminal>{X(c["pin"])}</terminal></plcIO>' for c in can)+'</plcIOs></plcMasterData>'
        e=P.metti(p,nome,30+posto*500,50,dict(label=s,designation=c0['Codice'],description=' + '.join(dict.fromkeys(T_(b['c']['Descrizione']) for b in g.values())),manufacturer=c0['Marca']),extra=ex);posto+=nb;ME.append((e,p))
    for (s,g,can,c0,nome,titolo,largh,rows,n,nb,per,natm),(e,p0) in zip(maestri,ME):
        base=0
        for t,b in g.items():
            L=b['can']
            alim=b['c']['alim'];nome=T_(dict(DI='INGRESSI',DO='USCITE',AI='INGRESSI ANALOGICI',AO='USCITE ANALOGICHE',NET='PORTE DI RETE',ENC='SEGNALI ENCODER',MOD='MODULO')[t]);io=nat and t not in SENZA_IO
            for q in range(0,max(len(L),-(-len(alim)//7)*8 if frecce else 0),8):
                gr=L[q:q+8];p=P.pagina(f"{s} {nome} "+(' - '.join(dict.fromkeys((gr[0]['ad'],gr[-1]['ad']))) if gr else T_('ALIMENTAZIONE')+(f' {q//8+1}' if q else '')))
                uso={};usi.append((p,uso))
                p['i'].append((30,30,11,f"{s}  {c0['Codice']}  {T_(b['c']['Descrizione'])}"))
                linee={}
                if frecce:      # at most 7 per page, between one drop and the next
                    for i,(pin,nm,pot) in enumerate(alim[q//8*7:q//8*7+7]):uso.setdefault(pot,[]).append((P.metti(p,'alimentazione',X0+60+i*120,500,val=[pin,nm]),0))
                elif q==0 and alim:
                    p['i'].append((30,520,8,T_('ALIMENTAZIONE E COMUNI')))
                    for i,(pin,nm,pot) in enumerate(b['c']['alim']):
                        z=P.metti(p,'alimentazione',90+i*120,560,val=[pin,nm]);P.filo(p,z,0,P.metti(p,'potenziale',90+i*120,600,val=[pot]),0,pot)
                for i,c in enumerate(gr):
                    x=X0+i*120;idx=base+q+i;inf={} if io else dict(label=s,function=c['des'] or T_('RISERVA'))
                    z=P.metti(p,'canale_'+t.lower()+('_pin_lungo' if t in ('AI','AO') and largo(c['pin'],7)>40 else ''),x,YC,dict(inf),[] if io else [c['ad'],c['pin'],s])
                    if io:     # QET 0.100: no link, it would draw the cross-reference over the summary, which already has the Page column
                        z['lk'].append((e['u'],None));e['lk'].append((z['u'],idx))
                        z['info'].update(plc_address=c['ad'],plc_function=c['des'] or T_('RISERVA'),plc_t1=c['pin'],label=s)
                    c['pag']=numero(P.pag.index(p)+1)
                    prec=(z,0);y=210 if frecce else 220
                    if t in ('AI','AO'):    # analogue: the two ends go to the sensor/actuator on another page (page arrows)
                        for k,(dx,yy,seg) in enumerate(((-10,250,'+'),(10,290,'-')) if c['des'] else ()):   # spare: no wires
                            if frecce:f=P.metti(p,ARRIVA if t=='AI' else PARTE,x+dx,yy,giro=3 if t=='AI' else 1)      # vertical, terminal towards the channel
                            else:f=P.metti(p,'potenziale',x+dx,yy,val=[c['ad']+seg])
                            P.filo(p,z,k,f,0,c['ad']+seg)
                        c['campo']=c['mors']=''
                    if t in COL_NOME:       # the cable goes to the device on another page
                        if c['des']:
                            f=P.metti(p,PARTE,x,250,giro=1) if frecce else P.metti(p,'potenziale',x,250,val=[c['ad']])
                            P.filo(p,z,0,f,0,f"{s}-{c['ad']}")
                        c['campo']=c['mors']=''
                    if c['mors']:
                        m=P.metti(p,'morsetto',x,y,dict(label=c['mors']));P.filo(p,*prec,m,0,c['ad']);prec=(m,1)
                    if c['campo']:
                        f=P.metti(p,'campo_'+t.lower()+('' if c['mors'] else '_lungo'),x,290 if frecce else 310,dict(label=c['campo']));P.filo(p,*prec,f,0,c['ad']);fine=(f,1)
                        if c['mors']:
                            m=P.metti(p,'morsetto',x,370 if frecce else 390,dict(label=c['mors']));P.filo(p,f,1,m,0,c['com']);fine=(m,1)
                        if frecce:uso.setdefault(c['com'],[]).append(fine)
                        elif c['com'] in linee:P.filo(p,*linee[c['com']],*fine,c['com'])
                        else:P.filo(p,*fine,P.metti(p,'potenziale',x,440,val=[c['com']]),0,c['com'])
                        linee[c['com']]=fine
                    r=a_capo(c['des'] or T_('RISERVA'),8,min(108,1034-x) if frecce else 118)     # below the channel: to the right of its wire, without touching the next one or the border
                    for h,v in enumerate(r):p['i'].append((x+6,390+h*(20 if len(r)<5 else 14),8,v) if frecce else (x-40,460+h*20,8,v))
            if t not in COL_NOME or not natm:base+=len(L)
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
    if frecce:linee_alimentazione(P,usi,uscite)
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
