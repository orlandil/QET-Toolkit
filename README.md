<p align="center"><img src="immagini/icona.svg" width="96" alt="QET Toolkit"></p>

# QET Toolkit

🇬🇧 English · 🇮🇹 [Italiano](README.it.md)

### 📖 [Full guide with screenshots](GUIDE.md)

Local tools for [QElectroTech](https://qelectrotech.org) projects (`.qet`): PLC pages, terminal strips, bulk editing (also through Excel), BOM data, motors and loads, checks and fixes. It runs on Linux and Windows, on your own computer. The internet is needed only to update QElectroTech from the start page. All it needs is Python 3.8 or later.

The interface is in English and Italian. It follows the language of your computer, and you can change it at the top right of the page. The guide is available in both languages. The code identifiers and the headers of the data files are in Italian; the code comments are in English. The project was previously called ControllaQET.

> **Work in progress.** The checks are indicative and do not replace the designer, the manuals or the standards. This is an independent, unofficial project, not affiliated with the QElectroTech team.

## Open project, looking for maintainers

The author does not have time to manage it alone. Fixes and improvements are welcome as pull requests; for a bug, an issue is enough. English and Italian are both fine. If you would like to look after the project over time, say so in an issue: you can become a collaborator. What the program does, file by file, and where help is useful: [list of functions](FUNCTIONS.md).

`controlla_qet.py` starts with an overview of the code and a glossary of the Italian names. Before proposing a change, run the tests: `python3 -m unittest discover -s test`. For PLC module pins, give the manual and the page.

## What it does

The page opens in your browser, with one tab per job:

| Tab | What it is for |
|---|---|
| **Motors and loads** | The chain of each motor (protection, control, inverter, terminals, cable) and the load on each phase |
| **PLC** | PLC pages from an I/O table, including CPUs, bus adapters and power supplies with their network ports and supply terminals; filled in on the page or in Excel, added to the project or written to a separate file. Each digital channel ends on a terminal, a page reference or an interface relay coil. A page lists the part numbers to order |
| **Parameters** | Bulk changes to wires, component data, title blocks and texts, on the whole project or part of it; or one by one, by exporting an Excel table and importing it back |
| **Terminal strips** | Order and drawing of terminal strips, single and double |
| **Bill of materials** | Data for the QElectroTech bill of materials, with your own catalogue |
| **Compare** | What changed between two revisions of a project: components, wires, terminals, PLC channels, texts and title block. The list can be printed or exported to Excel |
| **Check** | Labels, cross-references, wires, terminals and PLC addresses; fuses and overload relays against wires, load and tables; spelling and inconsistent terms |
| **Data** | The tables and rules used by the program, edited like a spreadsheet |

Started without a file, the program shows four buttons: open a project, create a new one with the cover page already filled in, open the materials catalogue, or manage all the data tables. A new project also gets its title block (chosen from the ones installed with QElectroTech or your own, with a preview) and its project properties filled in from the same data. The catalogue can be exported to Excel and imported back; until you have your own you see a small sample one.

Before the first change the original project is put aside in the `TOOLKIT_DATA` folder and never touched again; the last change can be undone. Tables, reports and backups are in the same folder, so next to you there is only the project, always at its latest version. "Close and open in QET" ends the program and opens it in QElectroTech.

<p align="center"><a href="https://github.com/orlandil/QET-Toolkit/blob/video/video_en.mp4"><img src="https://raw.githubusercontent.com/orlandil/QET-Toolkit/video/video_en.png" alt="Checking a diagram: the corrected values are circled" width="640"></a><br>▶ <a href="https://github.com/orlandil/QET-Toolkit/blob/video/video_en.mp4">Watch the video: 81 seconds</a></p>

## Screenshots

![Check tab: errors found and corrections ready to apply](immagini/check.png)

![Motors and loads tab: motor chain and load on the phases](immagini/motors.png)

![PLC tab: modules and inputs](immagini/plc.png)

![Terminal strips tab: order of the terminals](immagini/terminal_strips.png)

## Download

Open the [latest release](https://github.com/orlandil/QET-Toolkit/releases/latest), download **Source code (zip)** and extract it anywhere. To update, extract the new version and copy your old `personale/` folder into it.

## Features added, version by version

| Version | New features |
|---|---|
| **2.8.2** | Safety: the browser blocks any background request from the pages to addresses outside your computer, and updates are accepted only from GitHub and Flathub |
| **2.8.1** | Update QElectroTech: publication date of each version, and an **i** button with what changed |
| **2.8.0** | Update QElectroTech from the start page: official version and beta, old versions, which one opens `.qet` files |
| **2.7.2** | PLC pages: ET200SP module pins that supply sensors and loads, to be ticked if you use them |
| **2.7.1** | PLC pages: if a module is already drawn on a page made by hand, the program asks whether to insert it anyway or skip it |
| **2.7.0** | PLC pages: the wire enters the inputs from above, with positive and negative at the top; module supplies and channel commons kept apart, before the channels; inputs and outputs on different pages · Manage data: all the tables are edited like a spreadsheet, with error checking, previous versions and comparison with a CSV · Pages use the full width of the window · Windows: choosing the file works without tkinter too |
| **2.6.0** | Materials catalogue in the format of the QElectroTech materials list: the same file works in both programs · Several articles at once: delete, favourites, same value in a column · Sizes, mounting, DIN axis, electrical ratings, order number · Accessories tied to their main article |
| **2.5.0** | One command for the wire numbers: hides the repeated ones, shows again the missing ones, puts each one beside its wire · The side starts from the one set in the QElectroTech project |
| **2.4.0** | Side of the wire numbers: left or right of vertical wires, above or below horizontal ones, on the whole project or on some pages |
| **2.3.0** | Wire numbers far from their wire, or on top of one another, put back beside it, near arrows and terminals · A text corrected in the project is corrected in the I/O table too · `all` accepted in the filters |
| **2.2.0** | `TOOLKIT_DATA` folder for the original, backups, tables and reports, so next to you there is only the updated project · "Rename" button for the project and all its files · "Tidy up" for jobs started with earlier versions · Kind of module (CPU, DI, DQ, AI, AQ) shown in the PLC tab |
| **2.1.0** | Page references paired by wire number · Repeated wire numbers hidden, except near arrows and terminals · PLC addresses can also be changed from Excel · Texts and addresses updated on PLC pages edited by hand too, without touching the drawing |
| **2.0.0** | Guide with screenshots, in English and Italian · Termination of every PLC channel: terminal, page reference or relay coil · Positive and negative lines on every page with digital channels · Page with the PLC part numbers to order · ET 200SP BaseUnits · Choice of the channels to draw · Favourites · PLC addresses table |
| **1.2.1** | Siemens TM Count counter module and encoder signals |
| **1.2.0** | PLC pages for CPUs, bus adapters and power supplies · 82 more Siemens and Omron part numbers |
| **1.1.0** | Light and dark theme · Result summed up at the top of each tab |
| **1.0.0** | First numbered release · English interface · Compare tab · "Close and open in QET" button |

Fixes and changes are in the [notes of each release](https://github.com/orlandil/QET-Toolkit/releases).

## Usage

There is only one program to start; everything is in its tabs and on the start page.

```
python3 controlla_qet.py                               # start page: open, new project, catalogue
python3 controlla_qet.py esempi/nastro_di_prova.qet    # open a project directly
python3 controlla_qet.py --help                        # all the options
```

On Windows, double-click `avvia_windows.bat` or drop the `.qet` file on it. Every feature, tab by tab, is described in the [guide](GUIDE.md).

## Editable data

Tables and rules are CSV files in the `dati/` folder. The lines starting with `#` at the top of each file explain what it is for and how to fill in each column. You can edit them from "Manage data", on the start page, or from the "Data" tab of a project: your changes go to `personale/`, which takes precedence. A new version of the program can add rows to your tables, but it does not change or remove yours.

The values in `dati/` are starting points to be verified. For PLC modules, the "Fonte pin" column says where the pins come from and which ones still need checking.

## Adding a language

Copy `lingue/en.csv` to, for example, `lingue/fr.csv` and translate the second column. Leave `{1}`, `{2}`... in place: they stand for names and numbers. The new language then appears in the list on the page. Anything not translated stays in Italian.

## Test status

- Tested on Linux with QET 0.9, with the stable 0.100 and with the development version 0.200.1.
- Automatic tests run on GitHub at every change, on Linux and Windows. Nobody has used the program on Windows yet.

## Developed with AI

The code was written with the help of Claude (Anthropic), following the directions and tests of the project's maintainer. When reporting a problem, use made-up projects.

## Licences

- Code and tables: GNU GPL version 2 or later ([LICENSE](LICENSE)).
- `dizionario_it_en.txt.gz`: derived from Italian Writing Aids (GNU GPL 3, A. Pescetti and others), SCOWL/Hunspell and pyspellchecker (MIT). The GPL 3 applies ([text](licenze/GPL-3.0.txt)), so the full package including the dictionary is distributed under the GPL 3. The program also works without it.
- Cross-reference arrows, terminals and relay coils in the PLC pages: symbols from the QElectroTech collection ([symbol licence](https://qelectrotech.org/wiki/doc/elements_license)).
- Omron NX module pins: taken from [qet-io-builder](https://github.com/fa-yoshinobu/qet-io-builder) (MIT, [text](licenze/qet-io-builder-MIT.txt)).
