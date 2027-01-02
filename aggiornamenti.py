#!/usr/bin/env python3
"""Updates QElectroTech itself: the official version and the beta (the daily development build).

This is the only part of the toolkit that uses the internet: GitHub and, on Linux, Flathub. It connects only when its page is
opened and sends nothing about the user or the diagrams.

Linux: the official version is the Flatpak one, the beta an AppImage in ~/Applications/QElectroTech-beta.
Windows: the ready-to-use packages, in the QElectroTech folder of the user; each version keeps its settings in "conf".
The version replaced by an update stays on the disk, hidden and named after its number: it can be put back or deleted.

Usage:  python3 aggiornamenti.py                 (page in the browser)
        python3 aggiornamenti.py --controlla     (only says what is new)
        python3 aggiornamenti.py --sviluppo      (updates the beta, without the page)
        python3 aggiornamenti.py --ripristina [version]
        python3 aggiornamenti.py --apre beta|ufficiale   (Linux: which one opens the .qet files)
Standard library only. The code was written with Claude (Anthropic)."""
import hashlib
import http.server
import json
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

import lingua
import stile
from lingua import t as T

REPO = "https://api.github.com/repos/qelectrotech/qelectrotech-source-mirror"
REPO_FLATPAK = "https://api.github.com/repos/flathub/org.qelectrotech.QElectroTech"
API = REPO + "/releases"
APP = "org.qelectrotech.QElectroTech"
WINDOWS = sys.platform == "win32"
DISPONIBILE = WINDOWS or sys.platform.startswith("linux")
CASA = Path.home()
NOMI = {"ufficiale": "QElectroTech", "beta": "QElectroTech (beta)"}
# Linux
CARTELLA = Path(os.environ.get("QET_CARTELLA", str(CASA / "Applications" / "QElectroTech-beta")))
PROGRAMMA = CARTELLA / "QElectroTech (beta).AppImage"
VERSIONE = CARTELLA / "versione.txt"
SCARTATA = CARTELLA / ".versione-scartata.txt"      # version removed by putting an old one back: not offered as an update
VOCI = CASA / ".local/share/applications"
VOCE = {"ufficiale": APP + ".desktop", "beta": "qelectrotech-beta.desktop"}
TIPI = ["application/x-qet-project", "application/x-qet-element", "application/x-qet-titleblock"]
AMBIENTE = dict(os.environ, APPIMAGELAUNCHER_DISABLE="1")       # otherwise AppImageLauncher asks every time whether to move the file
# Windows
RADICE = Path(os.environ.get("QET_CARTELLA", str(CASA / "QElectroTech")))


def esegui(*comando, **opzioni):
    if WINDOWS:
        opzioni.setdefault("creationflags", 0x08000000)     # no black window
    return subprocess.run(comando, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, errors="replace", **opzioni)


def permesso(indirizzo):
    """Only GitHub, and only encrypted. Any other address is refused."""
    u = urllib.parse.urlsplit(indirizzo)
    if u.scheme != "https" or not (u.hostname in ("github.com", "api.github.com") or (u.hostname or "").endswith(".githubusercontent.com")):
        raise ValueError("Indirizzo non previsto: non mi collego.")
    return indirizzo


