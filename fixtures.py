"""Synthetic engineering files, built with the standard library only.

Used by ``tests/test_probe.py`` and ``bench/compare.py``. Nothing here downloads
or imports anything outside the standard library, so the fixtures can be
rebuilt on any machine Python runs on.

    python3 fixtures.py /tmp/fixtures          # 8 files
    python3 fixtures.py /tmp/fixtures --scale 25   # ~200 files
"""

import argparse
import os
import zipfile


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


def mk_pdf(path, pages, text=True, padding_kb=0):
    """Writes a tiny PDF with `pages` page objects. `text=False` mimics a scan.

    `padding_kb` appends an inert comment so the file reaches a realistic size:
    a real drawing sheet is megabytes, and the cost of reading one into a
    context is the point of the benchmark.
    """
    objs = []
    for i in range(pages):
        objs.append(f"{i+3} 0 obj << /Type /Page /Parent 2 0 R >> endobj")
    font = "5 0 obj << /Type /Font /Subtype /Type1 >> endobj" if text else ""
    pad = ("%" + "x" * (padding_kb * 1024) + "\n") if padding_kb else ""
    body = (
        "%%PDF-1.4\n" + pad + "1 0 obj << /Type /Catalog >> endobj\n"
        "2 0 obj << /Type /Pages /Count %d >> endobj\n" % pages
        + "\n".join(objs) + "\n" + font + "\ntrailer << >>\n%%EOF\n"
    )
    with open(path, "w", encoding="latin-1") as fh:
        fh.write(body)


def mk_scan_pdf(path, dpi=200, pages=1, jpeg=True, size_pt=(595, 842)):
    """Writes a PDF whose pages are full-page images -- the shape a scanner makes.

    ``dpi`` is honoured exactly: the embedded image is sized so that the page box
    (in points) and the pixel dimensions agree on that resolution, which is what
    ``probe.scan_hint`` reconstructs back out of the bytes.

    Deliberately kept out of :func:`build`: the benchmark table in the README is
    measured against that folder, so adding files there would invalidate it.
    """
    w_pt, h_pt = size_pt
    w_px = int(round(w_pt / 72.0 * dpi))
    h_px = int(round(h_pt / 72.0 * dpi))
    filt = "/DCTDecode" if jpeg else "/FlateDecode"
    first_img = 4 + pages
    objs = [
        "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj",
        "2 0 obj << /Type /Pages /Count %d /Kids [%s] >> endobj"
        % (pages, " ".join("%d 0 R" % (i + 4) for i in range(pages))),
    ]
    for i in range(pages):
        objs.append(
            "%d 0 obj << /Type /Page /Parent 2 0 R "
            "/MediaBox [0 0 %s %s] "
            "/Resources << /XObject << /Im0 %d 0 R >> >> >> endobj"
            % (i + 4, w_pt, h_pt, first_img + i)
        )
    for i in range(pages):
        objs.append(
            "%d 0 obj << /Type /XObject /Subtype /Image "
            "/Width %d /Height %d /ColorSpace /DeviceGray "
            "/BitsPerComponent 8 /Filter %s /Length 0 >>\nstream\n\nendstream endobj"
            % (first_img + i, w_px, h_px, filt)
        )
    body = "%PDF-1.4\n" + "\n".join(objs) + "\ntrailer << >>\n%%EOF\n"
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
    head = "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n"
    lines, idx = [], 1
    for ent, n in counts.items():
        for _ in range(n):
            lines.append(f"#{idx}=IFC{ent}('x');")
            idx += 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(head + "\n".join(lines) + "\nENDSEC;\nEND-ISO-10303-21;\n")


def build(out_dir, scale=1):
    """Builds the fixture folder. `scale` adds `scale - 1` extra variants."""
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(os.path.join(out_dir, ".git"), exist_ok=True)
    with open(os.path.join(out_dir, ".git", "HEAD"), "w") as fh:
        fh.write("ref: refs/heads/main\n")

    mk_xlsx(
        os.path.join(out_dir, "panel_schedule.xlsx"),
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
    mk_docx(os.path.join(out_dir, "settlement_memo.docx"), paras=45, tables=3)
    mk_pdf(os.path.join(out_dir, "drawing_sheets.pdf"), pages=7, padding_kb=420)
    mk_pdf(os.path.join(out_dir, "scan_only.pdf"), pages=3, text=False, padding_kb=1800)
    mk_dxf(
        os.path.join(out_dir, "site_plan.dxf"),
        ["A-WALL", "C-ROAD", "S-GRID", "E-CABLE", "0", "DEFPOINTS"],
        lines=120,
    )
    mk_ifc(
        os.path.join(out_dir, "building.ifc"),
        {"WALL": 88, "SLAB": 12, "COLUMN": 40, "SPACE": 30, "PIPE": 15, "FURNITURE": 6},
    )
    with open(os.path.join(out_dir, "cable_schedule.csv"), "w", encoding="utf-8") as fh:
        fh.write("circuit,awg,length_ft,amps\n")
        for i in range(32):
            fh.write(f"C-{i+1},{12 if i%2 else 10},{40+i*3},{20+i%15}\n")
    with open(os.path.join(out_dir, "spec_section.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n\nSection 26 05 19 - Low-Voltage Electrical Power Conductors\n")
        fh.write("Part 1 General\n1.1 Summary\n" + ("text line\n" * 80))

    # Extra variants so a benchmark can build a folder of realistic size.
    for n in range(1, scale):
        d = os.path.join(out_dir, f"pkg-{n:03d}")
        os.makedirs(d, exist_ok=True)
        mk_pdf(os.path.join(d, "sheet.pdf"), pages=2 + n % 9, padding_kb=260)
        if n % 3 == 0:  # every third package holds a scanned sheet
            mk_pdf(os.path.join(d, "scan.pdf"), pages=2, text=False, padding_kb=900)
        mk_xlsx(os.path.join(d, "schedule.xlsx"), {"S1": "A1:D40", "S2": "A1:B9"})
        mk_dxf(os.path.join(d, "plan.dxf"), ["A-WALL", "S-GRID"], lines=10)
        mk_docx(os.path.join(d, "memo.docx"), paras=12, tables=1)
        with open(os.path.join(d, "takeoff.csv"), "w", encoding="utf-8") as fh:
            fh.write("item,qty,unit\n")
            for i in range(8):
                fh.write(f"item-{i},{i*3},ea\n")
        with open(os.path.join(d, "notes.txt"), "w", encoding="utf-8") as fh:
            fh.write(f"Package {n} notes\n" + ("line\n" * 20))
    return out_dir


def main():
    """CLI entry point."""
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir", nargs="?", default="probe-test")
    ap.add_argument("--scale", type=int, default=1)
    args = ap.parse_args()
    build(args.out_dir, args.scale)
    print("wrote fixtures to", args.out_dir)


if __name__ == "__main__":
    main()
