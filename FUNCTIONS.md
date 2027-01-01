# Functions of QET Toolkit

For anyone who wants to help: what the program does, which file does it, and where help is useful. The [guide](GUIDE.md) explains how to use each function.

The program is written in Python 3.8 or later, standard library only, and works in the browser. It reads and writes `.qet` files directly, without QElectroTech.

## What it does

| Function | What it does | File |
|---|---|---|
| PLC folios | Draws the complete folios from a table of inputs and outputs: supplies, commons, terminals, components, folio reports, relay coils, wire numbers, part number list, summary | `genera_plc.py` |
| PLC folios, updated | The folios are redone when the table changes. If you edited a folio by hand, its drawing stays and only the texts follow the table | `pagine_plc.py` |
| PLC modules | Pins, supplies and commons of Siemens, Omron and Wago modules, each with the manual they come from | `dati/moduli_plc.csv` |
| Terminal strips | Reads the terminals of the project, lets you sort them and draws the strip | `controlla_qet.py` |
| Bulk changes | Same value on many wires, components, title blocks or texts, with a list of the changes before applying them | `blocco.py` |
| Wire numbers | Hides the repeated ones, shows the missing ones and writes them beside their wire | `numeri_fili.py` |
| Excel | Exports components, wires, folios and texts, then imports only what you changed | `tabella_excel.py` |
| Materials catalogue | Articles, accessories, sizes and favourites, in the same format as the QElectroTech materials list | `catalogo.py` |
| QElectroTech updates | Installs and updates the official version and the beta, keeps the old ones, chooses which one opens `.qet` files. The only part that uses the internet | `aggiornamenti.py` |
| Bill of materials | Puts the articles of the catalogue on the components | `controlla_qet.py` |
| Motors and loads | Protection, control, inverter, terminals and cable of each motor; load on each phase | `controlla_qet.py` |
| Check | Labels, references, wires, terminals, PLC addresses, fuses and overload relays, inverters, part numbers, spelling, title blocks. Many findings come with a correction to apply | `controlla_qet.py` |
| Compare | Differences between two revisions of a project | `confronto.py` |
| New project | Project with cover, title block and properties already filled in | `nuovo_progetto.py` |
| Manage data | All the tables and rules, edited like a spreadsheet | `controlla_qet.py` |
| Languages | Italian and English. A new language is one CSV file | `lingua.py`, `lingue/` |

## Functions proposed to QElectroTech

| Function | State |
|---|---|
| Title block fields and empty folios in the Check panel | In the development version ([#2333](https://github.com/qelectrotech/qelectrotech-source-mirror/pull/2333)) |
| Open folio reports linked by wire number | In the development version ([#2352](https://github.com/qelectrotech/qelectrotech-source-mirror/pull/2352)) |
| All the findings of a check corrected in one step | Under review ([#2353](https://github.com/qelectrotech/qelectrotech-source-mirror/pull/2353)) |

The others are discussed in [#2310](https://github.com/qelectrotech/qelectrotech-source-mirror/discussions/2310). The one that matters most is drawing the complete PLC folios from a table.

## Where help is useful

**Without programming**

- Try it on your own projects and [report](https://github.com/orlandil/QET-Toolkit/issues) what does not work or is missing.
- Try it on Windows.
- Add the PLC modules you use, in Manage data, with pins copied from the manual, and send the rows in an issue.
- Check the pins marked `VERIF` in the *Fonte pin* column of `dati/moduli_plc.csv`.
- Read the English texts, or translate the program into your language: copy `lingue/en.csv`.

**Python**

- Bugs and improvements, as pull requests. The tests are in `test/test_base.py` and run with `python3 test/test_base.py`.

**C++ and Qt**

The aim is to bring these functions into QElectroTech itself, in C++, one small pull request at a time. There is no plan for a separate C++ version of the toolkit: the Python program is the working model, where each function can be tried before it is rewritten.

- The folder [cpp](cpp/) has the starting points: what the function does, the rules in C++ with their test, and where it would go in QElectroTech. The first one is [wire numbers](cpp/wire-numbers/).
- The function that matters most is drawing the PLC folios from a table. The [plan in small steps](https://github.com/qelectrotech/qelectrotech-source-mirror/discussions/2310#discussioncomment-20911953) is under discussion.
- If you know the QElectroTech code, advice on where to start is welcome too.
