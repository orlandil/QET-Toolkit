<p align="center"><img src="immagini/icona.svg" width="80" alt="QET Toolkit"></p>

# Guida di QET Toolkit

🇬🇧 [English](GUIDE.md) · 🇮🇹 Italiano

QET Toolkit lavora sugli schemi [QElectroTech](https://qelectrotech.org) (`.qet`). Disegna le pagine PLC e le morsettiere, cambia molti dati insieme, prepara la distinta e controlla lo schema prima della consegna.

Si usa nel browser, ma tutto resta sul tuo computer: nessun file viene inviato. Internet serve solo se premi **Aggiorna QElectroTech**. In quel caso chiede a GitHub e Flathub le versioni pubblicate: degli schemi e dei tuoi dati non parte niente.

**Indice**

1. [Cosa puoi fare](#1-cosa-puoi-fare)
2. [Installare e avviare](#2-installare-e-avviare)
3. [I primi cinque minuti](#3-i-primi-cinque-minuti)
4. [Come lavora: schema e originale](#4-come-lavora-schema-e-originale)
5. [Nuovo progetto](#5-nuovo-progetto)
6. [Scheda PLC](#6-scheda-plc)
7. [Scheda Morsettiere](#7-scheda-morsettiere)
8. [Scheda Parametri](#8-scheda-parametri)
9. [Catalogo e scheda Distinta](#9-catalogo-e-scheda-distinta)
10. [Scheda Motori e carichi](#10-scheda-motori-e-carichi)
11. [Scheda Controllo](#11-scheda-controllo)
12. [Scheda Confronto](#12-scheda-confronto)
13. [Scheda Dati: adattarlo al tuo modo di lavorare](#13-scheda-dati-adattarlo-al-tuo-modo-di-lavorare)
14. [Un lavoro completo, passo per passo](#14-un-lavoro-completo-passo-per-passo)
15. [Problemi frequenti](#15-problemi-frequenti)
16. [File creati e riga di comando](#16-file-creati-e-riga-di-comando)

---

## 1. Cosa puoi fare

| Voglio... | Vai in |
|---|---|
| Installare o aggiornare QElectroTech, anche la versione beta | Pagina di avvio, **Aggiorna QElectroTech** in alto a destra |
| Iniziare uno schema con copertina e cartiglio già compilati | Pagina di avvio, **Nuovo progetto** |
| Disegnare le pagine PLC partendo da un elenco di ingressi e uscite | **PLC** |
| Scrivere le descrizioni dei canali in Excel | **PLC**, Esporta in Excel |
| Avere la lista dei codici PLC da ordinare | **PLC**: la pagina *Elenco codici PLC* si crea da sola |
| Ordinare e disegnare le morsettiere | **Morsettiere** |
| Mettere sezione o colore a tutti i fili, o cambiare la data su tutte le pagine | **Parametri** |
| Cambiare sigle, fili, pagine e testi uno per uno in una tabella | **Parametri**, Esporta in Excel |
| Assegnare i codici ai componenti per la distinta | **Distinta** |
| Tenere un archivio dei materiali, con i preferiti | **Apri il catalogo** |
| Vedere se ogni motore ha protezione, comando e cavo, e quanto assorbe il quadro | **Motori e carichi** |
| Mettere in ordine i numeri dei fili: doppi, mancanti, fuori posto | **Parametri**, Numeri dei fili |
| Collegare le frecce di rimando tra le pagine | **Controllo**, Rimandi di pagina |
| Trovare sigle doppie, fili senza numero, rimandi aperti, errori di ortografia | **Controllo** |
| Sapere cosa è cambiato rispetto alla revisione precedente | **Confronto** |
| Cambiare tabelle, regole e valori di partenza | Pagina di avvio, **Gestione dati**, oppure la scheda **Dati** |

---

## 2. Installare e avviare

Serve solo Python 3.8 o successivo. Apri l'[ultima versione](https://github.com/orlandil/QET-Toolkit/releases/latest), scarica **Source code (zip)**, estrailo dove vuoi e tieni insieme tutti i file.

**Linux.** Apri il terminale nella cartella e scrivi, una volta sola:

```
python3 controlla_qet.py --installa
```

Poi cerchi **QET Toolkit** tra le applicazioni. Se non vuoi installarlo, lo avvii con `python3 controlla_qet.py`.

**Windows.** Installa Python da [python.org](https://www.python.org), poi fai doppio clic su `avvia_windows.bat`. Puoi anche trascinarci sopra uno schema `.qet`.

Si apre la pagina di avvio:

![Pagina di avvio](immagini/guida/avvio.png)

- **Apri uno schema**: scegli un `.qet` e si aprono le schede di lavoro.
- **Nuovo progetto**: crea uno schema con la copertina compilata ([capitolo 5](#5-nuovo-progetto)).
- **Apri il catalogo**: l'archivio dei materiali ([capitolo 9](#9-catalogo-e-scheda-distinta)).
- **Gestione dati**: le tabelle del programma, dai moduli PLC alle termiche ([capitolo 13](#13-scheda-dati-adattarlo-al-tuo-modo-di-lavorare)).

La lingua, italiano o inglese, si cambia in alto a destra. Vale anche per le tabelle Excel e per le pagine disegnate nello schema.

**Aggiornare.** Estrai la versione nuova e copiaci dentro la tua vecchia cartella `personale/`: contiene tutto quello che hai personalizzato.

---

## 3. I primi cinque minuti

Prova con lo schema di esempio, che contiene errori messi apposta:

1. Avvia il programma, premi **Apri uno schema** e scegli `esempi/nastro_di_prova.qet`.
2. Apri la scheda **Controllo**: vedi errori, punti da verificare e correzioni già pronte.
3. Spunta una correzione e premi **Applica**. Lo schema viene corretto e l'originale messo da parte nella cartella `TOOLKIT_DATA`.
4. Premi **Chiudi e apri in QET**, in alto a destra: il programma si chiude e QElectroTech apre lo schema corretto.

Per rimettere l'esempio com'era: **Riparti dall'originale**.

---

## 4. Come lavora: schema e originale

**Accanto a te c'è un solo file: lo schema, `<nome>.qet`, sempre all'ultima versione.** Tutto il resto è nella cartella `TOOLKIT_DATA`, che nasce da sola lì vicino.

**L'originale resta al sicuro.** Prima della prima modifica viene copiato in `TOOLKIT_DATA/ORIGINALE/<nome>_ORIGINALE.qet` e da lì non viene più toccato. Se la copia non riesce, lo schema non viene modificato.

| Pulsante in alto | Cosa fa |
|---|---|
| **Annulla ultima modifica** | Torna indietro di un passo, uno solo |
| **Riparti dall'originale** | Toglie tutte le modifiche, anche quelle fatte in QElectroTech |
| **Rinomina** | Cambia nome allo schema e a tutti i suoi file in `TOOLKIT_DATA` |
| **Chiudi e apri in QET** | Chiude il programma e apre lo schema in QElectroTech |

**Rinominare o spostare.** Usa **Rinomina** invece di cambiare nome a mano: così i file restano collegati. Prima chiudi lo schema in QElectroTech e le tabelle in Excel. Se sposti il lavoro, sposta insieme lo schema e la cartella `TOOLKIT_DATA`. Lo schema si apre anche senza la cartella, ma senza originale, tabella PLC e ordine delle morsettiere.

**Più schemi nella stessa cartella** usano la stessa `TOOLKIT_DATA`: ogni file comincia con il nome del suo schema.

**Lavori iniziati con una versione precedente alla 2.2.0.** Avevano tutti i file accanto allo schema e una copia `<nome>_controllo.qet`. Quando ne apri uno, il programma chiede se metterlo in ordine:

- **Metti in ordine**: la versione su cui stai lavorando prende il nome normale, il resto va in `TOOLKIT_DATA`. Non si cancella niente.
- **Lascia così**: continua a funzionare come prima. Puoi cambiare idea con il pulsante **Metti in ordine** in alto.

**Passare da QElectroTech al Toolkit e viceversa.** Puoi ritoccare lo schema a mano in QElectroTech: i ritocchi restano. Ricorda solo due cose:

- prima di modificare dal Toolkit, **salva e chiudi** lo schema in QElectroTech;
- dopo aver salvato in QElectroTech, **ricarica la pagina** del Toolkit.

**Le posizioni** sono scritte come pagina-riga-colonna, come nei rimandi di QElectroTech: `2-F7` è pagina 2, riga F, colonna 7.

---

## 5. Nuovo progetto

![Nuovo progetto](immagini/guida/nuovo.png)

Compili i dati una volta sola. Finiscono nella copertina, nel cartiglio di tutte le pagine (anche di quelle che aggiungerai) e nelle proprietà del progetto.

- I campi vuoti restano con un trattino e si completano dopo.
- Il **cartiglio** si sceglie tra quelli installati con QElectroTech e i tuoi, con l'anteprima. Per averne uno tuo sempre nell'elenco, metti il file `.titleblock` in `personale/cartigli/`.
- In un cartiglio tuo puoi usare `%{cliente}`, `%{commessa}`, `%{quadro}` e gli altri campi del modulo.
- Potenza installata e corrente nominale puoi lasciarle vuote: a schema finito le propone la scheda Controllo.
- I valori già scritti quando apri il modulo si cambiano in **Gestione dati**, *Copertina*.

Se il file esiste già non viene sovrascritto: il nuovo prende `_2`, `_3` e così via.

---

## 6. Scheda PLC

Compili una tabella di ingressi e uscite, e il programma disegna le pagine.

![Scheda PLC](immagini/guida/plc.png)

### In breve

1. Scrivi il codice o la descrizione del modulo e premi **+ Aggiungi modulo**. Sigla, indirizzi e pin si compilano da soli.
2. Compila i canali, qui o in Excel. Quelli lasciati vuoti diventano RISERVA.
3. Scegli la versione di QElectroTech e premi **Inserisci nello schema**. La prima volta le pagine vanno in fondo allo schema, poi restano dove le metti.

**Crea file a parte** scrive invece `<nome>_plc.qet` con le sole pagine PLC.

### I moduli conosciuti

- **Siemens**: S7-1200, S7-1500, ET 200SP, bus adapter, TM Count.
- **Omron**: CP1E, CP1L, CP1W, CP2E, CJ1, CJ2, NJ, NX, NX1P2, NX102.
- **Wago**: 750-430 e 750-530.

Comprendono digitali, analogici, temperatura, sicurezza, CPU con porte di rete e alimentatori. Un modulo che manca si aggiunge in **Gestione dati**, *Moduli PLC*, copiando i pin dal manuale. La colonna *Fonte pin* dice da dove arrivano i pin e quali verificare: leggila prima di cablare.

Per CP1L e CP2E scegli il codice completo dell'etichetta (es. `CP2E-N40DR-A`), perché i pin cambiano con l'alimentazione e il tipo di uscita.

**★ Preferiti** apre l'elenco dei moduli che usi di più. La stella li porta in cima alla ricerca.

### Le colonne

| Colonna | Cosa scrivere |
|---|---|
| **Disegna** | Senza la spunta il canale non viene disegnato, ma resta nel riepilogo |
| **Descrizione** | La funzione, es. PULSANTE START. Vuota = RISERVA |
| **Componente** | La sigla di ciò che è collegato, es. SB1. Se c'è, viene disegnato con il ritorno al comune. Con `RELAY` puoi lasciarla vuota |
| **Terminazione** | Dove finisce il filo: il nome di una morsettiera, `RIMANDO` o `RELAY`. Parte già compilata con `X` su tutti i canali digitali |
| **Comune** | Solo se il potenziale è diverso da quello solito, es. `+2` |

Invio passa alla riga sotto, Maiusc+Invio a quella sopra. Puoi incollare un blocco di celle copiato da Excel. Per analogiche, porte di rete ed encoder si compila solo la descrizione.

### Come viene disegnato un canale digitale

| Terminazione | Componente | Risultato |
|---|---|---|
| nome, es. `X` o `XA30` | compilato | Filo, morsetto, componente, morsetto e ritorno al comune |
| nome, es. `X` o `XA30` | vuoto | Filo numerato fino al morsetto, libero dall'altra parte: pronto per il bordo macchina o per le riserve |
| `RIMANDO` | non importa | Filo con la freccia di rimando: il componente è disegnato in un'altra pagina |
| `RELAY` (solo uscite) | vuoto o compilato | Filo diretto alla bobina di un relè di interfaccia, con ritorno al comune. La sigla è `KA` + numero dell'uscita, es. `KA4.0` per Q4.0, se non ne scrivi un'altra |
| vuota | compilato | Filo diretto al componente, senza morsetti (interno quadro) |
| vuota | vuoto | Solo il canale, senza filo |

![Pagina di ingressi digitali](immagini/guida/qet_ingressi.png)

Il numero del filo è l'indirizzo del canale. Con `RIMANDO` la freccia si collega da sola se nello schema c'è una sola freccia libera con quel numero di filo e nel verso giusto; altrimenti la colleghi in QElectroTech. 

La bobina di `RELAY` è un simbolo normale di QElectroTech: ci colleghi i contatti come sempre. Quando rifai le pagine PLC i contatti restano collegati, purché la sigla del relè non cambi. Per un **ingresso** comandato dal contatto di un relè lascia vuota la terminazione e scrivi la sigla del relè in *Componente*.

**Compila le terminazioni vuote** scrive il nome di partenza nei canali digitali che non hanno né terminazione né componente: serve per le tabelle fatte con le versioni precedenti.

### Le alimentazioni

- Ogni pagina con ingressi o uscite digitali ha sempre la linea del positivo e quella del negativo: **in alto negli ingressi, in basso nelle uscite**, sempre alla stessa altezza. Gli altri potenziali hanno anche loro un'altezza fissa.
- Negli ingressi il filo scende dalla linea al componente ed entra nel canale da sopra. Se il canale ha un morsetto, ce n'è uno anche tra la linea e il componente.
- Le **alimentazioni** del modulo (L+, M, 24V, PE...) e i **comuni** dei canali (1M, 1L, COM...) stanno a sinistra, prima dei canali. Se accanto a 8 canali non c'è posto, vanno in una pagina loro, prima dei canali. In **Gestione dati**, *Moduli PLC*, sono due colonne separate.
- Le linee sono collegate da una pagina PLC alla successiva con le frecce di rimando. La prima freccia si collega da sola se nello schema c'è una sola freccia libera con lo stesso numero di filo; altrimenti la colleghi in QElectroTech.
- L'ultima freccia resta libera: collegala se la linea prosegue, altrimenti cancellala. Finché è libera, la scheda Controllo la segnala.
- Se un canale va su un altro potenziale, scrivilo nella colonna **Comune**: la linea compare da sola.

### Basette ET 200SP

Accanto alla sigla scegli la basetta. La **chiara** (`…0DA0`) porta l'alimentazione e ha i pin L+ e M disegnati. La **scura** (`…0BA0`) prende l'alimentazione da quella alla sua sinistra, quindi L+ e M partono senza spunta. Il primo modulo nasce con la chiara, gli altri con la scura: metti una chiara dove inizia un nuovo gruppo di alimentazione.

Alcuni moduli ET200SP hanno anche pin che danno il +24 V ai sensori, o lo 0 V ai carichi (per esempio i pin 9-16 di `6ES7131-6BF01-0BA0`). Sono tra i **comuni** e partono senza spunta: se li usi, spunta quelli che servono. Il +24 V che esce dal modulo ha un filo suo, per esempio `+24V-A7.1`: scrivilo in *Comune* nei canali che lo usano.

La basetta entra nella distinta come articolo ausiliario del modulo.

### Le pagine che ottieni

- **Elenco codici PLC**: sigla, codice e descrizione di tutti i moduli, con la basetta rientrata sotto il suo modulo.
- **Riepilogo PLC**: tutti i canali di ogni modulo, con la pagina in cui si trovano.
- **Pagine dei moduli**: fino a 8 canali per pagina, senza dividere quelli dello stesso byte (es. I1.0 - I1.7). Ingressi e uscite sono sempre su pagine diverse.

![Elenco codici PLC](immagini/guida/qet_elenco_codici.png)

![Riepilogo PLC](immagini/guida/qet_riepilogo.png)

### Compilare in Excel

1. Aggiungi i moduli e premi **Esporta in Excel**: si apre una tabella con una riga per canale.
2. Compila le colonne con il titolo **blu**. Le grigie sono in sola lettura. Puoi filtrare, ordinare e riempire a blocchi.
   - **Indirizzo** si cambia solo sul primo canale di ogni gruppo, la casella bianca: scrivi per esempio `64.00` e all'importazione gli altri canali seguono da soli.
3. Salva in `.xlsx` e premi **Importa da Excel**: vedi l'elenco di cosa cambia.
4. Premi **Inserisci nello schema**.

Va bene anche LibreOffice. Se poi aggiungi moduli o cambi sigle, esporta di nuovo.

### Rifare le pagine

Cambia la tabella e premi di nuovo **Inserisci nello schema**: le pagine PLC vengono sostituite, senza doppioni.

Le pagine fatte con la versione 2.6.0 o precedente, che avevano gli ingressi con il filo sotto, tengono il loro disegno: seguono la tabella solo i testi. Per averle con la disposizione nuova cancellale in QElectroTech e inserisci di nuovo.

**Moduli già disegnati a mano.** Se gli indirizzi di un modulo sono già in una pagina disegnata da te, il programma si ferma prima di scrivere e ti mostra moduli e pagine. Puoi inserirli lo stesso, saltarli o annullare. Le tue pagine non cambiano: se inserisci i moduli, sposta nelle pagine nuove quello che ti serve e poi cancella le vecchie in QElectroTech.

Le pagine PLC hanno sempre lo stesso ordine: elenco codici, riepilogo, poi i moduli come nella tabella.

**Le pagine ritoccate a mano restano tue.** Se in una pagina hai aggiunto, cancellato o spostato un simbolo, tirato un filo o riscritto un testo, il disegno non viene toccato. Seguono la tabella solo i testi: indirizzi, pin, numeri dei fili, descrizioni, sigle dei componenti e nomi delle morsettiere. Puoi quindi spostare un modulo da `0.00` a `64.00` senza rifare niente.

- Una descrizione riscritta a mano nella pagina resta, finché non la cambi nella tabella.
- Quello che cambierebbe il disegno, per esempio da morsetto a `RELAY`, lo trovi in un avviso con canale e pagina: lo sistemi tu in QElectroTech.
- Se i numeri dei fili sono cambiati, inserisci di nuovo le morsettiere.

> **Attenzione.** Non contano come ritocco un testo solo spostato, un filo a cui hai cambiato solo il percorso, il colore o la sezione: la pagina viene rifatta. Nelle pagine inserite con la versione 2.0.1 o precedenti contano solo i simboli e i disegni aggiunti.

---

## 7. Scheda Morsettiere

Legge i morsetti dello schema, ti fa scegliere l'ordine e disegna la morsettiera.

![Scheda Morsettiere](immagini/guida/morsettiere.png)

1. Scegli la morsettiera.
2. Mettila in ordine: con **Ordina** (per numero di filo, per pagina, per posizione e utenza) oppure trascinando le righe.
3. Controlla con **Vedi disegno** e premi **Inserisci ... nello schema**, oppure **Inserisci tutte le morsettiere**.

![Morsettiera disegnata](immagini/guida/qet_morsettiera.png)

**Cosa puoi fare ancora**

- **Morsetti singoli o doppi** (due piani): il pulsante a destra della riga, o *Tipo di morsetti* per tutti.
- **Spostare un filo**: trascina la sua etichetta (es. `20-D2`) su un altro morsetto o sul nome di un'altra morsettiera. Nello schema cambia il nome del morsetto.
- **Aggiungere scorte**, singole o doppie.
- **Riferimento di pagina**: mostra o nasconde la pagina accanto a ogni componente.
- **Scaricare** il disegno in SVG, l'elenco in CSV, o stampare.

**Cosa va sopra e cosa sotto.** Con **Tieni sopra la posizione** scegli quale posizione sta sopra, di solito il quadro; tutto il resto va sotto. Il programma guarda il campo *Posizione* dei componenti, che puoi compilare su molti insieme dalla scheda Parametri. Con *automatica* decide da solo, usando la posizione della morsettiera o la voce `posizioni_quadro` in Dati, Impostazioni.

L'ordine scelto resta salvato. Una pagina `MORSETTIERA X1 - GENERATA` viene rifatta da capo quando la inserisci di nuovo: per tenere i ritocchi a mano, cambiale titolo in QElectroTech. Le morsettiere disegnate da te non vengono toccate.

---

## 8. Scheda Parametri

Due modi per cambiare i dati dello schema senza aprire un componente alla volta. Simboli, morsetti e percorso dei fili restano dove sono.

![Scheda Parametri](immagini/guida/parametri.png)

### Lo stesso valore su molti elementi

Scegli **Cosa**, **Parametro** e **Nuovo valore**. Sotto compare l'elenco di cosa cambia; se va bene, premi **Applica**. Con **+ Altra modifica** ne fai più di una insieme.

| Cosa | Parametri |
|---|---|
| **Fili** | Sezione, colore del filo, funzione, tensione / protocollo, cavo; colore e dimensione del tratto; dimensione, colore e visibilità del numero |
| **Dati dei componenti** | Numero dell'articolo, descrizione, costruttore, fornitore, quantità, commento, funzione, installazione, posizione |
| **Cartiglio delle pagine** | Titolo, autore, data, installazione, posizione, revisione, file |
| **Testi** (sigle, morsetti, indirizzi PLC, taglie, rimandi, testi liberi...) | Dimensione, carattere, spostamento |

**Come si scrivono i valori**

| Scrivi | Significa |
|---|---|
| `6` | Dimensione 6 per tutti |
| `+1`, `-1`, `+20%`, `-10%` | Più grande o più piccolo di adesso |
| `vuoto` | Cancella il valore |

**Solo su alcuni** restringe la modifica: pagine `3, 5-8`, sigle `KM, FU3`, numeri di filo `L1, 24*` (l'asterisco vale "tutto quello che segue"), oppure il valore attuale. Scrivendo `vuoto` in *Dove adesso è* riempi solo gli elementi non compilati.

Esempi: sezione 1,5 a tutti i fili `24*`; posizione `+Q1` a tutti i `KM`; la nuova data su tutte le pagine.

### Numeri dei fili

Un positivo che tocca molti simboli mostra lo stesso numero su ogni tratto, spesso lontano dal suo filo. Premi **Controlla i numeri**, guarda l'elenco pagina per pagina e premi **Metti in ordine**. In un colpo solo il Toolkit:

- nasconde i numeri doppi;
- rimette visibili quelli che mancano, per esempio perché hai cancellato il filo che mostrava il numero;
- scrive i numeri accanto al loro filo, vicino al morsetto o alla freccia, senza sovrapporli.

Puoi limitarlo ad alcune pagine o ad alcuni numeri. Fili e simboli non cambiano, e il numero resta sul filo anche quando la scritta è nascosta. Rimane visibile:

- accanto a ogni freccia di rimando;
- sui due lati di un morsetto; se il numero cambia tra ingresso e uscita restano tutti;
- nelle file di morsetti ponticellati con lo stesso numero, su ogni morsetto dal lato libero e una volta sola sul lato in comune;
- negli altri casi una volta sola, sul filo più lungo.

Un filo ha un numero solo: se va da una freccia a un morsetto, il numero sta vicino alla freccia quando il morsetto mostra lo stesso numero sull'altro lato.

**Da che parte del filo.** Con *Fili verticali* (a sinistra, a destra) e *Fili orizzontali* (sopra, sotto) scegli il lato. All'apertura c'è quello impostato nel progetto di QElectroTech. Se lo cambi vale anche per i fili che disegnerai dopo; con *Pagine* vuoto cambia anche nel progetto. Se dall'altra parte c'è una sigla, una scritta o un altro filo, il numero resta dov'è.

**Le tue scelte restano.** Un numero già accanto al suo filo non si muove. Per rimostrare un numero nascosto, in QElectroTech fai doppio clic sul filo e spunta *Testo visibile*, dopo aver tolto la spunta che applica le proprietà a tutto il potenziale: il Toolkit lo ricorda e non lo nasconde più. Se nascondi tu un numero che il Toolkit ha rimesso, resta nascosto.

Nelle pagine PLC create dal programma, se non le hai ritoccate a mano, i numeri non vengono spostati: sono già in ordine.

### Ogni elemento per conto suo, in Excel

1. **Esporta in Excel** crea una tabella con i fogli Componenti, Fili, Pagine e Testi, una riga per elemento.
2. Cambia le colonne con il titolo **blu** e salva. Una cella svuotata cancella il valore. Non toccare le colonne grigie e l'ID.
3. **Importa da Excel** mostra l'elenco delle modifiche. Se un valore è sbagliato ti dice foglio, riga e colonna, e non scrive niente.
4. Premi **Applica allo schema**.

Puoi ordinare e filtrare le righe, purché intere. Conta solo quello che hai cambiato tu: una tabella vecchia non annulla le modifiche fatte altrove. I contatti non ci sono, perché prendono i dati dalla bobina.

---

## 9. Catalogo e scheda Distinta

### Il catalogo

L'archivio dei materiali che usi. Si apre dalla pagina di avvio o dalla scheda Distinta. All'inizio vedi un piccolo esempio; il tuo nasce quando salvi.

![Catalogo](immagini/guida/catalogo.png)

- **Cerca** in tutti i campi: con più parole trova gli articoli che le contengono tutte.
- **Modifica** direttamente nelle celle; **+ Nuovo articolo**, **Duplica** ed **Elimina** per le righe.
- **Più articoli insieme**: spunta le caselle a sinistra (con Maiusc prendi una fila, la casella in alto prende tutti quelli trovati). In basso scegli cosa fare: eliminarli, metterli o toglierli dai preferiti, scrivere lo stesso valore in una colonna. La selezione resta anche se cambi ricerca.
- **★** mette un articolo nei **preferiti**: vengono sempre per primi. La lista è una sola e vale anche nelle schede Distinta e PLC.
- **Marche...** unisce le marche scritte in modi diversi.
- **Esporta in Excel / Importa da Excel** per i lavori lunghi. Nelle righe nuove lascia vuoto l'ID.
- **Numero d'ordine**: il numero del costruttore. Il codice può avere davanti un prefisso, come nel catalogo della comunità di QElectroTech (`SIE.3RV2011-1AA10`): qui si scrive senza (`3RV2011-1AA10`). Il programma riconosce l'articolo in tutti e due i modi. Cerca e scrivi pure i codici senza prefisso: nello schema finisce quello completo del catalogo, così la distinta ha un codice solo.
- **Tensione nominale, Corrente nominale, Tensione bobina, Potenza**: con gli stessi nomi del catalogo della comunità.
- **Montaggio**: carpenteria, piastra/guida DIN, porta, campo o accessorio.
- **Larghezza, Altezza, Profondità**: in mm. Puoi scriverle tutte e tre in una casella, es. `600,2000,400`: si dividono da sole.
- **Asse DIN**: mm dal bordo alto dell'apparecchio al centro della guida. Vuoto = a metà altezza.
- **Articolo principale**: si scrive sull'accessorio. Un codice, oppure una famiglia con l'asterisco (`3RV2*`); più di uno si separano con la virgola. In basso vedi subito a quali articoli corrisponde. Se invece selezioni un articolo principale, in basso vedi i suoi accessori e puoi aggiungerne.
- **Obbligatorio**: l'accessorio serve sempre, come lo zoccolo di un relè.
- Il file `personale/catalogo.csv` ha il formato dell'elenco materiali di QElectroTech: sceglilo nelle impostazioni di QElectroTech e trovi gli stessi articoli mentre disegni. Non modificarlo nei due programmi insieme.
- I codici doppi sono in rosso. Prima di ogni salvataggio viene tenuta la versione precedente.

### La distinta

![Scheda Distinta](immagini/guida/distinta.png)

1. Cerca un articolo nel catalogo, a sinistra.
2. Trascinalo sul componente, oppure cliccalo e premi "Metti qui".
3. Premi **Applica**: i dati finiscono nello schema.
4. In QElectroTech crea la tabella dal menu *Progetto*, *Aggiungi una nomenclatura*.

Con *Solo quelli senza codice* vedi cosa manca. **Aggiungi al catalogo i codici compilati** salva quelli nuovi. **Scarica distinta raggruppata CSV** somma i pezzi uguali e conta anche gli articoli ausiliari, come le basette PLC.

Se nel catalogo compili la colonna **Simbolo** (es. `salvamotore`), il programma avvisa quando metti quel codice su un simbolo che non c'entra.

---

## 10. Scheda Motori e carichi

Qui si guarda soltanto: tutto è letto dallo schema.

![Scheda Motori e carichi](immagini/guida/motori.png)

- **Catena dei motori**: per ogni motore protezione, comando, inverter, morsetti e cavo. L'ultima colonna dice cosa manca.
- **Carico sulle fasi**: corrente per fase, squilibrio e taglia minima del generale con la riserva.

La potenza viene letta dalle scritte con i kW accanto ai motori. I carichi senza potenza scritta non sono compresi e vengono elencati. Tensioni, cos φ e riserva si cambiano in Dati, Impostazioni.

---

## 11. Scheda Controllo

![Scheda Controllo](immagini/guida/controllo.png)

In alto ci sono le **correzioni pronte**, sotto tutte le **segnalazioni**, divise in errori, da verificare e informazioni.

1. Guarda la colonna *Diventa* e, se serve, cambia il testo.
2. Spunta le correzioni giuste e premi **Applica**.
3. Il resto si corregge in QElectroTech, usando la posizione indicata.

**Cosa controlla**

| Argomento | Esempi |
|---|---|
| Sigle | Usate due volte o mancanti |
| Rimandi | Frecce, contatti e bobine non collegati |
| Fili e morsetti | Fili senza numero o con numeri diversi sullo stesso collegamento, morsetti senza filo |
| Morsettiere | Differenze tra lo schema e il disegno della morsettiera |
| PLC | Indirizzi usati due volte, ingressi e uscite scambiati |
| Fusibili e termiche | Confronto con fili, carico e tabelle |
| Motori e inverter | Protezione, comando o cavo mancanti, fasi squilibrate, inverter troppo piccoli o troppo grandi |
| Contattori | Interblocchi, troppi contatti ausiliari |
| Distinta | Codici, marche e quantità mancanti o in contrasto |
| Testi | Ortografia, unità, termini diversi per la stessa cosa |
| Pagine e cartiglio | Pagine vuote, titoli, simboli sovrapposti, campi non compilati |

- **Rimandi di pagina**: le frecce libere con lo stesso numero di filo vengono accoppiate dalla prima all'ultima pagina. Spunta le coppie giuste, o usa *Seleziona o deseleziona tutte*, e premi **Applica**. I collegamenti già fatti non cambiano. Se le frecce in partenza e in arrivo non sono in numero uguale, la riga te lo dice: controlla la coppia. Le frecce senza numero di filo si collegano in QElectroTech.
- Se una parola è giusta ma viene segnalata, premi **È giusta**: non verrà più segnalata.
- Un controllo che non ti serve si spegne in **Dati**, *Controlli attivi*. Lì si accendono anche quelli spenti in partenza: selettività, contatto ausiliario dei salvamotori, fusibile sul neutro, positivi diversi nella stessa pulsantiera.

> I confronti su fusibili, termiche e correnti sono **indicativi**. Non verificano cortocircuito, spunto e selettività completa, e non sostituiscono il dimensionamento, i manuali e le norme.

---

## 12. Scheda Confronto

Mostra cosa è cambiato tra due revisioni: componenti, fili, morsetti, canali PLC, testi e cartiglio. Non modifica nessuno dei due schemi.

![Scheda Confronto](immagini/guida/confronto.png)

- **Scegli l'altra revisione** e indica l'altro file `.qet`. Se è quella più nuova, togli la spunta *L'altra revisione è la più vecchia*.
- **Confronta con l'originale** mostra tutto quello che hai cambiato.
- **Esporta in Excel** crea l'elenco con una colonna *Fatto*, da spuntare in officina. **Stampa** lo manda in stampa.

---

## 13. Scheda Dati: adattarlo al tuo modo di lavorare

Le tabelle e le regole del programma si cambiano in due posti:

- **Gestione dati**, dalla pagina di avvio: ci sono tutte le tabelle, senza aprire uno schema.
- La scheda **Dati** di uno schema aperto: ci sono quelle che servono al controllo. **Tutte le tabelle** apre la pagina completa.

Quando salvi una tabella, lo schema aperto viene ricontrollato con i valori nuovi.

![Scheda Dati](immagini/guida/dati.png)

| Tabella | A cosa serve |
|---|---|
| Termiche e salvamotori | Il campo di taratura per ogni potenza di motore |
| Fusibili | Il fusibile per inverter, alimentatori e altri apparecchi |
| Portata dei fili | Gli ampere per ogni sezione |
| Impostazioni | Tensioni, cos φ, riserva, potenziali, valori di partenza del PLC, posizioni del quadro |
| Controlli attivi | Accende e spegne ogni controllo |
| Parole | Parole giuste, termini preferiti, frasi da correggere, marche |
| Pagine | Pagine escluse dai controlli, campi richiesti in copertina |
| Sigle standard | Le regole del tuo standard per le sigle |
| Moduli PLC | Pin, alimentazioni e comuni dei moduli |
| Indirizzi PLC | Il tuo modo di numerare ingressi e uscite, se è diverso da quello solito. Parte vuota |
| Copertina | I valori già scritti quando crei un progetto nuovo |
| Parole personali | Le parole accettate con "È giusta" nella scheda Controllo |

Moduli PLC, Indirizzi PLC e Copertina sono solo in Gestione dati.

**Come si usa**

- Clic su una casella e scrivi. Doppio clic o Invio per correggere, Canc per svuotare, Ctrl+Z per annullare.
- Ctrl+C e Ctrl+V copiano e incollano anche più caselle insieme, da e verso Excel. Per sceglierle trascina, oppure usa Maiusc e le frecce.
- Clic sul titolo di una colonna per ordinare; nella casella sotto il titolo scrivi per filtrare.
- Finché ci sono modifiche non salvate, accanto al nome della tabella c'è un asterisco e le caselle cambiate sono colorate. Puoi aprire altre tabelle e tornare: le modifiche restano in sospeso finché non salvi o annulli.
- Una casella sbagliata diventa rossa, con il motivo. Finché c'è un errore non si salva.
- In Moduli PLC, **Scheda** mostra il modulo con canali, alimentazioni e comuni, un pin per riga.
- **Confronta con un CSV** mostra le differenze tra la tabella aperta e un file scelto da te. Spunti solo le righe che vuoi prendere; il resto della tabella non cambia.
- A ogni salvataggio la versione di prima resta da parte, le ultime 20 per tabella: si riprende da **Versioni precedenti**.

Le modifiche vanno nella cartella `personale/` e valgono per tutti gli schemi. I valori di partenza, in `dati/`, non cambiano: **Torna ai valori di partenza** li rimette. Se hai cambiato una tabella, le righe nuove di una versione successiva del programma si aggiungono alle tue. I valori scritti da te e le righe che hai tolto restano come li hai lasciati.

**Le impostazioni da guardare per prime**

| Voce | Cosa decide |
|---|---|
| `plc_positivo`, `plc_negativo` | I numeri di filo dell'alimentazione nelle pagine PLC (in partenza `+24V` e `0V`) |
| `plc_comune_ingressi`, `plc_comune_uscite` | Il comune degli ingressi e delle uscite |
| `plc_terminazione_ingressi`, `plc_terminazione_uscite` | La terminazione già scritta sui canali (in partenza `X`) |
| `posizioni_quadro` | Quali posizioni sono dentro il quadro |
| `tensione_trifase`, `tensione_monofase`, `cos_fi` | I calcoli delle correnti |
| `riserva_generale_percento` | La riserva per la taglia del generale |

I valori di partenza sono indicativi: verificali prima di usarli.

---

## 14. Un lavoro completo, passo per passo

1. **Nuovo progetto**: compila la copertina e crea il file.
2. In **QElectroTech** disegna potenza e comandi. Scrivi i kW accanto ai motori, salva e chiudi.
3. Apri lo schema nel Toolkit, scheda **PLC**: aggiungi i moduli, compila i canali in Excel, importa e inserisci le pagine.
4. **Chiudi e apri in QET**: collega le frecce delle alimentazioni e finisci i collegamenti a bordo macchina. Salva e chiudi.
5. Riapri nel Toolkit, scheda **Parametri**: posizione dei componenti, sezione e colore dei fili.
6. **Morsettiere**: ordina e inseriscile tutte.
7. **Distinta**: assegna i codici.
8. **Motori e carichi**: controlla che non manchi niente.
9. **Controllo**: applica le correzioni e sistema il resto in QElectroTech, finché non restano errori.
10. Alla revisione dopo, **Confronto** ti dà l'elenco di cosa è cambiato.

---

## 15. Problemi frequenti

| Problema | Cosa fare |
|---|---|
| Windows dice "Python non trovato" | Installa Python 3 da python.org e riprova |
| La pagina non risponde più | Il programma si ferma pochi minuti dopo che chiudi la pagina: riavvialo |
| Ho modificato in QElectroTech e il Toolkit non lo vede | Salva in QElectroTech e ricarica la pagina |
| Le modifiche del Toolkit sono sparite | Lo schema era aperto in QElectroTech e l'hai salvato sopra. Chiudilo sempre prima di modificare dal Toolkit |
| L'importazione da Excel non trova modifiche | Salva la tabella in Excel, in formato `.xlsx`, poi importa |
| L'importazione da Excel si ferma | Le righe sono state ordinate senza tutte le colonne: usa "Espandi selezione", oppure esporta di nuovo |
| "Freccia di rimando pagina non collegata" nelle pagine PLC | È l'inizio o la fine di una linea di alimentazione, oppure un canale con RIMANDO: collegala in QElectroTech, o cancellala se non serve |
| Un modulo PLC non viene rifatto | Una sua pagina è ritoccata a mano, o fatta con la versione 2.6.0 o precedente: cambiano solo i testi. Per averla nuova, cancellala nello schema e inserisci di nuovo |
| Alcuni moduli PLC mancano nello schema | Erano già disegnati in pagine fatte a mano e li hai saltati. Premi di nuovo **Inserisci nello schema** e scegli **Inseriscili lo stesso** |
| Il codice del modulo non è conosciuto | Aggiungilo in Gestione dati, Moduli PLC, con i pin presi dal manuale |

Per segnalare un errore apri una *issue* su [GitHub](https://github.com/orlandil/QET-Toolkit/issues), con uno schema inventato e senza dati di clienti.

---

## 16. File creati e riga di comando

Accanto allo schema c'è solo la cartella `TOOLKIT_DATA`:

| Cartella | Cosa contiene |
|---|---|
| `ORIGINALE` | `<nome>_ORIGINALE.qet`: lo schema com'era prima della prima modifica |
| `BACKUP` | `<nome>_PRECEDENTE.qet`, per *Annulla ultima modifica*, e le tabelle precedenti |
| `PLC` | La tabella PLC, `<nome>_tabella_io.csv`, e `<nome>_plc.qet` con le sole pagine PLC, se usi *Crea file a parte* |
| `EXCEL` | Le tabelle Excel di PLC, parametri e confronto |
| `RAPPORTI` | `<nome>_rapporto.html`: il rapporto del controllo |
| `DATI_INTERNI` | Quello che il programma deve ricordare, come l'ordine delle morsettiere. Non modificarlo |

Da consegnare è solo lo schema. Tieni la cartella finché ci lavori.

La cartella `<nome>-backups` è di QElectroTech 0.200, non del Toolkit.

```
python3 controlla_qet.py                        pagina di avvio
python3 controlla_qet.py schema.qet             apre uno schema
python3 controlla_qet.py schema.qet --rapporto  solo il rapporto nel browser, senza modifiche
python3 controlla_qet.py schema.qet --stampa    elenco delle segnalazioni nel terminale
python3 controlla_qet.py --help                 tutte le opzioni
```

Il codice di QET Toolkit è stato scritto con l'aiuto di Claude (Anthropic).