class _Rimando(urllib.request.HTTPRedirectHandler):
    """GitHub sends the downloads to another address of its own: that one is checked too."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, permesso(newurl))


def collega(indirizzo):
    """The only function of the whole program that uses the internet. It asks for a public address and sends nothing of the user."""
    return urllib.request.build_opener(_Rimando).open(urllib.request.Request(permesso(indirizzo), headers={"User-Agent": "aggiorna-qet"}), timeout=30)


def numero(testo):
    """Build number in "0.200.1-r14136"."""
    m = re.search(r"-r(\d+)", testo or "")
    return int(m.group(1)) if m else 0


def leggi(file):
    try:
        return file.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def scarica(scelto, nuovo, avanza):
    """Downloads and checks: the file stays only if it is the published one."""
    nuovo.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(str(nuovo.parent)).free < scelto["size"] * (6 if WINDOWS else 3):
        raise ValueError("Non c'è abbastanza spazio libero sul disco.")
    atteso = (scelto.get("digest") or "").replace("sha256:", "")
    if not atteso:
        raise ValueError("GitHub non dà l'impronta del file: non posso controllarlo.")
    impronta, fatti = hashlib.sha256(), 0
    try:
        with collega(scelto["browser_download_url"]) as da, open(str(nuovo), "wb") as a:
            for pezzo in iter(lambda: da.read(1 << 18), b""):
                a.write(pezzo)
                impronta.update(pezzo)
                fatti += len(pezzo)
                avanza(min(fatti * 100 // scelto["size"], 99))
        if impronta.hexdigest() != atteso:
            raise ValueError("Il file scaricato è incompleto o rovinato. Non ho cambiato niente: riprova.")
    except BaseException:
        if nuovo.exists():
            nuovo.unlink()
        raise


def _riga(nome, qui, disponibile, nuova, tolta=False, scelto=None, date=("", ""), commit=("", ""), novita=""):
    """What is known about one version. stato: uguale, nuova, tolta (removed by the user), manca (not installed).
    date, commit: of the installed package and of the available one, "" when unknown; novita: release notes, if it has them."""
    return {"nome": nome, "qui": qui, "disponibile": disponibile, "file": scelto, "data_qui": date[0] if qui else "", "data": date[1], "commit": commit, "novita": novita,
            "stato": "manca" if not qui else "uguale" if not nuova else "tolta" if tolta else "nuova"}


def _giorno(testo):
    """"2027-01-01T10:00:48Z" as 01/01/2027."""
    m = re.search(r"(\d{4})-(\d\d)-(\d\d)", testo or "")
    return "%s/%s/%s" % m.groups()[::-1] if m else ""


def _pubblicate():
    """File with the date and the commit of the versions seen here: GitHub keeps only the latest beta."""
    return (RADICE if WINDOWS else CARTELLA) / ".pubblicate.json"


def _ricorda(versione, data, commit):
    """Notes the version available now and returns {version: [date, commit]} of those seen so far."""
    file = _pubblicate()
    try:
        viste = json.loads(leggi(file) or "{}")
    except ValueError:
        viste = {}
    if viste.get(versione) != [data, commit] and file.parent.is_dir():
        viste[versione] = [data, commit]
        file.write_text(json.dumps(viste), encoding="utf-8")
        _visibile(file, False)
    return viste


def _principali(commit, ultimo):
    """The steps of the main line, the newest first: what a pull request brought counts once, with its title."""
    per_nome, r = {c["sha"]: c for c in commit}, []
    c = next((c for c in commit if c["sha"].startswith(ultimo)), None)
    while c:
        testa, _, resto = c["commit"]["message"].partition("\n")
        testo = " ".join(resto.split()) if testa.startswith("Merge pull request") and resto.strip() else testa
        if not testo.startswith("Merge "):
            r.append({"data": _giorno(c["commit"]["committer"]["date"]), "testo": testo[:200]})
        c = per_nome.get(c["parents"][0]["sha"]) if c["parents"] else None
    return r


def novita(v):
    """What changed: from the installed version to the available one or, if that is not known, the latest changes."""
    if v["novita"]:
        voci = [re.sub(r"[*`]", "", m).strip()[:200] for m in re.findall(r"^\s*[-*]\s+(.+)$", v["novita"], re.M)]
        return {"da": "", "voci": [{"data": "", "testo": x} for x in voci[:40]]}
    prima, dopo = v["commit"]
    repo = REPO_FLATPAK if v["nome"] == "ufficiale" else REPO
    if not dopo:
        return {"da": "", "voci": []}
    confronto = bool(prima) and prima != dopo
    with collega(repo + ("/compare/%s...%s?per_page=250" % (prima, dopo) if confronto else "/commits?sha=%s&per_page=60" % dopo)) as x:
        d = json.loads(x.read().decode("utf-8"))
    return {"da": v["qui"] if confronto else "", "voci": _principali(d["commits"] if confronto else d, dopo)[:60 if confronto else 15]}


# ---- Linux

def _nascondi(cartella, nomi):
    """The file manager does not show the names written in .hidden."""
    elenco = cartella / ".hidden"
    gia = [n for n in leggi(elenco).splitlines() if (cartella / n).exists()]
    elenco.write_text("".join(n + "\n" for n in gia + [n for n in nomi if n not in gia]), encoding="utf-8")


def _cerca_ufficiale():
    if not shutil.which("flatpak"):
        raise ValueError("Su questo PC manca Flatpak: la versione ufficiale non si può aggiornare da qui.")
    versione = re.compile(r"^\s*(?:Version|Versione):\s*(\S+)", re.M)
    info = esegui("flatpak", "info", APP, env=dict(os.environ, LC_ALL="C.UTF-8"))
    m = versione.search(info.stdout)
    qui = m.group(1) if m else "?" if info.returncode == 0 else ""
    remota = esegui("flatpak", "remote-info", "flathub", APP, env=dict(os.environ, LC_ALL="C.UTF-8"))
    if remota.returncode:
        raise ValueError("Flathub non risponde. Internet funziona?")
    m = versione.search(remota.stdout)
    disponibile = m.group(1) if m else "?"
    date, fonti = [_giorno(x.stdout[x.stdout.find("Date:"):]) if "Date:" in x.stdout else "" for x in (info, remota)], [re.search(r"Subject:.*\(([0-9a-f]{7,40})\)", x.stdout) for x in (info, remota)]
    commit = [esegui("flatpak", *c).stdout.strip() for c in (("info", "--show-commit", APP), ("remote-info", "--show-commit", "flathub", APP))] if qui else ["", ""]
    return _riga("ufficiale", qui, disponibile, bool(commit[1]) and commit[0] != commit[1], date=date, commit=[m.group(1) if m else "" for m in fonti])


def _date_beta(qui, disponibile, scelto, uscita):
    """(dates, commits) of the installed beta and of the available one. The tag of the release is old: the commit is in its text."""
    m = re.search(r"Commit\W+([0-9a-f]{40})", uscita.get("body") or "")
    viste = _ricorda(disponibile, _giorno(scelto.get("updated_at")), m.group(1) if m else "")
    return tuple(zip(viste.get(qui, ["", ""]), viste.get(disponibile, [_giorno(scelto.get("updated_at")), m.group(1) if m else ""])))


def _cerca_beta():
    if platform.machine() not in ("x86_64", "AMD64"):
        raise ValueError("La beta per Linux esiste solo per PC a 64 bit Intel o AMD.")
    with collega(API + "/tags/nightly-qt6") as r:
        uscita = json.loads(r.read().decode("utf-8"))
    file = [a for a in uscita["assets"] if a["name"].endswith("x86_64.AppImage")]
    if not file:
        raise ValueError("Oggi la beta per questo sistema non c'è: riprova più tardi.")
    scelto = max(file, key=lambda a: numero(a["name"]))
    disponibile = re.sub(r"^QElectroTech_|-x86_64\.AppImage$", "", scelto["name"])
    qui = (leggi(VERSIONE) or "?") if PROGRAMMA.exists() else ""
    return _riga("beta", qui, disponibile, qui != disponibile, disponibile == leggi(SCARTATA), scelto, *_date_beta(qui, disponibile, scelto, uscita))


def altre_copie():
    """AppImages of QET put there by hand."""
    return sorted((CASA / "Applications").glob("QElectroTech_*.AppImage"), key=lambda f: numero(f.name))


def nome_versione(copia):
    return re.sub(r"^QElectroTech[_ ]|(-x86_64.*)?\.AppImage$", "", copia.name)


def nascondi_altre_copie():
    """Copies put there by hand are named after their version and leave the menu and the folder, but stay on the disk.
    Never done by itself: only who calls it decides."""
    copie = altre_copie()
    if not copie or not PROGRAMMA.exists():
        return
    for file in VOCI.glob("appimagekit_*.desktop"):
        testo = leggi(file) + "\n"
        sua = next((c for c in copie if str(c) in testo), None)
        if sua and "\nNoDisplay=true" not in testo:
            testo = re.sub(r"^Name=.*$", "Name=QElectroTech " + nome_versione(sua), testo, count=1, flags=re.M)
            file.write_text(testo.replace("[Desktop Entry]\n", "[Desktop Entry]\nNoDisplay=true\n", 1), encoding="utf-8")
    _nascondi(CASA / "Applications", [c.name for c in copie])


def parte(programma):
    """Does the program really start? (version number only, with empty settings)"""
    with tempfile.TemporaryDirectory() as vuota:
        ambiente = dict(AMBIENTE, QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=vuota, XDG_DATA_HOME=vuota, XDG_CACHE_HOME=vuota)
        try:
            return esegui(str(programma), "--version", env=ambiente, timeout=90).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False


def _icona():
    """The icon is inside the program."""
    with tempfile.TemporaryDirectory() as dove:
        try:
            for nome in (".DirIcon", "qelectrotech.png", "qelectrotech.svg"):
                esegui(str(PROGRAMMA), "--appimage-extract", nome, cwd=dove, env=AMBIENTE, timeout=90)
        except (OSError, subprocess.TimeoutExpired):
            return "applications-engineering"
        radice = Path(dove, "squashfs-root")
        for f in [x for x in sorted(radice.glob("*.[ps][nv]g")) if x.exists()] + [radice / ".DirIcon"]:
            if f.exists():
                fine = CARTELLA / ("icona" + (f.suffix or ".png"))
                shutil.copyfile(str(f), str(fine))
                return str(fine)
    return "applications-engineering"


def _xdg(*a):
    return esegui("xdg-mime", *a).stdout.strip() if shutil.which("xdg-mime") else ""


def chi_apre():
    """"ufficiale", "beta", or "" when another program opens the .qet files."""
    voce = _xdg("query", "default", TIPI[0])
    return next((k for k, v in VOCE.items() if v == voce), "")


def fai_aprire(nome):
    """The version chosen opens diagrams, elements and title blocks with a double click."""
    if nome not in VOCE:
        raise ValueError("richiesta sconosciuta")
    if WINDOWS or not shutil.which("xdg-mime"):
        raise ValueError("Su questo PC la scelta si fa dal sistema: tasto destro su un file .qet, Apri con.")
    if nome == "beta" and not PROGRAMMA.exists():
        raise ValueError("Prima installa questa versione.")
    _xdg("default", VOCE[nome], *TIPI)
    if chi_apre() != nome:
        raise ValueError("Il sistema non ha accettato la scelta.")


def metti_nel_menu():
    """Menu entry of the beta. The program that opens the .qet files stays the one chosen before."""
    prima = {x: _xdg("query", "default", x) for x in TIPI}
    VOCI.mkdir(parents=True, exist_ok=True)
    (VOCI / VOCE["beta"]).write_text(
        "[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=env APPIMAGELAUNCHER_DISABLE=1 \"%s\" %%F\nIcon=%s\nCategories=Graphics;\nMimeType=%s;\n"
        % (NOMI["beta"], T("Versione di prova: usare copie degli schemi"), PROGRAMMA, _icona(), ";".join(TIPI)), encoding="utf-8")
    if shutil.which("update-desktop-database"):
        esegui("update-desktop-database", str(VOCI))
    for x, p in prima.items():
        if p and _xdg("query", "default", x) != p:
            _xdg("default", p, x)


def _togli_voce(file):
    """Removes the menu entry of a copy that is gone. If that copy opened the .qet files, the beta does from now on."""
    for sua in VOCI.glob("appimagekit_*.desktop"):
        if str(file) in leggi(sua):
            sua.unlink()
            for x in TIPI:
                if _xdg("query", "default", x) in ("", sua.name):
                    _xdg("default", VOCE["beta"], x)


def _aggiorna_ufficiale(v):
    r = esegui("flatpak", "update" if v["qui"] else "install", "-y", "--noninteractive", *([APP] if v["qui"] else ["flathub", APP]))
    if r.returncode:
        raise ValueError("Flatpak non è riuscito: %s" % (r.stderr or r.stdout).strip()[-300:])


def _aggiorna_beta(v, avanza):
    nuovo = CARTELLA / "scaricamento.parte"
    scarica(v["file"], nuovo, avanza)
    nuovo.chmod(0o755)
    if not parte(nuovo):
        nuovo.unlink()
        raise ValueError("La versione nuova non si avvia su questo PC. Ho lasciato quella di prima.")
    if PROGRAMMA.exists():
        vecchia = CARTELLA / ("QElectroTech %s.AppImage" % (leggi(VERSIONE) or "0"))
        os.replace(str(PROGRAMMA), str(vecchia))
        _nascondi(CARTELLA, [vecchia.name])
    os.replace(str(nuovo), str(PROGRAMMA))
    VERSIONE.write_text(v["disponibile"] + "\n", encoding="utf-8")
    if SCARTATA.exists():
        SCARTATA.unlink()
    metti_nel_menu()


def _vecchie_linux():
    file = sorted(list(CARTELLA.glob("QElectroTech [0-9]*.AppImage")) + altre_copie(), key=lambda f: numero(f.name), reverse=True)
    return [{"di": "beta", "versione": nome_versione(f), "dove": f} for f in file]


def _ripristina_linux(x):
    file = x["dove"]
    file.chmod(0o755)
    if not parte(file):
        raise ValueError("Questa versione non si avvia su questo PC. Non ho cambiato niente.")
    tolta = leggi(VERSIONE) if PROGRAMMA.exists() else ""
    CARTELLA.mkdir(parents=True, exist_ok=True)
    os.replace(str(file), str(PROGRAMMA))
    VERSIONE.write_text(x["versione"] + "\n", encoding="utf-8")
    if numero(tolta) > max(numero(x["versione"]), numero(leggi(SCARTATA))):
        SCARTATA.write_text(tolta + "\n", encoding="utf-8")
    metti_nel_menu()
    _togli_voce(file)
    _nascondi(file.parent, [])


# ---- Windows

def _cartella(nome):
    return RADICE / ("QElectroTech" if nome == "ufficiale" else "QElectroTech-beta")


def _cancella(p):
    """Removes a file or a folder, read-only files included."""
    def riprova(f, x, _):
        os.chmod(x, stat.S_IWRITE)
        f(x)
    if p.is_dir():
        shutil.rmtree(str(p), onerror=riprova)
    elif p.exists():
        p.unlink()


def _visibile(p, si):
    if WINDOWS:
        esegui("attrib", "-h" if si else "+h", str(p))


def _lancio(cartella):
    """The .bat that starts the program, or None if the folder is not complete."""
    bat = sorted(cartella.glob("Lancer QET*.bat"))
    return bat[0] if bat and any(f.name.lower() == "qelectrotech.exe" for f in cartella.glob("bin/*")) else None


def _cerca_windows(nome):
    with collega(API + ("/latest" if nome == "ufficiale" else "/tags/nightly-qt6")) as r:
        uscita = json.loads(r.read().decode("utf-8"))
    file = [a for a in uscita["assets"] if a["name"].endswith("win64-readytouse.zip") or nome == "ufficiale" and a["name"].endswith("win64-readytouse.7z")]
    if not file:
        raise ValueError("Oggi la beta per questo sistema non c'è: riprova più tardi." if nome == "beta" else "Nell'ultima uscita non trovo il pacchetto per Windows.")
    scelto, versione = max(file, key=lambda a: a.get("updated_at") or ""), uscita["tag_name"]
    m = re.search(r"qelectrotech-([\d.]+).*?git(\d+)", scelto["name"]) if nome == "beta" else None
    if m:
        versione = "%s-r%s" % m.groups()
    c = _cartella(nome)
    qui = (leggi(c / "versione.txt") or "?") if c.exists() else ""
    if nome == "beta":
        date, commit = _date_beta(qui, versione, scelto, uscita)
    else:
        giorno = _giorno(uscita.get("published_at"))
        date, commit = (_ricorda(versione, giorno, "").get(qui, [""])[0], giorno), ("", "")
    return _riga(nome, qui, versione, qui != versione, leggi(c / "scartata.txt") == versione, scelto, date, commit, uscita.get("body") or "" if nome == "ufficiale" else "")


def _estrai(archivio, dove):
    dove.mkdir(parents=True)
    if archivio.suffix == ".zip":
        with zipfile.ZipFile(str(archivio)) as z:
            z.extractall(str(dove))
        return
    sette = [str(Path(os.environ[k], "7-Zip", "7z.exe")) for k in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(k)]
    sette = next((s for s in sette if os.path.exists(s)), None) or shutil.which("7z")
    for c in ([sette, "x", "-y", "-o" + str(dove), str(archivio)] if sette else None,
              [shutil.which("tar"), "-xf", str(archivio), "-C", str(dove)] if shutil.which("tar") else None):      # the tar of Windows 11 reads .7z
        if c and esegui(*c).returncode == 0:
            return
    raise ValueError("Questo Windows non sa aprire i file .7z. Installa 7-Zip da https://www.7-zip.org e riprova.")


def _conf(da, a):
    """Settings and personal collection are in the "conf" folder."""
    if (da / "conf").is_dir():
        _cancella(a / "conf")
        shutil.copytree(str(da / "conf"), str(a / "conf"))


def _sposta(da, a):
    try:
        os.rename(str(da), str(a))
    except OSError:
        raise ValueError("Chiudi QElectroTech e riprova. Non ho cambiato niente.")


def _collegamento(nome):
    """Shortcut on the desktop."""
    c = _cartella(nome)
    if WINDOWS:
        esegui("powershell", "-NoProfile", "-Command",
               "$s=New-Object -ComObject WScript.Shell;$l=$s.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) ($env:QT_NOME+'.lnk')));"
               "$l.TargetPath=$env:QT_BAT;$l.WorkingDirectory=$env:QT_DOVE;$l.IconLocation=(Join-Path $env:QT_DOVE 'bin\\qelectrotech.exe')+',0';$l.WindowStyle=7;$l.Save()",
               env=dict(os.environ, QT_NOME=NOMI[nome], QT_BAT=str(_lancio(c)), QT_DOVE=str(c)))


def _aggiorna_windows(v, avanza):
    fine, archivio = _cartella(v["nome"]), RADICE / Path(v["file"]["name"]).name
    nuova = RADICE / (fine.name + ".nuova")
    _cancella(nuova)
    try:
        scarica(v["file"], archivio, avanza)
        _estrai(archivio, nuova)
        dentro = next((d for d in [nuova] + sorted(x for x in nuova.iterdir() if x.is_dir()) if _lancio(d)), None)
        if not dentro:
            raise ValueError("Nel pacchetto non trovo il programma. Non ho cambiato niente.")
        _conf(fine, dentro)
        (dentro / "versione.txt").write_text(v["disponibile"] + "\n", encoding="utf-8")
        if fine.exists():
            vecchia = RADICE / ("QElectroTech-" + (leggi(fine / "versione.txt") or "0"))
            _cancella(vecchia)
            _sposta(fine, vecchia)
            try:
                _sposta(dentro, fine)
            except ValueError:
                os.rename(str(vecchia), str(fine))
                raise
            _visibile(vecchia, False)
        else:
            _sposta(dentro, fine)
        _collegamento(v["nome"])
    finally:
        for x in (archivio, nuova):
            try:
                _cancella(x)
            except OSError:
                pass


def _vecchie_windows():
    r = [{"di": "beta" if numero(d.name) else "ufficiale", "versione": d.name[len("QElectroTech-"):], "dove": d}
         for d in (RADICE.iterdir() if RADICE.is_dir() else ()) if d.is_dir() and re.match(r"QElectroTech-\d", d.name)]
    return sorted(r, key=lambda x: (numero(x["versione"]), x["versione"]), reverse=True)


def _ripristina_windows(x):
    fine = _cartella(x["di"])
    via = RADICE / (fine.name + ".via")
    _cancella(via)
    scartata = ""
    if not _lancio(x["dove"]):
        raise ValueError("Questa versione è incompleta. Non ho cambiato niente.")
    if fine.exists():
        scartata = max(leggi(fine / "scartata.txt"), leggi(fine / "versione.txt"), key=lambda v: [int(n) for n in re.findall(r"\d+", v)])
        _sposta(fine, via)
    try:
        _sposta(x["dove"], fine)
    except ValueError:
        if via.exists():
            os.rename(str(via), str(fine))
        raise
    _visibile(fine, True)
    if via.exists():
        _conf(via, fine)
        _cancella(via)
    (fine / "versione.txt").write_text(x["versione"] + "\n", encoding="utf-8")
    if scartata:
        (fine / "scartata.txt").write_text(scartata + "\n", encoding="utf-8")
    _collegamento(x["di"])


# ---- the same for both systems

def cerca(nome):
    """State of one version: the installed number, the one available, and whether it has to be updated."""
    return _cerca_windows(nome) if WINDOWS else _cerca_ufficiale() if nome == "ufficiale" else _cerca_beta()


def aggiorna(v, avanza=lambda p: None):
    if WINDOWS:
        _aggiorna_windows(v, avanza)
    elif v["nome"] == "ufficiale":
        _aggiorna_ufficiale(v)
    else:
        _aggiorna_beta(v, avanza)


def vecchie(prova=True):
    """Versions kept aside, the newest first. prova: also checks whether they can be put back."""
    r = _vecchie_windows() if WINDOWS else _vecchie_linux()
    for x in r:
        x["data"] = time.strftime("%d/%m/%Y", time.localtime(x["dove"].stat().st_mtime))
        if prova:
            x["buona"] = bool(_lancio(x["dove"])) if WINDOWS else parte(x["dove"])
    return r


def _trova(di, versione):
    x = next((x for x in vecchie(False) if x["di"] == di and x["versione"] == versione), None)
    if not x:
        raise ValueError("Questa vecchia versione non c'è più.")
    return x


def ripristina(di, versione):
    """The old version goes back in use with the clean name; the newer one is deleted."""
    x = _trova(di, versione)
    _ripristina_windows(x) if WINDOWS else _ripristina_linux(x)


def elimina(di, versione):
    x = _trova(di, versione)
    _cancella(x["dove"])
    if not WINDOWS:
        if PROGRAMMA.exists():
            _togli_voce(x["dove"])
        _nascondi(x["dove"].parent, [])


# ---- page

HTML_PAGINA = """<p class=spi>La beta cambia quasi ogni giorno: ha le funzioni nuove, ma può avere difetti. Aprici solo copie degli schemi.</p>
<div class=riq><table><thead><tr><th>Versione<th>Su questo PC<th>Disponibile<th>Stato<th class=ap>Apre i file .qet<th></thead><tbody id=v></tbody></table><p id=m role=status></p></div>
<h2>Vecchie versioni</h2><div class=riq><p>Restano nascoste sul disco dopo un aggiornamento. Se ne ripristini una, prende il posto di quella in uso, che viene cancellata.</p>
<table><tbody id=w></tbody></table><p id=mw role=status></p></div>"""
PAGINA = """<!DOCTYPE html><html lang=it><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Aggiorna QElectroTech</title>__LINGUA__
<link rel=icon href='__ICONA__'><style>__CSS__
body{max-width:1000px}td{vertical-align:middle}td:last-child{text-align:right;white-space:nowrap}td b{font-weight:600}progress{width:170px;vertical-align:middle;accent-color:var(--v)}#m,#mw{min-height:1.4em}.ap{text-align:center}td small{display:block;color:var(--s);font-size:.8125rem}.nov{width:26px;height:26px;padding:0;margin-left:8px;border-radius:50%;font:italic 700 1rem/1 Georgia,serif}.elenco{white-space:normal;text-align:left!important}.elenco ul{margin:6px 0 10px;padding-left:20px;max-height:340px;overflow:auto}.elenco li{margin:4px 0}.elenco li small{display:inline;margin-right:8px}input[type=radio]{width:20px;height:20px;accent-color:var(--v)}</style>
__TESTATA____CORPO__<script>const P=__P__,el=i=>document.getElementById(i),esc=s=>String(s).replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const STATI={uguale:['aggiornata','fatto'],nuova:['da aggiornare','attenzione'],tolta:['tolta da te',''],manca:['non installata','']};let V=[],W=null,N={},apre='',lavora=false,chiede=null;
async function invia(p,d){try{return await(await fetch(p,{method:'POST',body:JSON.stringify(d||{})})).json()}catch(_){return{ok:false,errore:'Il programma non risponde: riavvialo.'}}}
function dice(i,t,c){el(i).className=c||'';el(i).textContent=t||''}
function elenco(v){const n=N[v.nome];if(!n)return'';return`<tr><td colspan=6 class=elenco>`+(n.attesa?'Cerco...':n.errore?`<span class=errore>${esc(n.errore)}</span>`:!n.voci.length?'Nessuna novità trovata.':
 `<b>${n.da?'Cosa cambia rispetto a quella che hai':'Ultime novità'}</b><ul translate=no>${n.voci.map(x=>`<li><small>${esc(x.data)}</small>${esc(x.testo)}`).join('')}</ul>`)}
