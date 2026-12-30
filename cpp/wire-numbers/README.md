# Wire numbers: which ones stay visible

![The same motor with every number, with one text per folio and with one number at each terminal](example.png)

When many wires of a folio carry the same number, showing them all fills the drawing. QElectroTech can already keep a single one, on the longest wire (*Show one text per sheet potential*). In the middle picture nothing is then written between terminal `X1` and the motor, where the number is needed to connect the cable.

This function keeps one number **at each place where it has to be read**, and hides the others.

## The rules

For the wires of a folio that have the same number and are connected:

1. Each side of a terminal shows the number.
2. If the number changes across the terminal, every wire connected to it shows its own.
3. Terminals joined in a row on their common side share one number for the whole row.
4. Each folio report has a number of its own, if a wire is free for it.
5. Without terminals and reports, one number stays.

Between two possible wires, the one already visible is kept, then the one that serves more places, then the longest.

If no number of the group is visible, the missing ones are shown. If at least one is visible, the hidden ones stay hidden: someone may have done it on purpose.

## The files

| File | What it is |
|---|---|
| `wirenumbers.h`, `wirenumbers.cpp` | The rules: `tidy()` takes the symbols and the wires of a folio and returns the numbers to hide and to show. Only Qt Core |
| `tst_wirenumbers.cpp` | The test: small folios for the rules, then the folios of `cases.json` |
| `cases.json` | 206 folios with the result of the Python program |
| `make_cases.py` | Writes `cases.json` again, from `numeri_fili.py` |

To build and test it, with Qt 6 and CMake:

```
cmake -B build && cmake --build build && ctest --test-dir build --output-on-failure
```

## Where it would go in QElectroTech

- **The option.** *Show one text per sheet potential* is `m_one_text_per_folio` in `ConductorProperties`. A third choice, one text at each terminal, could stand beside it.
- **Applying it.** `Conductor::calculateTextItemPosition()` keeps the longest wire of the potential and hides the texts of the others. The new choice would call `tidy()` there. The same for `DiagramPropertiesDialog`, which refreshes the texts when the option changes.
- **The data.** `Diagram::conductors()` gives the wires. The kind of a symbol comes from `ElementData`: `Terminal`, `NextReport`, `PreviousReport`.
- **The test.** `tst_wirenumbers.cpp` can move to `tests/qttest`.

## Still to decide

- A new choice of the existing option, applied while drawing, or a command that sets *show text* on the wires once and can be undone. The toolkit does the second.
- What to do with a number the user shows or hides by hand. The toolkit remembers it in a file beside the project (`rimostrati()` in `numeri_fili.py`). That part is not in the C++ version.
- The toolkit also moves each number beside its wire, near the terminal (`fuori_posto()`). That is not here either.
