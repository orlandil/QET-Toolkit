<p align="center"><img src="immagini/icona.svg" width="80" alt="QET Toolkit"></p>

# QET Toolkit guide

🇬🇧 English · 🇮🇹 [Italiano](GUIDA.md)

QET Toolkit works on [QElectroTech](https://qelectrotech.org) diagrams (`.qet`). It draws PLC pages and terminal strips, changes many data at once, prepares the bill of materials and checks the diagram before you deliver it.

You use it in the browser, but everything stays on your computer: no file is sent anywhere. The internet is needed only if you press **Update QElectroTech**. It then asks GitHub and Flathub for the published versions: nothing about your diagrams or your data is sent.

**Contents**

1. [What you can do](#1-what-you-can-do)
2. [Install and start](#2-install-and-start)
3. [The first five minutes](#3-the-first-five-minutes)
4. [How it works: diagram and original](#4-how-it-works-diagram-and-original)
5. [New project](#5-new-project)
6. [PLC tab](#6-plc-tab)
7. [Terminal strips tab](#7-terminal-strips-tab)
8. [Parameters tab](#8-parameters-tab)
9. [Catalogue and Bill of materials tab](#9-catalogue-and-bill-of-materials-tab)
10. [Motors and loads tab](#10-motors-and-loads-tab)
11. [Check tab](#11-check-tab)
12. [Compare tab](#12-compare-tab)
13. [Data tab: adapting it to the way you work](#13-data-tab-adapting-it-to-the-way-you-work)
14. [A complete job, step by step](#14-a-complete-job-step-by-step)
15. [Common problems](#15-common-problems)
16. [Files created and command line](#16-files-created-and-command-line)

---

## 1. What you can do

| I want to... | Go to |
|---|---|
| Install or update QElectroTech, the beta version too | Start page, **Update QElectroTech** at the top right |
| Start a diagram with the cover page and title block already filled in | Start page, **New project** |
| Draw the PLC pages from a list of inputs and outputs | **PLC** |
| Write the channel descriptions in Excel | **PLC**, Export to Excel |
| Get the list of PLC part numbers to order | **PLC**: the *PLC part numbers* page is created automatically |
| Sort and draw the terminal strips | **Terminal strips** |
| Set the cross-section or colour of all the wires, or change the date on every page | **Parameters** |
| Change labels, wires, pages and texts one by one in a table | **Parameters**, Export to Excel |
| Assign part numbers to the components for the bill of materials | **Bill of materials** |
| Keep an archive of your materials, with favourites | **Open the catalogue** |
| See whether every motor has protection, control and cable, and how much current the panel draws | **Motors and loads** |
| Tidy up the wire numbers: repeated, missing, out of place | **Parameters**, Wire numbers |
| Link the reference arrows between pages | **Check**, Page references |
| Find duplicate labels, wires without a number, open references, spelling mistakes | **Check** |
| Know what changed since the previous revision | **Compare** |
| Change tables, rules and initial values | Start page, **Manage data**, or the **Data** tab |

---

## 2. Install and start

All you need is Python 3.8 or later. Open the [latest release](https://github.com/orlandil/QET-Toolkit/releases/latest), download **Source code (zip)**, extract it anywhere and keep all the files together.

**Linux.** Open a terminal in the folder and type, only once:

```
python3 controlla_qet.py --installa
```

Then look for **QET Toolkit** among your applications. If you prefer not to install it, start it with `python3 controlla_qet.py`.

**Windows.** Install Python from [python.org](https://www.python.org), then double-click `avvia_windows.bat`. You can also drop a `.qet` file on it.

The start page opens:

![Start page](immagini/guide/avvio.png)

- **Open a diagram**: choose a `.qet` file and the work tabs open.
- **New project**: creates a diagram with the cover page filled in ([chapter 5](#5-new-project)).
- **Open the catalogue**: the archive of your materials ([chapter 9](#9-catalogue-and-bill-of-materials-tab)).
- **Manage data**: the tables of the program, from PLC modules to overload relays ([chapter 13](#13-data-tab-adapting-it-to-the-way-you-work)).

You can change the language, English or Italian, at the top right. It also applies to the Excel tables and to the pages drawn in the diagram. The names of files and folders, and of the items in the settings, are in Italian in both languages.

**Updating.** Extract the new version and copy your old `personale/` folder into it: it holds everything you have customised.

---

## 3. The first five minutes

Try it on the sample diagram, which contains mistakes made on purpose. Its texts are in Italian:

1. Start the program, press **Open a diagram** and choose `esempi/nastro_di_prova.qet`.
2. Open the **Check** tab: you see errors, points to verify and corrections ready to apply.
3. Tick a correction and press **Apply**. The diagram is corrected and the original is put aside in the `TOOLKIT_DATA` folder.
4. Press **Close and open in QET**, at the top right: the program closes and QElectroTech opens the corrected diagram.

To put the sample back as it was: **Start again from the original**.

---

## 4. How it works: diagram and original

**You have one file in front of you: the diagram, `<name>.qet`, always the latest version.** Everything else is in the `TOOLKIT_DATA` folder, created automatically next to it.

**The original is kept safe.** Before the first change it is copied to `TOOLKIT_DATA/ORIGINALE/<name>_ORIGINALE.qet` and is never touched again. If the copy fails, the diagram is not changed.

| Button at the top | What it does |
|---|---|
| **Undo last change** | Goes back one step, only one |
| **Start again from the original** | Removes all the changes, including those made in QElectroTech |
| **Rename** | Changes the name of the diagram and of all its files in `TOOLKIT_DATA` |
| **Close and open in QET** | Closes the program and opens the diagram in QElectroTech |

**Renaming or moving.** Use **Rename** instead of renaming by hand: the files stay linked. First close the diagram in QElectroTech and the tables in Excel. If you move the job, move the diagram and the `TOOLKIT_DATA` folder together. The diagram opens without the folder too, but without the original, the PLC table and the order of the terminal strips.

**More diagrams in the same folder** share the same `TOOLKIT_DATA`: every file starts with the name of its diagram.

**Jobs started with a version before 2.2.0.** They had all their files next to the diagram and a copy, `<name>_controllo.qet`. When you open one, the program asks whether to tidy it up:

- **Tidy up**: the version you are working on takes the normal name, the rest goes into `TOOLKIT_DATA`. Nothing is deleted.
- **Leave as it is**: it goes on working as before. You can change your mind with the **Tidy up** button at the top.

**Moving between QElectroTech and the Toolkit.** You can edit the diagram by hand in QElectroTech, and your edits stay. Just remember two things:

- before making changes from the Toolkit, **save and close** the diagram in QElectroTech;
- after saving in QElectroTech, **reload the Toolkit page**.

**Positions** are written as page-row-column, as in QElectroTech cross-references: `2-F7` is page 2, row F, column 7.

---

## 5. New project

![New project](immagini/guide/nuovo.png)

You fill in the data only once. They go into the cover page, the title block of every page (including the ones you add later) and the project properties.

- Empty fields show a dash and can be completed later.
- The **title block** is chosen, with a preview, from the ones installed with QElectroTech and your own. To always have yours in the list, put the `.titleblock` file in `personale/cartigli/`.
- In your own title block you can use `%{cliente}` (customer), `%{commessa}` (job), `%{quadro}` (panel) and the other fields of the form.
- You can leave installed power and rated current empty: when the diagram is finished, the Check tab proposes them.
- To change the values already written when the form opens, use **Manage data**, *Cover*.

If the file already exists it is not overwritten: the new one is called `_2`, `_3` and so on.

---

## 6. PLC tab

You fill in a table of inputs and outputs, and the program draws the pages.

![PLC tab](immagini/guide/plc.png)

### In short

1. Type the part number or the description of the module and press **+ Add module**. Label, addresses and pins are filled in automatically.
2. Fill in the channels, here or in Excel. The ones left empty become SPARE.
3. Choose the QElectroTech version and press **Insert in the diagram**. The first time the pages go at the end of the diagram, then they stay where you put them.

**Create a separate file** writes `<name>_plc.qet` instead, with the PLC pages only.

### Known modules

- **Siemens**: S7-1200, S7-1500, ET 200SP, bus adapters, TM Count.
- **Omron**: CP1E, CP1L, CP1W, CP2E, CJ1, CJ2, NJ, NX, NX1P2, NX102.
- **Wago**: 750-430 and 750-530.

They include digital, analogue, temperature and safety modules, CPUs with their network ports, and power supplies. If a module is missing, add it in **Manage data**, *PLC modules*, copying the pins from the manual. The *Pin source* column says where the pins come from and which ones to verify: read it before wiring.

For CP1L and CP2E choose the full part number on the label (e.g. `CP2E-N40DR-A`), because the pins change with the power supply and the type of output.

**★ Favourites** opens the list of the modules you use most. The star puts them first in the search.

### The columns

| Column | What to write |
|---|---|
| **Draw** | Without the tick the channel is not drawn, but it stays in the summary |
| **Description** | The function, e.g. START PUSH-BUTTON. Empty = SPARE |
| **Component** | The label of what is connected, e.g. SB1. If present, it is drawn with the return to the common. With `RELAY` you can leave it empty |
| **Termination** | Where the wire ends: the name of a terminal strip, `REFERENCE` or `RELAY`. It is already filled in with `X` on all digital channels |
| **Common** | Only if the potential is not the usual one, e.g. `+2` |

Enter moves to the row below, Shift+Enter to the one above. You can paste a block of cells copied from Excel. For analogue channels, network ports and encoders only the description is filled in.

### How a digital channel is drawn

| Termination | Component | Result |
|---|---|---|
| name, e.g. `X` or `XA30` | filled in | Wire, terminal, component, terminal and return to the common |
| name, e.g. `X` or `XA30` | empty | Numbered wire up to the terminal, free on the other side: ready for the machine wiring or for spares |
| `REFERENCE` | ignored | Wire with the page reference arrow: the component is drawn on another page |
| `RELAY` (outputs only) | empty or filled in | Wire straight to the coil of an interface relay, with return to the common. The label is `KA` + output number, e.g. `KA4.0` for Q4.0, unless you write another one |
| empty | filled in | Wire straight to the component, without terminals (inside the panel) |
| empty | empty | Only the channel, without a wire |

![Digital input page](immagini/guide/qet_ingressi.png)

The wire number is the address of the channel. With `REFERENCE` the arrow is linked automatically if the diagram has only one free arrow with that wire number and the right direction; otherwise link it in QElectroTech.

The `RELAY` coil is a normal QElectroTech symbol: link its contacts as usual. When you redo the PLC pages the contacts stay linked, as long as the relay label does not change. For an **input** driven by a relay contact, leave the termination empty and write the relay label in *Component*.

**Fill in the empty terminations** writes the initial name in the digital channels that have neither a termination nor a component: use it for tables made with earlier versions.

### Power supply lines

- Every page with digital inputs or outputs always has the positive and the negative line: **on top for the inputs, at the bottom for the outputs**, always at the same height. The other potentials have a fixed height too.
- On the inputs the wire comes down from the line to the component and enters the channel from above. If the channel has a terminal, there is one between the line and the component too.
- The **supply** pins of the module (L+, M, 24V, PE...) and the **commons** of the channels (1M, 1L, COM...) are on the left, before the channels. If there is no room beside 8 channels, they go on a page of their own, before the channels. In **Manage data**, *PLC modules*, they are two separate columns.
- The lines are linked from one PLC page to the next with reference arrows. The first arrow is linked automatically if the diagram has only one free arrow with the same wire number; otherwise link it in QElectroTech.
- The last arrow stays free: link it if the line goes on, otherwise delete it. As long as it is free, the Check tab reports it.
- If a channel uses another potential, write it in the **Common** column: its line appears automatically.

### ET 200SP BaseUnits

Choose the BaseUnit next to the label. The **light** one (`…0DA0`) brings in the supply and has its L+ and M pins drawn. The **dark** one (`…0BA0`) takes the supply from the unit on its left, so L+ and M start without a tick. The first module gets a light one, the others a dark one: set a light one where a new supply group begins.

Some ET200SP modules also have pins that give +24 V to the sensors, or 0 V to the loads (for example pins 9-16 of `6ES7131-6BF01-0BA0`). They are among the **commons** and start without a tick: if you use them, tick the ones you need. The +24 V that comes out of the module has its own wire, for example `+24V-A7.1`: write it in *Common* on the channels that use it.

The BaseUnit goes into the bill of materials as an auxiliary article of the module.

### The pages you get

- **PLC part numbers**: label, part number and description of all the modules, with the BaseUnit indented below its module.
- **PLC summary**: all the channels of each module, with the page where they are.
- **Module pages**: up to 8 channels per page, without splitting those of the same byte (e.g. I1.0 - I1.7). Inputs and outputs are always on different pages.

![PLC part numbers](immagini/guide/qet_elenco_codici.png)

![PLC summary](immagini/guide/qet_riepilogo.png)

### Filling in the table in Excel

1. Add the modules and press **Export to Excel**: a table opens with one row per channel.
2. Fill in the columns with a **blue** title. The grey ones are read-only. You can filter, sort and fill in blocks of cells.
   - **Address** is changed only on the first channel of each group, the white cell: write for example `64.00`, and on import the other channels follow on their own.
3. Save as `.xlsx` and press **Import from Excel**: you see the list of what changes.
4. Press **Insert in the diagram**.

LibreOffice works too. If you later add modules or change labels, export again.

### Redoing the pages

Change the table and press **Insert in the diagram** again: the PLC pages are replaced, without duplicates.

Pages made with version 2.6.0 or earlier, which had the input wires below, keep their drawing: only the texts follow the table. To get the new layout, delete them in QElectroTech and insert again.

**Modules already drawn by hand.** If the addresses of a module are already on a page you drew yourself, the program stops before writing and shows you the modules and the pages. You can insert them anyway, skip them or cancel. Your pages do not change: if you insert the modules, move what you need to the new pages, then delete the old ones in QElectroTech.

The PLC pages are always in the same order: part numbers, summary, then the modules as in the table.

**Pages edited by hand stay yours.** If you added, deleted or moved a symbol on a page, drew a wire or rewrote a text, its drawing is not touched. Only the texts follow the table: addresses, pins, wire numbers, descriptions, component labels and terminal strip names. So you can move a module from `0.00` to `64.00` without drawing anything again.

- A description rewritten by hand on the page stays, until you change it in the table.
- What would change the drawing, for example from a terminal to `RELAY`, is listed in a message with channel and page: fix it yourself in QElectroTech.
- If wire numbers have changed, insert the terminal strips again.

> **Take care.** These do not count as edits: a text that was only moved, a wire with only its path, colour or section changed. The page is redone. On pages inserted with version 2.0.1 or earlier, only added symbols and drawings count.

---

## 7. Terminal strips tab

It reads the terminals of the diagram, lets you choose their order and draws the terminal strip.

![Terminal strips tab](immagini/guide/morsettiere.png)

1. Choose the terminal strip.
2. Put it in order: with **Sort** (by wire number, by page, by location and load) or by dragging the rows.
3. Check it with **Show drawing** and press **Insert ... in the diagram**, or **Insert all terminal strips**.

![Terminal strip drawn in the diagram](immagini/guide/qet_morsettiera.png)

**What else you can do**

- **Single or double terminals** (two levels): the button on the right of the row, or *Terminal type* for all of them.
- **Move a wire**: drag its tag (e.g. `20-D2`) to another terminal or to the name of another terminal strip. In the diagram the name of the terminal changes.
- **Add spares**, single or double.
- **Page reference**: shows or hides the page next to each component.
- **Download** the drawing as SVG or the list as CSV, or print it.

**What goes on top and what below.** With **Keep this location on top** you choose the location shown on top, usually the panel; everything else goes below. The program looks at the *Location* field of the components, which you can fill in for many of them at once from the Parameters tab. With *automatic* it decides by itself, using the location of the terminal strip or the `posizioni_quadro` item in Data, Settings.

The order you choose is saved. A page called `TERMINAL STRIP X1 - GENERATED` is redone from scratch when you insert it again: to keep manual edits, change its title in QElectroTech. Terminal strips you drew yourself are not touched.

---

## 8. Parameters tab

Two ways to change the data of the diagram without opening one component at a time. Symbols, terminals and wire routes stay where they are.

![Parameters tab](immagini/guide/parametri.png)

### The same value on many elements

Choose **What**, **Parameter** and **New value**. The list of what changes appears below; if it is right, press **Apply**. With **+ Another change** you can make several at once.

| What | Parameters |
|---|---|
| **Wires** | Cross-section, wire colour, function, voltage / protocol, cable; line colour and width; size, colour and visibility of the number |
| **Component data** | Article number, description, manufacturer, supplier, quantity, comment, function, installation, location |
| **Page title block** | Title, author, date, installation, location, revision, file |
| **Texts** (labels, terminals, PLC addresses, ratings, references, free texts...) | Size, font, position |

**How to write the values**

| Write | Meaning |
|---|---|
| `6` | Size 6 for all |
| `+1`, `-1`, `+20%`, `-10%` | Larger or smaller than now |
| `empty` | Deletes the value |

**Only on some** limits the change to certain pages `3, 5-8`, labels `KM, FU3`, wire numbers `L1, 24*` (the asterisk means "anything that follows"), or to the current value. If you write `empty` in *Where it is now*, only the elements not yet filled in are changed.

Examples: cross-section 1.5 for all the `24*` wires; location `+Q1` for all the `KM`; the new date on every page.

### Wire numbers

A positive that reaches many symbols shows the same number on every stretch, often far from its wire. Press **Check the numbers**, look at the list page by page and press **Tidy up**. In one go the Toolkit:

- hides the repeated numbers;
- shows again the ones that are missing, for example because you deleted the wire that showed the number;
- writes the numbers beside their wire, near the terminal or the arrow, without overlaps.

You can limit it to some pages or some numbers. Wires and symbols do not change, and the number stays on the wire even when its text is hidden. It stays visible:

- next to every page arrow;
- on both sides of a terminal; if the number changes between input and output they all stay;
- in rows of bridged terminals with the same number, on the free side of every terminal and only once on the common side;
- in the other cases only once, on the longest wire.

A wire has only one number: if it goes from an arrow to a terminal, the number is near the arrow when the terminal shows the same number on its other side.

**Which side of the wire.** With *Vertical wires* (left, right) and *Horizontal wires* (above, below) you choose the side. It starts from the one set in the QElectroTech project. If you change it, it also applies to the wires you draw later; with *Pages* empty it changes in the project too. If there is a label, a text or another wire on the other side, the number stays where it is.

**Your choices stay.** A number already beside its wire does not move. To show a hidden number again, in QElectroTech double-click the wire and tick *Visible text*, after unticking the box that applies the properties to the whole potential: the Toolkit remembers it and does not hide it any more. If you hide a number that the Toolkit has shown again, it stays hidden.

On the PLC pages made by the program, if you have not edited them by hand, the numbers are not moved: they are already tidy.

### Each element on its own, in Excel

1. **Export to Excel** creates a table with the sheets Components, Wires, Pages and Texts, one row per element.
2. Change the columns with a **blue** title and save. An emptied cell deletes the value. Do not touch the grey columns and the ID.
3. **Import from Excel** shows the list of changes. If a value is wrong it tells you the sheet, row and column, and writes nothing.
4. Press **Apply to the diagram**.

You can sort and filter the rows, as long as you keep them whole. Only what you changed counts: an old table does not undo changes made elsewhere. Contacts are not listed, because they take their data from the coil.

---

## 9. Catalogue and Bill of materials tab

### The catalogue

The archive of the materials you use. Open it from the start page or from the Bill of materials tab. At first you see a small sample; yours is created when you save.

![Catalogue](immagini/guide/catalogo.png)

- **Search** in all the fields: with several words it finds the articles that contain all of them.
- **Edit** directly in the cells; **+ New article**, **Duplicate** and **Delete** for the rows.
- **Several articles at once**: tick the boxes on the left (Shift takes a whole run, the box at the top takes all the articles found). At the bottom choose what to do: delete them, add them to or remove them from the favourites, write the same value in a column. The selection stays when you change the search.
- **★** adds an article to the **favourites**, which always come first. There is a single list, also used in the Bill of materials and PLC tabs.
- **Brands…** merges brands written in different ways.
- **Export to Excel / Import from Excel** for long jobs. Leave the ID empty in new rows.
- **Order number**: the number of the manufacturer. The part number may have a prefix, as in the QElectroTech community catalogue (`SIE.3RV2011-1AA10`): here it is written without (`3RV2011-1AA10`). The program recognises the article either way. Search and type part numbers without the prefix: the diagram gets the full one from the catalogue, so the parts list has a single code.
- **Rated voltage, Rated current, Coil voltage, Power**: with the same names as the community catalogue.
- **Mounting**: enclosure parts, plate/DIN rail, door, field or accessory.
- **Width, Height, Depth**: in mm. You can type all three in one cell, e.g. `600,2000,400`: they are split by themselves.
- **DIN axis**: mm from the top edge of the device to the centre of the rail. Empty = half its height.
- **Main article**: written on the accessory. A part number, or a family with the asterisk (`3RV2*`); separate more than one with commas. The bottom strip shows at once which articles it matches. If you select a main article instead, the strip shows its accessories and you can add one.
- **Mandatory**: the accessory is always needed, such as the socket of a relay.
- The file `personale/catalogo.csv` has the layout of the QElectroTech materials list: choose it in the QElectroTech settings and you find the same articles while drawing. Do not edit it in both programs at the same time.
- Duplicate part numbers are in red. The previous version is kept before every save.

### The bill of materials

![Bill of materials tab](immagini/guide/distinta.png)

1. Look for an article in the catalogue, on the left.
2. Drag it onto the component, or click it and press "Put here".
3. Press **Apply**: the data go into the diagram.
4. In QElectroTech create the table from the *Project* menu, by adding a nomenclature.

*Only those without part number* shows what is missing. **Add the filled-in part numbers to the catalogue** saves the new ones. **Download grouped bill of materials as CSV** adds up identical parts and also counts auxiliary articles, such as PLC BaseUnits.

If you fill in the **Symbol** column of the catalogue with a word from the name of the symbol, the program warns you when you put that part number on an unrelated symbol.

---

## 10. Motors and loads tab

This tab is for viewing only: everything is read from the diagram.

![Motors and loads tab](immagini/guide/motori.png)

- **Motor chain**: protection, control, inverter, terminals and cable of each motor. The last column says what is missing.
- **Load on the phases**: current per phase, unbalance and minimum rating of the main switch including the reserve.

The power is read from the texts with the kW next to the motors. Loads without a written power are not included and are listed. Voltages, cos φ and reserve can be changed in Data, Settings.

---

## 11. Check tab

![Check tab](immagini/guide/controllo.png)

At the top are the **corrections** ready to apply, and below them all the **findings**, divided into errors, points to verify and information.

1. Look at the *Becomes* column and change the text if needed.
2. Tick the right corrections and press **Apply**.
3. Fix the rest in QElectroTech, using the position shown.

**What it checks**

| Subject | Examples |
|---|---|
| Labels | Used twice or missing |
| References | Arrows, contacts and coils not linked |
| Wires and terminals | Wires without a number or with different numbers on the same connection, terminals without a wire |
| Terminal strips | Differences between the diagram and the drawing of the terminal strip |
| PLC | Addresses used twice, inputs and outputs swapped |
| Fuses and overload relays | Comparison with wires, load and tables |
| Motors and inverters | Missing protection, control or cable, unbalanced phases, inverters too small or too large |
| Contactors | Interlocks, too many auxiliary contacts |
| Bill of materials | Part numbers, brands and quantities missing or in conflict |
| Texts | Spelling (Italian and English words), units, different terms for the same thing |
| Pages and title block | Empty pages, titles, overlapping symbols, fields not filled in |

- **Page references**: free arrows with the same wire number are paired from the first page to the last. Tick the right pairs, or use *Select or deselect all*, and press **Apply**. Links already made do not change. If outgoing and incoming arrows are not equal in number, the row says so: check the pair. Arrows without a wire number are linked in QElectroTech.
- If a word is right but is reported, press **It is correct**: it will not be reported again.
- You can turn off a check you do not need in **Data**, *Active checks*. There you can also turn on the ones that start switched off: selectivity, auxiliary contact of motor circuit breakers, fuse on the neutral, different positives on the same push-button panel.

> The comparisons on fuses, overload relays and currents are **indicative**. They do not verify short circuit, inrush current and full selectivity, and they do not replace the sizing, the manuals and the standards.

---

## 12. Compare tab

It shows what changed between two revisions: components, wires, terminals, PLC channels, texts and title block. It does not modify either diagram.

![Compare tab](immagini/guide/confronto.png)

- **Choose the other revision** and select the other `.qet` file. If it is the newer one, clear the tick on *The other revision is the older one*.
- **Compare with the original** shows everything you changed.
- **Export to Excel** creates the list with a *Done* column, to be ticked off in the workshop. **Print** prints it.

---

## 13. Data tab: adapting it to the way you work

The tables and rules of the program can be changed in two places:

- **Manage data**, on the start page: all the tables, without opening a diagram.
- The **Data** tab of an open diagram: the tables used by the check. **All tables** opens the complete page.

When you save a table, the open diagram is checked again with the new values.

![Data tab](immagini/guide/dati.png)

| Table | What it is for |
|---|---|
| Overload relays and motor circuit breakers | The setting range for each motor power |
| Fuses | The fuse for inverters, power supplies and other devices |
| Wire current-carrying capacity | The amperes for each cross-section |
| Settings | Voltages, cos φ, reserve, potentials, initial PLC values, panel locations |
| Active checks | Turns each check on and off |
| Words | Correct words, preferred terms, phrases to correct, brands |
| Pages | Pages excluded from the checks, fields required on the cover page |
| Standard labels | The label rules of your own standard |
| PLC modules | Pins, supplies and commons of the modules |
| PLC addresses | Your own numbering of inputs and outputs, if it differs from the usual one. It starts empty |
| Cover | The values already filled in when you create a new project |
| Personal words | The words accepted with "It is correct" in the Check tab |

PLC modules, PLC addresses and Cover are only in Manage data.

**How to use it**

- Click a cell and type. Double click or Enter to correct, Del to empty, Ctrl+Z to undo.
- Ctrl+C and Ctrl+V copy and paste several cells at once, from and to Excel too. Drag to select them, or use Shift and the arrows.
- Click a column title to sort; type in the box under the title to filter.
- While there are unsaved changes, the name of the table has an asterisk and the changed cells are coloured. You can open other tables and come back: the changes wait until you save or undo them.
- A wrong cell turns red and shows the reason. The table cannot be saved while there is an error.
- In PLC modules, **Card** shows the module with its channels, supplies and commons, one pin per line.
- **Compare with a CSV** shows the differences between the open table and a file you choose. You tick only the rows you want to take; the rest of the table does not change.
- At every save the previous version is kept, the last 20 of each table: get it back from **Previous versions**.

Your changes go to the `personale/` folder and apply to all diagrams. The initial values, in `dati/`, do not change: **Back to the initial values** restores them. If you changed a table, the new rows of a later version of the program are added to yours. The values you wrote and the rows you removed stay as you left them.

**The settings to look at first**

| Item | What it decides |
|---|---|
| `plc_positivo`, `plc_negativo` | The wire numbers of the supply on the PLC pages (initially `+24V` and `0V`) |
| `plc_comune_ingressi`, `plc_comune_uscite` | The common of the inputs and of the outputs |
| `plc_terminazione_ingressi`, `plc_terminazione_uscite` | The termination already written on input and output channels (initially `X`) |
| `posizioni_quadro` | Which locations are inside the panel |
| `tensione_trifase`, `tensione_monofase`, `cos_fi` | Three-phase voltage, single-phase voltage and power factor for the current calculations |
| `riserva_generale_percento` | The reserve, in percent, for the rating of the main switch |

The initial values are indicative: verify them before using them.

---

## 14. A complete job, step by step

1. **New project**: fill in the cover page and create the file.
2. In **QElectroTech** draw power and control circuits. Write the kW next to the motors, save and close.
3. Open the diagram in the Toolkit, **PLC** tab: add the modules, fill in the channels in Excel, import them and insert the pages.
4. **Close and open in QET**: link the supply arrows and finish the machine wiring. Save and close.
5. Open it again in the Toolkit, **Parameters** tab: location of the components, cross-section and colour of the wires.
6. **Terminal strips**: sort them and insert them all.
7. **Bill of materials**: assign the part numbers.
8. **Motors and loads**: check that nothing is missing.
9. **Check**: apply the corrections and fix the rest in QElectroTech, until no errors are left.
10. At the next revision, **Compare** gives you the list of what changed.

---

## 15. Common problems

| Problem | What to do |
|---|---|
| Windows says Python was not found | Install Python 3 from python.org and try again |
| The page no longer responds | The program stops a few minutes after you close the page: start it again |
| I made changes in QElectroTech and the Toolkit does not see them | Save in QElectroTech and reload the page |
| The changes made by the Toolkit are gone | The diagram was open in QElectroTech and you saved over it. Always close it before making changes from the Toolkit |
| The import from Excel finds no changes | Save the table in Excel, in `.xlsx` format, then import it |
| The import from Excel stops | The rows were sorted without all their columns: use "Expand the selection", or export again |
| "Page reference arrow not linked" on the PLC pages | It is the start or the end of a supply line, or a channel with REFERENCE: link it in QElectroTech, or delete it if you do not need it |
| A PLC module is not redone | One of its pages was edited by hand, or made with version 2.6.0 or earlier: only the texts change. To get a new one, delete it in the diagram and insert again |
| Some PLC modules are missing from the diagram | They were already drawn on pages made by hand and you skipped them. Press **Insert in the diagram** again and choose **Insert them anyway** |
| The part number of the module is unknown | Add it in Manage data, PLC modules, with the pins taken from the manual |

To report a bug, open an issue on [GitHub](https://github.com/orlandil/QET-Toolkit/issues), with a made-up diagram and no customer data.

---

## 16. Files created and command line

Next to the diagram there is only the `TOOLKIT_DATA` folder. Its folders have Italian names:

| Folder | What it contains |
|---|---|
| `ORIGINALE` (original) | `<name>_ORIGINALE.qet`: the diagram as it was before the first change |
| `BACKUP` | `<name>_PRECEDENTE.qet`, for *Undo last change*, and the previous tables |
| `PLC` | The PLC table, `<name>_tabella_io.csv`, and `<name>_plc.qet` with the PLC pages only, if you use *Create a separate file* |
| `EXCEL` | The Excel tables of PLC, parameters and compare |
| `RAPPORTI` (reports) | `<name>_rapporto.html`: the check report |
| `DATI_INTERNI` (internal data) | What the program needs to remember, such as the order of the terminal strips. Do not edit it |

Only the diagram has to be delivered. Keep the folder as long as you work on it.

The `<name>-backups` folder belongs to QElectroTech 0.200, not to the Toolkit.

```
python3 controlla_qet.py                          start page
python3 controlla_qet.py diagram.qet              opens a diagram
python3 controlla_qet.py diagram.qet --rapporto   only the report in the browser, without changes
python3 controlla_qet.py diagram.qet --stampa     list of the findings in the terminal
python3 controlla_qet.py --help                   all the options
```

The code of QET Toolkit was written with the help of Claude (Anthropic).