async function novita(n){if(N[n]){delete N[n];return mostra()}const q=N[n]={attesa:1};mostra();const r=await invia('novita',{nome:n});if(N[n]===q){N[n]=r.ok?r:{errore:r.errore};mostra()}}
function mostra(){const f=lavora?' disabled':'';
 el('v').innerHTML=V.map((v,i)=>v.errore?`<tr><td><b translate=no>${esc(v.titolo)}</b><td colspan=5 class=attenzione>${esc(v.errore)}`:!v.stato?`<tr><td><b translate=no>${esc(v.titolo)}</b><td colspan=5>Cerco...`:
 `<tr><td><b translate=no>${esc(v.titolo)}</b><td translate=no>${esc(v.qui||'-')}<small>${esc(v.data_qui)}</small><td translate=no>${esc(v.disponibile)}<small>${esc(v.data)}</small><td><span class="${STATI[v.stato][1]}">${STATI[v.stato][0]}</span><button class=nov data-n=${v.nome} title="Novità" aria-label="Novità" aria-expanded=${!!N[v.nome]} translate=no>i</button><td class=ap>${P.scelta?`<input type=radio name=ap data-i=${i} aria-label="Apre i file .qet"${apre===v.nome?' checked':''}${v.qui&&!lavora?'':' disabled'}>`:''}<td>${v.stato==='uguale'?'':`<button class="${v.stato==='nuova'?'p ':''}i i-giu" data-a=${i}${f}>${v.stato==='manca'?'Installa':'Aggiorna'}</button>`}`+elenco(v)).join('');
 el('w').innerHTML=W===null?'<tr><td>Provo le vecchie versioni...':!W.length?'<tr><td>Non ci sono vecchie versioni su questo PC.':W.map((x,i)=>`<tr><td><b translate=no>${esc(x.titolo)} ${esc(x.versione)}</b><td>${esc(x.data)}<td>${x.buona?'si può ripristinare':'non si avvia'}<td>`+(chiede&&chiede.i===i?
 `<button class=${chiede.c==='elimina'?'via':'p'} data-si=1${f}>${chiede.c==='elimina'?'Sì, elimina':'Sì, ripristina'}</button> <button data-no=1>No</button>`:`${x.buona?`<button class="i i-annulla" data-r=${i}${f}>Ripristina</button> `:''}<button data-e=${i}${f}>Elimina</button>`)).join('')}
