<img src="immagini/icona.svg" width="96" alt="">

# QET Toolkit

*Tools for QElectroTech. Unofficial project, not affiliated with the QElectroTech team.*  
Strumenti per QElectroTech. Progetto non ufficiale. Prima si chiamava ControllaQET.

Strumenti per gli schemi [QElectroTech](https://qelectrotech.org) (`.qet`): pagine PLC, morsettiere, parametri anche con Excel, distinta, motori e carichi, controllo e correzione. Funziona su Linux e Windows, in locale, senza connessione. Serve solo Python 3.8 o successivo.

*Local tools for QElectroTech projects: PLC pages from an I/O table, terminal strips, bulk editing (also through Excel), BOM data, motors and loads, checks and fixes. The interface is in Italian for now.*

> **In sviluppo.** I controlli sono indicativi e non sostituiscono il progettista, i manuali e le norme. Progetto indipendente, non fa parte di QElectroTech.

## Progetto aperto, cerca chi lo segua

Chi lo ha creato non ha tempo di gestirlo da solo. Correzioni e miglioramenti sono benvenuti con una *pull request*; per un errore basta una *issue*. Se vuoi occuparti del progetto con continuità, scrivilo in una *issue*: si può diventare collaboratori.

*This project is open and looking for maintainers. The author does not have time to manage it alone. Pull requests and issues are welcome, in English or Italian. If you would like to help maintain it, open an issue.*

Prima di proporre una modifica lancia le prove: `python3 -m unittest discover -s test`. Per i pin dei moduli PLC indica manuale e pagina.

## Cosa fa

- Sigle, rimandi, fili, morsettiere e indirizzi PLC.
- Fusibili e termiche rispetto a fili, carico e tabelle.
- Catena dei motori e carico sulle fasi.
- Ordine e disegno delle morsettiere, singole e doppie.
- Dati per la distinta, con un catalogo proprio.
- Ortografia e termini non uniformi.
- Modifica in blocco di fili, dati dei componenti, cartiglio e testi, su tutto lo schema o su una parte; oppure uno per uno, esportando una tabella Excel e rileggendola.
- Pagine PLC da una tabella I/O, compilata nella scheda PLC, con una tabella Excel o da file CSV (`genera_plc.py`): in una copia dello schema o in un file a parte.
- Nuovo progetto con la copertina compilata da un modulo (`nuovo_progetto.py`); la potenza e la corrente le completa il controllo.

Lo schema originale non viene mai modificato: le modifiche finiscono in una sola copia, `<nome>_controllo.qet`, con annullamento dell'ultima.

## Uso

```
python3 controlla_qet.py esempi/nastro_di_prova.qet
python3 genera_plc.py esempi/esempio_io.csv uscita.qet            # QET 0.200
python3 genera_plc.py esempi/esempio_io.csv uscita.qet --stabile  # QET 0.100
```

Le istruzioni complete sono in [LEGGIMI.txt](LEGGIMI.txt).

## Dati modificabili

Tabelle e regole sono file CSV nella cartella `dati/`. Si cambiano dalla scheda "Dati" della pagina: le modifiche vanno in `personale/`, che ha la precedenza e resta fuori da git.

I valori in `dati/` sono punti di partenza da verificare. Nei moduli PLC la colonna "Fonte pin" dice da dove arrivano i pin e quali sono da controllare.

## Stato delle prove

- Provato su Linux con QET 0.9, con la stabile 0.100 e con la versione di sviluppo 0.200.1.
- Non ancora provato su Windows.

## Sviluppo con IA

Il codice è stato scritto con l'aiuto di Claude (Anthropic), su indicazioni e prove di chi mantiene il progetto. Nelle segnalazioni usa schemi inventati, mai quelli di clienti.

## Licenze

- Codice e tabelle: GNU GPL versione 2 o successive ([LICENSE](LICENSE)).
- `dizionario_it_en.txt.gz`: derivato da Italian Writing Aids (GNU GPL 3, A. Pescetti e altri), SCOWL/Hunspell e pyspellchecker (MIT). Vale la GPL 3 ([testo](licenze/GPL-3.0.txt)), quindi il pacchetto completo di dizionario si distribuisce con la GPL 3. Il programma funziona anche senza.
- Frecce di rimando nelle pagine PLC: simboli della raccolta di QElectroTech ([licenza dei simboli](https://qelectrotech.org/wiki/doc/elements_license)).
- Pin dei moduli Omron NX: presi da [qet-io-builder](https://github.com/fa-yoshinobu/qet-io-builder) (MIT, [testo](licenze/qet-io-builder-MIT.txt)).
