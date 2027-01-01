"""Updates of QElectroTech: no internet and no real program, everything happens in a temporary folder."""
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import time
import unittest
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import aggiornamenti as a


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.rete, self.mime = {}, {}
        c = self.d / "Applications/QElectroTech-beta"
        for nome, v in dict(CASA=self.d, CARTELLA=c, PROGRAMMA=c / a.PROGRAMMA.name, VERSIONE=c / "versione.txt", SCARTATA=c / ".versione-scartata.txt",
                            VOCI=self.d / "voci", RADICE=self.d / "QElectroTech", collega=lambda u: io.BytesIO(self.rete[u]), _xdg=self.xdg,
                            parte=lambda f: b"rotto" not in Path(f).read_bytes(), _icona=lambda: "x").items():
            p = mock.patch.object(a, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def xdg(self, cosa, *x):
        if cosa == "query":
            return self.mime.get(x[1], "")
        self.mime.update({t: x[0] for t in x[1:]})
        return ""

    def pubblica(self, uscita, tag, nome, dati, impronta=None):
        self.rete["file"] = dati
        self.rete[a.API + uscita] = json.dumps({"tag_name": tag, "assets": [{
            "name": nome, "size": len(dati), "browser_download_url": "file", "digest": "sha256:" + (impronta or hashlib.sha256(dati).hexdigest()), "updated_at": "2027-01-%sT10:00:00Z" % (re.findall(r"\d+", nome)[3:] or ["10"])[0].zfill(2)}],
            "published_at": "2026-01-25T11:54:55Z", "body": "| **Commit** | %s |\n\n- **Wires**: new\n* `Parts`: faster" % hashlib.sha1(nome.encode()).hexdigest()}).encode()


@unittest.skipIf(sys.platform == "win32", "Linux")
class Linux(Base):
    def setUp(self):
        super().setUp()
        for x in (mock.patch.object(a.platform, "machine", lambda: "x86_64"), mock.patch.object(a.shutil, "which", lambda n: "/x/" + n if n == "xdg-mime" else None)):
            x.start()
            self.addCleanup(x.stop)

    def beta(self, n, dati=b"programma", **k):
        self.pubblica("/tags/nightly-qt6", "nightly-qt6", "QElectroTech_0.200.1-r%d-x86_64.AppImage" % n, dati + b"%d" % n, **k)
        return a.cerca("beta")

    def test_giro_completo(self):
        v = self.beta(10)
        self.assertEqual((v["qui"], v["stato"]), ("", "manca"))
        a.aggiorna(v)
        self.assertEqual(self.beta(10)["stato"], "uguale")
        a.fai_aprire("beta")
        a.aggiorna(self.beta(11))
        self.assertEqual(a.chi_apre(), "beta")      # the choice stays after an update
        self.assertEqual([(x["versione"], x["buona"]) for x in a.vecchie()], [("0.200.1-r10", True)])
        self.assertIn("QElectroTech 0.200.1-r10.AppImage", (a.CARTELLA / ".hidden").read_text())
        a.ripristina("beta", "0.200.1-r10")
        self.assertEqual((a.PROGRAMMA.read_bytes(), a.vecchie()), (b"programma10", []))
        self.assertEqual(self.beta(11)["stato"], "tolta")
        self.assertEqual(self.beta(12)["stato"], "nuova")
        self.assertEqual(a.chi_apre(), "beta")
        a.aggiorna(self.beta(12))
        a.elimina("beta", "0.200.1-r10")
        self.assertEqual(a.vecchie(), [])
        with self.assertRaises(ValueError):
            a.elimina("beta", "../../x")

    def test_date_e_novita(self):
        """Date di pubblicazione delle due versioni e cosa cambia tra l'una e l'altra."""
        v = self.beta(10)
        self.assertEqual((v["data_qui"], v["data"]), ("", "10/01/2027"))
        a.aggiorna(v)
        self.assertEqual(self.beta(10)["data_qui"], "10/01/2027")
        v = self.beta(12)
        self.assertEqual((v["data_qui"], v["data"]), ("10/01/2027", "12/01/2027"))

        def commit(sha, testo, *padri):
            return {"sha": sha, "parents": [{"sha": p} for p in padri], "commit": {"message": testo, "committer": {"date": "2027-01-11T08:00:00Z"}}}
        prima, dopo = v["commit"]
        d = [commit("b", "Small step", "a"), commit("c", "Merge pull request #7 from x/y\n\nWires: new check", "a", "b"), commit(dopo, "Typo\n\nlong text", "c")]
        self.rete[a.REPO + "/compare/%s...%s?per_page=250" % (prima, dopo)] = json.dumps({"commits": d}).encode()
        r = a.novita(v)
        self.assertEqual((r["da"], [x["testo"] for x in r["voci"]], r["voci"][0]["data"]), ("0.200.1-r10", ["Typo", "Wires: new check"], "11/01/2027"))
        v["commit"] = ("", dopo)        # installed version unknown: the latest changes
        self.rete[a.REPO + "/commits?sha=%s&per_page=60" % dopo] = json.dumps(d[::-1]).encode()
        self.assertEqual((a.novita(v)["da"], len(a.novita(v)["voci"])), ("", 2))

    def test_flatpak(self):
        """Stesso numero di versione ma pacchetto nuovo: si distinguono dalla data."""
        def risposta(*c, **k):
            vecchio = c[1] == "info"
            testo = ("a" if vecchio else "b") * 64 if "--show-commit" in c else "  Version: 0.100\n  Subject: Merge pull request #1 (%s)\n     Date: %s 08:49:04 +0000\n" % (
                ("55c29344f1e5", "2026-08-09") if vecchio else ("bda1a48e7dcd", "2027-01-01"))
            return mock.Mock(stdout=testo, returncode=0)
        with mock.patch.object(a, "esegui", risposta), mock.patch.object(a.shutil, "which", lambda n: "/x/" + n):
            v = a.cerca("ufficiale")
        self.assertEqual((v["stato"], v["qui"], v["disponibile"], v["data_qui"], v["data"]), ("nuova", "0.100", "0.100", "09/08/2026", "01/01/2027"))
        self.assertEqual(list(v["commit"]), ["55c29344f1e5", "bda1a48e7dcd"])

    def test_niente_cambia_se_va_male(self):
        a.aggiorna(self.beta(10))
        for v in (self.beta(11, impronta="0" * 64), self.beta(11, b"rotto")):
            with self.assertRaises(ValueError):
                a.aggiorna(v)
            self.assertEqual((a.PROGRAMMA.read_bytes(), a.leggi(a.VERSIONE)), (b"programma10", "0.200.1-r10"))
            self.assertFalse((a.CARTELLA / "scaricamento.parte").exists())

    def test_chi_apre(self):
        """L'aggiornamento non cambia chi apre i file; una copia eliminata lascia il posto alla beta."""
        a.VOCI.mkdir()
        copia = self.d / "Applications/QElectroTech_0.200.0-r5-x86_64.AppImage"
        copia.parent.mkdir()
        copia.write_bytes(b"programma5")
        (a.VOCI / "appimagekit_1.desktop").write_text("[Desktop Entry]\nName=QET\nExec=%s %%F\n" % copia)
        self.mime[a.TIPI[0]] = "appimagekit_1.desktop"
        with self.assertRaises(ValueError):
            a.fai_aprire("beta")
        a.aggiorna(self.beta(10))
        self.assertEqual((self.mime[a.TIPI[0]], a.chi_apre()), ("appimagekit_1.desktop", ""))
        self.assertNotIn("NoDisplay", (a.VOCI / "appimagekit_1.desktop").read_text())      # the copies of the user are left alone
        a.nascondi_altre_copie()
        self.assertIn("NoDisplay=true\nName=QElectroTech 0.200.0-r5\n", (a.VOCI / "appimagekit_1.desktop").read_text())
        a.elimina("beta", "0.200.0-r5")
        self.assertEqual(a.chi_apre(), "beta")
        a.fai_aprire("ufficiale")
        self.assertEqual(set(self.mime.values()), {a.APP + ".desktop"})

    def test_pagina(self):
        self.beta(10)
        url, _ = a.avvia()

        def chiedi(cosa, **x):
            with urllib.request.urlopen(url + cosa, json.dumps(x).encode(), timeout=10) as r:
                return json.loads(r.read().decode())
        with urllib.request.urlopen(url, timeout=10) as r:
            self.assertIn("Vecchie versioni", r.read().decode())
        self.assertEqual(chiedi("cerca", nome="beta")["v"]["stato"], "manca")
        self.assertIn("Flatpak", chiedi("cerca", nome="ufficiale")["errore"])
        self.assertTrue(chiedi("aggiorna", nome="beta")["ok"])
        for _ in range(100):
            r = chiedi("avanzamento")
            if r["finito"]:
                break
            time.sleep(.05)
        self.assertEqual((r["finito"], r["errore"]), (True, ""))
        self.assertEqual(chiedi("apre", nome="beta"), {"ok": True})
        self.assertEqual(chiedi("cerca", nome="beta")["apre"], "beta")
        self.assertFalse(chiedi("altro")["ok"])


class Windows(Base):
    """The same functions used on Windows, which work on folders: they can be tried everywhere."""
    def setUp(self):
        super().setUp()
        for nome, v in dict(WINDOWS=True, _visibile=lambda p, si: None, _collegamento=lambda n: None).items():
            p = mock.patch.object(a, nome, v)
            p.start()
            self.addCleanup(p.stop)

    def versione(self, nome, n, intero=True):
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            f.writestr(("" if nome == "beta" else "cartella/") + "Lancer QET.bat", "x")
            f.writestr(("" if nome == "beta" else "cartella/") + "conf/a.ini", "di partenza")
            if intero:
                f.writestr(("" if nome == "beta" else "cartella/") + "bin/QElectroTech.exe", str(n))
        if nome == "beta":
            self.pubblica("/tags/nightly-qt6", "nightly-qt6", "qelectrotech-0.200.1-dev-git%d-x86-win64-readytouse.zip" % n, z.getvalue())
        else:
            self.pubblica("/latest", "0.%d" % n, "qelectrotech-0.%d-win64-readytouse.zip" % n, z.getvalue())
        return a.cerca(nome)

    def test_giro_completo(self):
        for nome, prima in (("beta", "0.200.1-r10"), ("ufficiale", "0.10")):
            c = a._cartella(nome)
            a.aggiorna(self.versione(nome, 10))
            self.assertEqual((a.leggi(c / "versione.txt"), self.versione(nome, 10)["stato"]), (prima, "uguale"))
            (c / "conf/a.ini").write_text("mie")
            v = self.versione(nome, 11)
            self.assertEqual((v["data_qui"], v["data"]), ("10/01/2027", "11/01/2027") if nome == "beta" else ("25/01/2026",) * 2)
            if nome == "ufficiale":
                self.assertEqual([x["testo"] for x in a.novita(v)["voci"]], ["Wires: new", "Parts: faster"])
            a.aggiorna(v)
            self.assertEqual(((c / "conf/a.ini").read_text(), (c / "bin/QElectroTech.exe").read_text()), ("mie", "11"))
            self.assertEqual([(x["di"], x["versione"], x["buona"]) for x in a.vecchie()], [(nome, prima, True)])
            (c / "conf/a.ini").write_text("nuove")
            a.ripristina(nome, prima)
            self.assertEqual(((c / "conf/a.ini").read_text(), (c / "bin/QElectroTech.exe").read_text(), a.vecchie()), ("nuove", "10", []))
            self.assertEqual(self.versione(nome, 11)["stato"], "tolta")
            a.aggiorna(self.versione(nome, 12))
            a.elimina(nome, prima)
            self.assertEqual(a.vecchie(), [])
        self.assertEqual(sorted(x.name for x in a.RADICE.iterdir()), [".pubblicate.json", "QElectroTech", "QElectroTech-beta"])

    def test_pacchetto_incompleto(self):
        a.aggiorna(self.versione("beta", 10))
        with self.assertRaises(ValueError):
            a.aggiorna(self.versione("beta", 11, False))
        self.assertEqual(a.leggi(a._cartella("beta") / "versione.txt"), "0.200.1-r10")
        self.assertEqual([x.name for x in a.RADICE.iterdir() if x.is_dir()], ["QElectroTech-beta"])


if __name__ == "__main__":
    unittest.main()