async function cerca(n){const i=V.findIndex(v=>v.nome===n),r=await invia('cerca',{nome:n});V[i]=Object.assign({nome:n,titolo:P.nomi[n]},r.ok?r.v:{errore:r.errore});if(r.ok)apre=r.apre;mostra()}
async function carica(){N={};V=Object.keys(P.nomi).map(n=>({nome:n,titolo:P.nomi[n]}));W=null;mostra();await Promise.all([...Object.keys(P.nomi).map(cerca),vecchie()])}
async function vecchie(){const r=await invia('vecchie');W=r.ok?r.righe:[];if(!r.ok)dice('mw',r.errore,'errore');mostra()}
async function aspetta(m,fatto){for(;;){const r=await invia('avanzamento');if(!r.ok){dice(m,r.errore,'errore');break}
  if(r.finito){r.errore?dice(m,r.errore,'errore'):dice(m,fatto,'fatto');break}
  if(!el('pg')){el(m).className='';el(m).innerHTML='<progress id=pg max=100></progress> <span id=pt></span>'}
  if(r.percento>0&&r.percento<99){el('pg').value=r.percento;el('pt').textContent='Scarico: '+r.percento+'%'}else{el('pg').removeAttribute('value');el('pt').textContent='Lavoro in corso...'}
  await new Promise(s=>setTimeout(s,500))}lavora=false;await carica()}
