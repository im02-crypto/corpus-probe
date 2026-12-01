# corpus-probe

**A map of a project folder in one command, using nothing but the Python standard library.**

```bash
python3 probe.py /path/to/project
```

```
project: 61 files, 48M
by type: .pdfx18, .xlsxx9, .dxfx6, .docxx5, .txtx11, .ifcx2, .csvx4, .pngx6

## .pdf (18)
  drawings/A-101_floor_plan.pdf [2.1M] 7pp text
  drawings/A-102_roof_plan.pdf [1.8M] 4pp text
  drawings/scan_bid_set.pdf [9.4M] 22pp no-font
  ...
## .xlsx (9)
  schedules/panel_schedule.xlsx [88K] sheets: Panel Schedule[A1:H240], Feeders[A1:F88]
  ...
## .ifc (2)
  models/building.ifc [12M] IFC4 n=48211 | IFCWALL:8821 IFCCOLUMN:402 IFCSPACE:3120
```

---

## Why this exists

An agent working inside a container usually has **no network and no third-party packages**.
It cannot `pip install pypdf` or `import ezdxf`. Faced with a 60-file project folder it can
only `ls` and `grep` — so it greps a scanned PDF for text that was never there, or tries to
`cat` a spreadsheet and gets compressed binary noise.

`probe.py` reads the folder's **structure** with the standard library alone and prints one
compact line per file. That is enough to decide what is worth opening.

No dependencies. No install. One file.

---

## What it costs (measured, not claimed)

`python3 bench/compare.py --scale 25` builds a 161-file, 15.7 MB engineering folder and
measures the output an agent would have to put into its context:

| approach | chars | ~tokens | can it tell which PDF is a scan? |
|---|---:|---:|---|
| `find . -type f` | 2,994 | 748 | no |
| `ls -lhR` | 7,226 | 1,806 | no |
| `probe.py .` | **10,499** | **2,624** | **yes** |

**The map is not free** — it costs about 1,900 tokens more than `find`. What those tokens buy:

```
whole folder into context : 15,762 KiB ~ 4,035,131 tokens   (does not fit in any window)
largest single file       :  1,800 KiB ~   460,865 tokens   (a scanned drawing)
the probe map             :     10.3 KiB ~     2,624 tokens
```

**2,624 tokens to avoid reading 460,865 tokens of the wrong file.**

The other four questions in that table — sheet names, IFC entity counts, DXF layers, which
parser to reach for — `find` and `ls` cannot answer at any size.

---

## The four things it tells you that `ls` cannot

**1. Whether a PDF has a text layer at all**

```
drawings/A-101_floor_plan.pdf   7pp text
drawings/scan_bid_set.pdf      22pp no-font
```

`no-font` means the pages are images. No amount of `grep` will find a word in it; the agent
needs OCR or vision, and it should know that *before* spending an hour.

**2. What is inside a spreadsheet**

```
schedules/panel_schedule.xlsx  sheets: Panel Schedule[A1:H240], Feeders[A1:F88], Notes[A1:B4]
```

Sheet names and used ranges, decoded from `xl/workbook.xml` and `xl/worksheets/*.xml`
by hand — `openpyxl` is not available.

**3. What a CAD or BIM file actually contains**

```
models/site_plan.dxf    layers(6): A-WALL, C-ROAD, S-GRID, E-CABLE, 0, DEFPOINTS | LINE:120
models/building.ifc     IFC4 n=48211 | IFCWALL:8821 IFCCOLUMN:402 IFCSPACE:3120
```

DXF layer names and entity counts; IFC schema and the ten most common entity types.

**4. Which parsing tools the container actually has**

```bash
python3 probe.py caps
```
```
python 3.12 at /usr/local/bin/python3
commands: pdftotext, pdfinfo, unzip, file, jq, sqlite3, git
python modules: none (standard library only)
absent: tesseract, libreoffice
```

The `absent` line is the point. An agent that knows `tesseract` is missing will not plan an
OCR route it cannot take.

---

## Commands

```
probe.py map   [root] [--max-files N] [--chars N]   compact map of a folder (default)
probe.py sheet <xlsx> <name-or-index> [--rows N]    first rows of one worksheet
probe.py caps                                       which parsing tools exist here
```

A bare path is `map`:

```bash
python3 probe.py ./project --chars 8000
```

`sheet` accepts a 1-based index or a case-insensitive part of the sheet name:

```bash
python3 probe.py sheet schedules/panel_schedule.xlsx "panel"
```
```
sheet 'Panel Schedule': first 25 rows, columns left to right
r1: A=Panel | B=Circuit | C=Breaker | D=Load kVA | E=Phase | F=AWG | G=Conduit | H=Notes
r2: A=DP-1 | B=1 | C=20 | D=4.8 | E=A | F=12 | G=3/4 | H=AHU-1
r3: A=DP-1 | B=3 | C=20 | D=4.8 | E=B | F=12 | G=3/4 | H=AHU-2
```

Without this, reading a spreadsheet means shipping the whole xlsx into the context as
compressed binary, or writing throwaway XML parsing code on every task.

---

## Formats understood

| Format | What is reported |
|---|---|
| `.pdf` | page count, text layer, image count, **effective scan DPI**, lossy/lossless, encryption |
| `.xlsx` / `.xlsm` | sheet names with used ranges; `sheet` prints cell values |
| `.docx` | paragraph count, table count, first text |
| `.pptx` | slide count |
| `.dxf` | layer names, entity type counts |
| `.ifc` | schema (IFC2X3/IFC4), total entities, top-10 types |
| `.csv` / `.tsv` | row and column count, header names |
| text formats | line count, first non-blank line |
| `.zip` | member names |

Anything else is listed with its size and nothing more.

---

## Use it from Python

```python
import probe

print(probe.survey("/path/to/project", max_files=400, chars=12000))
print(probe.sheet_rows("book.xlsx", "Feeders", rows=10))
print(probe.caps())
```

The map is a plain string, safe to put in a prompt. It is cut at `chars` with an explicit
marker rather than silently truncated.

---

## Limits (stated, not hidden)

- **Text-layer PDFs are counted, not extracted.** Page count comes from counting `/Type /Page`
  objects; extracting the text itself needs a real parser. `probe.py caps` tells you whether
  `pdftotext` is around for that.
- **DXF is parsed as text.** Binary DXF is reported as `not-dxf`.
- **`.xls` (old binary) is not read**, only `.xlsx`/`.xlsm`.
- **No OCR.** `no-font` PDFs are flagged, not solved — but a scan now also reports its
  effective DPI and whether its images are lossy. That is the number worth reading: measured
  on a real engine, OCR confidence does **not** separate 68%-accurate output from
  97%-accurate output (0.976 vs 0.978), while capture resolution and compression quality do.
  A lossy scan below 150 dpi is flagged `LOW-RES`, where engines start dropping whole words.
- **Encrypted PDFs** are flagged `ENCRYPTED` and their page count may be wrong.

---

## Tests

```bash
python3 fixtures.py /tmp/fixtures      # builds the synthetic files
python3 probe.py /tmp/fixtures
```

The fixtures are generated by the standard library too, so the test suite runs anywhere
Python does, with no downloads.

---

## License

Apache-2.0.
