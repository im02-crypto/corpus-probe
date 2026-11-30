"""Generates tiny synthetic engineering files to exercise probe.py parsers."""

import os
import sys
import zipfile

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "probe-test")
os.makedirs(OUT, exist_ok=True)


def mk_xlsx(path, sheets, data=None):
    """Writes a minimal xlsx. `sheets` is {name: dimension}; `data` is {name: rows}."""
    data = data or {}
    sst = []

    def sidx(text):
        if text in sst:
            return sst.index(text)
        sst.append(text)
        return len(sst) - 1

    def colname(n):
        name, n = "", n + 1
        while n:
            n, r = divmod(n - 1, 26)
            name = chr(65 + r) + name
        return name

    ct = (
        '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/></Types>'
    )
    wb_parts = "".join(
        f'<sheet name="{nm}" sheetId="{i+1}" r:id="rId{i+1}"/>'
        for i, nm in enumerate(sheets)
    )
    wb = (
        '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{wb_parts}</sheets></workbook>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("xl/workbook.xml", wb)
        for i, (nm, dim) in enumerate(sheets.items(), start=1):
            rows_xml = []
            for ri, row in enumerate(data.get(nm, []), start=1):
                cells = []
                for ci, val in enumerate(row):
                    ref = f"{colname(ci)}{ri}"
                    if isinstance(val, (int, float)):
                        cells.append(f'<c r="{ref}"><v>{val}</v></c>')
                    else:
                        cells.append(f'<c r="{ref}" t="s"><v>{sidx(str(val))}</v></c>')
                rows_xml.append(f'<row r="{ri}">' + "".join(cells) + "</row>")
            xml = (
                '<?xml version="1.0"?><worksheet><dimension ref="%s"/>'
                "<sheetData>%s</sheetData></worksheet>" % (dim, "".join(rows_xml))
            )
            zf.writestr(f"xl/worksheets/sheet{i}.xml", xml)
        if sst:
            items = "".join(
                "<si><t>%s</t></si>" % t.replace("&", "&amp;").replace("<", "&lt;")
                for t in sst
            )
            zf.writestr(
                "xl/sharedStrings.xml",
                '<?xml version="1.0"?><sst count="%d" uniqueCount="%d">%s</sst>'
                % (len(sst), len(sst), items),
            )


def mk_docx(path, paras, tables=2):
    """Writes a minimal docx with `paras` paragraphs and `tables` tables."""
    body = "".join(
        f"<w:p><w:r><w:t>Paragraph {i} of the report</w:t></w:r></w:p>"
        for i in range(paras)
    )
    body += "<w:tbl>" * tables
    doc = (
        '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc)


def mk_pdf(path, pages, text=True):
    """Writes a tiny PDF with `pages` page objects."""
    objs = []
    for i in range(pages):
        objs.append(f"{i+3} 0 obj << /Type /Page /Parent 2 0 R >> endobj")
    font = "5 0 obj << /Type /Font /Subtype /Type1 >> endobj" if text else ""
    body = (
        "%%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n"
        "2 0 obj << /Type /Pages /Count %d >> endobj\n" % pages
        + "\n".join(objs) + "\n" + font + "\ntrailer << >>\n%%EOF\n"
    )
    with open(path, "w", encoding="latin-1") as fh:
        fh.write(body)


def mk_dxf(path, layers, lines):
    """Writes an ASCII DXF fragment with a layer table and LINE entities."""
    parts = ["0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nLAYER\n"]
    for name in layers:
        parts.append(f"0\nLAYER\n2\n{name}\n70\n0\n")
    parts.append("0\nENDTAB\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n")
    for _ in range(lines):
        parts.append("0\nLINE\n8\n0\n10\n0.0\n20\n0.0\n11\n1.0\n21\n1.0\n")
    parts.append("0\nENDSEC\n0\nEOF\n")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(parts))


def mk_ifc(path, counts):
    """Writes an IFC STEP file with `counts` = {ENTITY: n}."""
    head = (
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
    )
    lines, idx = [], 1
    for ent, n in counts.items():
        for _ in range(n):
            lines.append(f"#{idx}=IFC{ent}('x');")
            idx += 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(head + "\n".join(lines) + "\nENDSEC;\nEND-ISO-10303-21;\n")


mk_xlsx(
    os.path.join(OUT, "panel_schedule.xlsx"),
    {"Panel Schedule": "A1:H240", "Feeders": "A1:F88", "Notes": "A1:B4"},
    data={
        "Panel Schedule": [
            ["Panel", "Circuit", "Breaker", "Load kVA", "Phase", "AWG", "Conduit", "Notes"],
            ["DP-1", 1, 20, 4.8, "A", "12", "3/4", "AHU-1"],
            ["DP-1", 3, 20, 4.8, "B", "12", "3/4", "AHU-2"],
            ["DP-1", 5, 30, 7.2, "C", "10", "1", "Receptacle bank"],
            ["DP-2", 1, 60, 22.5, "A", "6", "1-1/4", "Chiller CH-1"],
        ],
        "Feeders": [
            ["Feeder", "From", "To", "Length ft", "Amps", "AWG"],
            ["F-01", "MSB", "DP-1", 145, 100, "1/0"],
            ["F-02", "MSB", "DP-2", 210, 200, "3/0"],
        ],
    },
)
mk_docx(os.path.join(OUT, "settlement_memo.docx"), paras=45, tables=3)
mk_pdf(os.path.join(OUT, "drawing_sheets.pdf"), pages=7)
mk_pdf(os.path.join(OUT, "scan_only.pdf"), pages=3, text=False)
mk_dxf(
    os.path.join(OUT, "site_plan.dxf"),
    ["A-WALL", "C-ROAD", "S-GRID", "E-CABLE", "0", "DEFPOINTS"],
    lines=120,
)
mk_ifc(
    os.path.join(OUT, "building.ifc"),
    {"WALL": 88, "SLAB": 12, "COLUMN": 40, "SPACE": 30, "PIPE": 15, "FURNITURE": 6},
)
with open(os.path.join(OUT, "cable_schedule.csv"), "w", encoding="utf-8") as fh:
    fh.write("circuit,awg,length_ft,amps\n")
    for i in range(32):
        fh.write(f"C-{i+1},{12 if i%2 else 10},{40+i*3},{20+i%15}\n")
with open(os.path.join(OUT, "spec_section.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n\nSection 26 05 19 - Low-Voltage Electrical Power Conductors\n")
    fh.write("Part 1 General\n1.1 Summary\n" + ("text line\n" * 80))
os.makedirs(os.path.join(OUT, ".git"), exist_ok=True)
with open(os.path.join(OUT, ".git", "HEAD"), "w") as fh:
    fh.write("ref: refs/heads/main\n")
print("wrote samples to", OUT)