async function avvia(c,d,m,fatto){lavora=true;dice('m');dice('mw');mostra();const r=await invia(c,d);if(!r.ok){lavora=false;dice(m,r.errore,'errore');return mostra()}await aspetta(m,fatto)}
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;const d=b.dataset;
 if(d.n)novita(d.n);
 else if(d.a)avvia('aggiorna',{nome:V[d.a].nome},'m','Fatto: la versione nuova è pronta.');
 else if(d.r||d.e){chiede={i:+(d.r||d.e),c:d.r?'ripristina':'elimina'};dice('mw',d.r?'Quella in uso adesso viene cancellata. Da internet si riscarica solo l\\'ultima uscita.':'Viene cancellata dal disco.','attenzione');mostra()}
 else if(d.no){chiede=null;dice('mw');mostra()}
 else if(d.si){const x=W[chiede.i],c=chiede.c;chiede=null;avvia(c,{di:x.di,versione:x.versione},'mw',c==='elimina'?'Eliminata.':'Fatto: la vecchia versione è di nuovo in uso.')}});
document.addEventListener('change',async e=>{if(e.target.name!=='ap')return;const v=V[e.target.dataset.i],r=await invia('apre',{nome:v.nome});if(r.ok)apre=v.nome;dice('m',r.ok?'Fatto: il doppio clic su un file .qet apre la versione scelta.':r.errore,r.ok?'fatto':'errore');mostra()});
setInterval(()=>invia('vivo'),30000);carica()</script></html>"""


def avvia():
    """Starts the page. Returns (address, [time of the last request])."""
    gettone, ultimo = secrets.token_urlsafe(16), [time.time()]
    trovate, lavoro, uno = {}, {"finito": True, "percento": 0, "errore": ""}, threading.Lock()

    def in_sottofondo(f, *a):
        """One job at a time; the page asks how far it is."""
        if not uno.acquire(blocking=False):
            raise ValueError("C'è già un lavoro in corso: aspetta che finisca.")
        lavoro.update(finito=False, percento=0, errore="")

        def corri():
            try:
                f(*a)
            except Exception as e:
                lavoro["errore"] = str(e) or type(e).__name__
            finally:
                lavoro["finito"] = True
                ultimo[0] = time.time()
                uno.release()
        threading.Thread(target=corri, daemon=True).start()

    def avanza(p):
        lavoro["percento"], ultimo[0] = p, time.time()

    def azione(cosa, x):
        if cosa == "cerca":
            if x["nome"] not in NOMI:
                raise ValueError("richiesta sconosciuta")
            try:
                v = trovate[x["nome"]] = cerca(x["nome"])
            except OSError:
                raise ValueError("Nessuna risposta. Internet funziona?")
            return {"v": {k: v[k] for k in ("qui", "disponibile", "stato", "data_qui", "data")}, "apre": "" if WINDOWS else chi_apre()}
        if cosa == "novita":
            try:
                return novita(trovate[x["nome"]])
            except OSError:
                raise ValueError("Nessuna risposta. Internet funziona?")
        if cosa == "vecchie":
            return {"righe": [dict({k: v[k] for k in ("di", "versione", "data", "buona")}, titolo=NOMI[v["di"]]) for v in vecchie()]}
        if cosa == "aggiorna":
            in_sottofondo(aggiorna, trovate[x["nome"]], avanza)
        elif cosa in ("ripristina", "elimina"):
            in_sottofondo(ripristina if cosa == "ripristina" else elimina, x["di"], x["versione"])
        elif cosa == "apre":
            fai_aprire(x["nome"])
        elif cosa == "avanzamento":
            return dict(lavoro)
        elif cosa != "vivo":
            raise ValueError("richiesta sconosciuta")
        return {}

    class Pagina(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _ok(self):
            return self.headers.get("Host") == "127.0.0.1:%d" % self.server.server_port and self.path.startswith("/" + gettone + "/")

        def _invia(self, corpo, tipo, stato=200):
            corpo = corpo.encode("utf-8")
            self.send_response(stato)
            self.send_header("Content-Type", tipo + "; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            for k in stile.PROTEZIONE:
                self.send_header(*k)
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            pezzi = dict(LINGUA=lingua.script(), ICONA=stile.icona(), CSS=stile.BASE, CORPO=HTML_PAGINA,
                         TESTATA=stile.testata("Aggiorna QElectroTech", "Per cercare le versioni nuove serve internet. I tuoi schemi restano su questo computer."),
                         P=json.dumps({"nomi": NOMI, "scelta": not WINDOWS and bool(shutil.which("xdg-mime"))}))
            self._invia(re.sub("__(%s)__" % "|".join(pezzi), lambda m: pezzi[m.group(1)], PAGINA), "text/html")

        def do_POST(self):
            if not self._ok():
                return self._invia("Non trovato", "text/plain", 404)
            ultimo[0] = time.time()
            try:
                x = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8") or "{}")
                r = dict({"ok": True}, **azione(self.path.rsplit("/", 1)[1], x))
            except Exception as e:
                r = {"ok": False, "errore": str(e)}
            self._invia(json.dumps(r), "application/json")

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pagina)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/%s/" % (s.server_port, gettone), ultimo


def main():
    a = sys.argv[1:]
    if "--help" in a or "-h" in a:
        return print(__doc__)
    if "--controlla" in a:
        for nome in NOMI:
            v = cerca(nome)
            print("%s: %s -> %s (%s)" % (NOMI[nome], v["qui"] or "-", v["disponibile"], v["stato"]))
        for x in vecchie(False):
            print("  %s %s" % (NOMI[x["di"]], x["versione"]))
        return print(T("Apre i file .qet"), "=", NOMI.get(chi_apre(), "?")) if not WINDOWS else None
    if "--sviluppo" in a:
        v = cerca("beta")
        if v["stato"] != "uguale":
            aggiorna(v)
        return print(NOMI["beta"], v["disponibile"])
    if "--ripristina" in a:
        x = next((x for x in vecchie(False) if a[-1] in ("--ripristina", x["versione"])), None)
        if not x:
            raise ValueError("Questa vecchia versione non c'è più.")
        ripristina(x["di"], x["versione"])
        return print(NOMI[x["di"]], x["versione"])
    if "--apre" in a:
        fai_aprire(a[-1])
        return print(T("Apre i file .qet"), "=", NOMI[a[-1]])
    url, ultimo = avvia()
    print("Aggiorna QElectroTech:", url, flush=True)
    webbrowser.open(url)
    try:
        while time.time() - ultimo[0] < 180:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as e:
        sys.exit(T(str(e)))
