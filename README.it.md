<p align="center"><img src="immagini/icona.svg" width="96" alt="QET Toolkit"></p>

# QET Toolkit

🇬🇧 [English](README.md) · 🇮🇹 Italiano

### 📖 [Guida completa, con schermate](GUIDA.md)

Strumenti per gli schemi [QElectroTech](https://qelectrotech.org) (`.qet`): pagine PLC, morsettiere, modifiche in blocco (anche con Excel), distinta, motori e carichi, controllo e correzione. Funziona su Linux e Windows, sul tuo computer. Internet serve solo per aggiornare QElectroTech dalla pagina di avvio. Serve solo Python 3.8 o successivo.

La pagina è in italiano e in inglese: segue la lingua del computer e si cambia in alto a destra. La guida è in tutte e due le lingue. I nomi nel codice e le intestazioni dei file dei dati sono in italiano; i commenti nel codice sono in inglese. Il progetto prima si chiamava ControllaQET.

> **In sviluppo.** I controlli sono indicativi e non sostituiscono il progettista, i manuali e le norme. Progetto indipendente e non ufficiale, non fa parte di QElectroTech.

## Progetto aperto, cerca chi lo segua

Chi lo ha creato non ha tempo di gestirlo da solo. Correzioni e miglioramenti sono benvenuti con una *pull request*; per un errore basta una *issue*. Vanno bene sia l'italiano sia l'inglese. Se vuoi occuparti del progetto con continuità, scrivilo in una *issue*: si può diventare collaboratori. Cosa fa il programma, file per file, e dove serve aiuto: [elenco delle funzioni](FUNCTIONS.md) (in inglese).

`controlla_qet.py` comincia con una guida al codice e un glossario dei nomi. Prima di proporre una modifica lancia le prove: `python3 -m unittest discover -s test`. Per i pin dei moduli PLC indica manuale e pagina.

## Cosa fa

La pagina si apre nel browser, con una scheda per ogni lavoro:

| Scheda | A cosa serve |
|---|---|
| **Motori e carichi** | La catena di ogni motore (protezione, comando, inverter, morsetti, cavo) e il carico sulle fasi |
| **PLC** | Pagine PLC da una tabella I/O, anche per CPU, bus adapter e alimentatori con porte di rete e morsetti di alimentazione; compilata nella pagina o in Excel, nello schema o in un file a parte. Ogni canale digitale finisce su un morsetto, un rimando di pagina o la bobina di un relè di interfaccia. Una pagina elenca i codici da ordinare |
| **Parametri** | Modifiche in blocco di fili, dati dei componenti, cartiglio e testi, su tutto lo schema o su una parte; oppure uno per uno, esportando una tabella Excel e rileggendola |
| **Morsettiere** | Ordine e disegno delle morsettiere, singole e doppie |
| **Distinta** | Dati per la distinta di QElectroTech, con un catalogo proprio |
| **Confronto** | Cosa è cambiato tra due revisioni di uno schema: componenti, fili, morsetti, canali PLC, testi e cartiglio. L'elenco si stampa o si esporta in Excel |
| **Controllo** | Sigle, rimandi, fili, morsetti e indirizzi PLC; fusibili e termiche rispetto a fili, carico e tabelle; ortografia e termini non uniformi |
| **Dati** | Le tabelle e le regole usate dal programma, modificabili come in un foglio di calcolo |

Avviato senza un file, il programma mostra quattro pulsanti: apri uno schema, crea un progetto nuovo con la copertina già compilata, apri il catalogo dei materiali, gestisci tutte le tabelle dei dati. Il progetto nuovo ha già compilati anche il cartiglio (scelto tra quelli installati con QElectroTech o i tuoi, con l'anteprima) e le proprietà del progetto, con gli stessi dati. Il catalogo si esporta in Excel e si reimporta; finché non ne hai uno tuo ne vedi uno piccolo di esempio.

Prima della prima modifica lo schema originale viene messo nella cartella `TOOLKIT_DATA` e non viene più toccato; l'ultima modifica si può annullare. Nella stessa cartella ci sono tabelle, rapporti e backup: accanto resta solo lo schema, sempre all'ultima versione. "Chiudi e apri in QET" chiude il programma e lo apre in QElectroTech.

<p align="center"><a href="https://github.com/orlandil/QET-Toolkit/blob/video/video_it.mp4"><img src="https://raw.githubusercontent.com/orlandil/QET-Toolkit/video/video_it.png" alt="Il controllo di uno schema: i valori corretti sono cerchiati" width="640"></a><br>▶ <a href="https://github.com/orlandil/QET-Toolkit/blob/video/video_it.mp4">Guarda il video: 81 secondi</a></p>

## Schermate

![Scheda Controllo: errori trovati e correzioni pronte](immagini/check.png)

![Scheda Motori e carichi: catena dei motori e carico sulle fasi](immagini/motors.png)

![Scheda PLC: moduli e ingressi](immagini/plc.png)

![Scheda Morsettiere: ordine dei morsetti](immagini/terminal_strips.png)

## Scaricare

Apri l'[ultima versione](https://github.com/orlandil/QET-Toolkit/releases/latest), scarica **Source code (zip)** ed estrailo dove vuoi. Per aggiornare, estrai la versione nuova e copiaci dentro la tua vecchia cartella `personale/`.

## Funzioni aggiunte, versione per versione

| Versione | Funzioni nuove |
|---|---|
| **2.8.2** | Sicurezza: il browser blocca ogni invio in sottofondo dalle pagine verso indirizzi fuori dal computer, e gli aggiornamenti si accettano solo da GitHub e Flathub |
| **2.8.1** | Aggiorna QElectroTech: data di pubblicazione di ogni versione e pulsante **i** con le novità |
| **2.8.0** | Aggiorna QElectroTech dalla pagina di avvio: versione ufficiale e beta, vecchie versioni, quale apre i file `.qet` |
| **2.7.2** | Pagine PLC: pin dei moduli ET200SP che alimentano sensori e carichi, da spuntare se li usi |
| **2.7.1** | Pagine PLC: se un modulo è già disegnato in una pagina fatta a mano, il programma chiede se inserirlo lo stesso o saltarlo |
| **2.7.0** | Pagine PLC: negli ingressi il filo entra dall'alto, con positivo e negativo in alto; alimentazioni del modulo e comuni dei canali separati, prima dei canali; ingressi e uscite su pagine diverse · Gestione dati: tutte le tabelle si cambiano come in un foglio di calcolo, con controllo degli errori, versioni precedenti e confronto con un CSV · Pagine a tutta larghezza · Windows: la scelta del file funziona anche senza tkinter |
| **2.6.0** | Archivio materiali nel formato dell'elenco materiali di QElectroTech: lo stesso file vale nei due programmi · Più articoli insieme: elimina, preferiti, stesso valore in una colonna · Misure, montaggio, asse DIN, dati elettrici, numero d'ordine · Accessori legati al loro articolo principale |
| **2.5.0** | Un comando solo per i numeri di filo: nasconde i doppi, rimette visibili quelli che mancano, scrive ognuno accanto al suo filo · Il lato parte da quello impostato nel progetto di QElectroTech |
| **2.4.0** | Lato dei numeri di filo: a sinistra o a destra dei fili verticali, sopra o sotto quelli orizzontali, su tutto lo schema o su alcune pagine |
| **2.3.0** | Numeri di filo lontani dal loro filo, o uno sopra l'altro, rimessi accanto, vicino a frecce e morsetti · Un testo corretto nello schema viene corretto anche nella tabella I/O · `tutte` accettato nei filtri |
| **2.2.0** | Cartella `TOOLKIT_DATA` per originale, backup, tabelle e rapporti: accanto resta solo lo schema aggiornato · Pulsante "Rinomina" per lo schema e tutti i suoi file · "Metti in ordine" per i lavori iniziati con le versioni precedenti · Tipo di modulo (CPU, DI, DQ, AI, AQ) nella scheda PLC |
| **2.1.0** | Rimandi di pagina accoppiati per numero di filo · Numeri di filo ripetuti nascosti, tranne vicino a frecce e morsetti · Indirizzi PLC modificabili anche da Excel · Testi e indirizzi aggiornati anche nelle pagine PLC ritoccate a mano, senza toccare il disegno |
| **2.0.0** | Guida con schermate, in italiano e in inglese · Terminazione di ogni canale PLC: morsetto, rimando o bobina di relè · Linee del positivo e del negativo su ogni pagina con canali digitali · Pagina con i codici PLC da ordinare · Basette ET 200SP · Scelta dei canali da disegnare · Preferiti · Tabella degli indirizzi PLC |
| **1.2.1** | Modulo contatore Siemens TM Count e segnali encoder |
| **1.2.0** | Pagine PLC per CPU, bus adapter e alimentatori · 82 codici Siemens e Omron in più |
| **1.1.0** | Tema chiaro e scuro · Risultato riassunto in cima a ogni scheda |
| **1.0.0** | Prima versione numerata · Interfaccia in inglese · Scheda Confronto · Pulsante "Chiudi e apri in QET" |

Correzioni e modifiche sono nelle [note di ogni versione](https://github.com/orlandil/QET-Toolkit/releases).

## Uso

C'è un solo programma da avviare: tutto il resto è nelle sue schede e nella pagina di avvio.

```
python3 controlla_qet.py                               # pagina di avvio: apri, nuovo progetto, catalogo
python3 controlla_qet.py esempi/nastro_di_prova.qet    # apre subito uno schema
python3 controlla_qet.py --help                        # tutte le opzioni
```

Su Windows fai doppio clic su `avvia_windows.bat` o trascinaci sopra lo schema `.qet`. Tutte le funzioni, scheda per scheda, sono nella [guida](GUIDA.md).

## Dati modificabili

Tabelle e regole sono file CSV nella cartella `dati/`. Le righe che iniziano con `#`, in cima a ogni file, spiegano a cosa serve e come si compila ogni colonna. Si cambiano da "Gestione dati", nella pagina di avvio, o dalla scheda "Dati" di uno schema: le modifiche vanno in `personale/`, che ha la precedenza. Una versione nuova del programma può aggiungere righe alle tue tabelle, ma non cambia e non toglie le tue.

I valori in `dati/` sono punti di partenza da verificare. Nei moduli PLC la colonna "Fonte pin" dice da dove arrivano i pin e quali sono da controllare.

## Aggiungere una lingua

Copia `lingue/en.csv`, per esempio in `lingue/fr.csv`, e traduci la seconda colonna. Lascia `{1}`, `{2}`... al loro posto: stanno per nomi e numeri. La lingua nuova compare da sola nell'elenco della pagina. Quello che non è tradotto resta in italiano.

## Stato delle prove

- Provato su Linux con QET 0.9, con la stabile 0.100 e con la versione di sviluppo 0.200.1.
- A ogni modifica GitHub lancia le prove automatiche su Linux e Windows. Su Windows nessuno ha ancora usato il programma.

## Sviluppo con IA

Il codice è stato scritto con l'aiuto di Claude (Anthropic), su indicazioni e prove di chi mantiene il progetto. Nelle segnalazioni usa schemi inventati.

## Licenze

- Codice e tabelle: GNU GPL versione 2 o successive ([LICENSE](LICENSE)).
- `dizionario_it_en.txt.gz`: derivato da Italian Writing Aids (GNU GPL 3, A. Pescetti e altri), SCOWL/Hunspell e pyspellchecker (MIT). Vale la GPL 3 ([testo](licenze/GPL-3.0.txt)), quindi il pacchetto completo di dizionario si distribuisce con la GPL 3. Il programma funziona anche senza.
- Frecce di rimando, morsetti e bobine dei relè nelle pagine PLC: simboli della raccolta di QElectroTech ([licenza dei simboli](https://qelectrotech.org/wiki/doc/elements_license)).
- Pin dei moduli Omron NX: presi da [qet-io-builder](https://github.com/fa-yoshinobu/qet-io-builder) (MIT, [testo](licenze/qet-io-builder-MIT.txt)).
