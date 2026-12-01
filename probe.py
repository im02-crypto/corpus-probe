"""Corpus probe: build a compact map of a project folder, standard library only.

This file is copied verbatim into the task container and run with the container's
own python3. It must therefore import nothing outside the standard library: the
task container has no internet access and its installed packages are unknown.

Usage inside the container:
    python3 /tmp/probe.py <root> [--max-files N] [--chars N]

The output is a compact map (one line per file) that fits in a few thousand
tokens, so an agent can see the shape of a 60-file engineering package before
deciding what to read in full.
"""

import argparse
import csv
import importlib.util
import io
import os
import re
import shutil
import stat
import sys
import zipfile

SKIP_DIRS = {
    ".git", "__pycache__", ".cache", "node_modules", ".venv", "venv",
    ".mypy_cache", ".pytest_cache", ".ipynb_checkpoints",
}
TEXT_EXT = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".yaml", ".yml", ".log", ".ini",
    ".cfg", ".toml", ".rst", ".xml", ".html", ".py", ".sh", ".sql",
}
BINARY_EXT = {
    ".pdf", ".docx", ".xlsx", ".xlsm", ".pptx", ".zip", ".dxf", ".dwg",
    ".ifc", ".rvt", ".dgn", ".png", ".jpg", ".jpeg", ".tif", ".tiff",
    ".gif", ".svg", ".doc", ".xls", ".eml", ".msg",
}


def human(n):
    """Formats a byte count in compact human units."""
    for unit in ("B", "K", "M", "G"):
        if n < 1024:
            return f"{n:.0f}{unit}"
        n /= 1024.0
    return f"{n:.0f}T"


def _page_box(blob):
    """Returns the first MediaBox as (width_pt, height_pt), or None."""
    m = re.search(
        rb"/MediaBox\s*\[\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s*\]",
        blob,
    )
    if not m:
        return None
    try:
        x0, y0, x1, y1 = (abs(float(g)) for g in m.groups())
    except ValueError:
        return None
    w, h = abs(x1 - x0), abs(y1 - y0)
    if w < 1.0 or h < 1.0:
        return None
    return w, h


def _image_size(blob):
    """Returns the first image object's (width_px, height_px), or None."""
    for pat in (
        rb"/Subtype\s*/Image[^>]*?/Width\s+(\d+)[^>]*?/Height\s+(\d+)",
        rb"/Width\s+(\d+)[^>]*?/Height\s+(\d+)[^>]*?/Subtype\s*/Image",
    ):
        m = re.search(pat, blob)
        if m:
            try:
                return int(m.group(1)), int(m.group(2))
            except ValueError:
                return None
    return None


def scan_hint(blob):
    """Estimates a scanned page's effective resolution from the bytes alone.

    A page box is in points (1/72 inch) and an embedded image is in pixels, so
    their ratio gives the DPI the page was captured at. This is the number that
    predicts whether OCR can read the file, which is why it is reported instead
    of a model score: measured on real engines, the confidence they return does
    not separate 68%-accurate output from 97%-accurate output, but this ratio
    does separate a 150 dpi capture from a 300 dpi one.
    """
    box = _page_box(blob)
    img = _image_size(blob)
    if not box or not img:
        return None
    (w_pt, h_pt), (w_px, h_px) = box, img
    dpi = (w_px * 72.0 / w_pt + h_px * 72.0 / h_pt) / 2.0
    return int(round(dpi))


def _lossy(blob):
    """True when the pages carry JPEG-encoded images rather than lossless ones."""
    return b"/DCTDecode" in blob


def pdf_info(path):
    """Returns page count and whether the PDF carries extractable text."""
    try:
        with open(path, "rb") as fh:
            blob = fh.read()
    except OSError as exc:
        return f"unreadable({type(exc).__name__})"
    pages = len(re.findall(rb"/Type\s*/Page[^s]", blob))
    encrypted = b"/Encrypt" in blob
    has_font = b"/Font" in blob
    images = len(re.findall(rb"/Subtype\s*/Image", blob))
    bits = [f"{pages or '?'}pp"]
    bits.append("text" if has_font else "no-font")
    if images:
        bits.append(f"{images}img")
        dpi = scan_hint(blob)
        if dpi:
            bits.append(f"scan~{dpi}dpi")
            # Below ~150 dpi a lossy capture is where OCR starts losing whole
            # words; above it, compression quality matters more than resolution.
            if dpi < 150:
                bits.append("LOW-RES")
        if _lossy(blob):
            bits.append("jpeg")
    if encrypted:
        bits.append("ENCRYPTED")
    return " ".join(bits)


def zip_names(path):
    """Lists member names of a zip-based container, or None if it is not one."""
    try:
        with zipfile.ZipFile(path) as zf:
            return zf.namelist()
    except (OSError, zipfile.BadZipFile):
        return None


def xlsx_info(path):
    """Returns sheet names with their used range sizes."""
    names = zip_names(path)
    if names is None:
        return "unreadable"
    try:
        zf = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile):
        return "unreadable"
    try:
        sheets = []
        wb = zf.read("xl/workbook.xml").decode("utf-8", "replace")
        for m in re.finditer(r'<sheet[^>]*name="([^"]+)"', wb):
            sheets.append(m.group(1))
        order = [n for n in names
                 if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
        dims = {}
        for n in order:
            xml = zf.read(n).decode("utf-8", "replace")
            d = re.search(r'<dimension ref="([^"]+)"', xml)
            dims[n] = d.group(1) if d else "?"
        out = []
        for i, sname in enumerate(sheets):
            rng = dims.get(order[i], "?") if i < len(order) else "?"
            out.append(f"{sname}[{rng}]")
        return "sheets: " + ", ".join(out[:12])
    except (KeyError, OSError):
        return "no-workbook"
    finally:
        zf.close()


def docx_info(path):
    """Returns paragraph and table counts plus the first heading text."""
    if zip_names(path) is None:
        return "unreadable"
    try:
        zf = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile):
        return "unreadable"
    try:
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    except (KeyError, OSError):
        return "no-document"
    finally:
        zf.close()
    paras = len(re.findall(r"<w:p[ >]", xml))
    tables = len(re.findall(r"<w:tbl>", xml))
    text = " ".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml))
    head = re.sub(r"\s+", " ", text).strip()[:80]
    return f"{paras}par {tables}tbl | {head}"


def pptx_info(path):
    """Returns slide count."""
    names = zip_names(path)
    if names is None:
        return "unreadable"
    slides = [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]
    return f"{len(slides)} slides"


def dxf_info(path):
    """Returns the layer names declared in a DXF file."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            head = fh.read(4_000_000)
    except OSError as exc:
        return f"unreadable({type(exc).__name__})"
    if "SECTION" not in head and "ENTITIES" not in head:
        return "not-dxf"
    layers = []
    for m in re.finditer(r"\n\s*0\s*\r?\nLAYER\s*\r?\n\s*2\s*\r?\n([^\r\n]+)", head):
        name = m.group(1).strip()
        if name and name not in layers:
            layers.append(name)
    counts = {}
    for key in ("LINE", "LWPOLYLINE", "POLYLINE", "TEXT", "MTEXT", "INSERT",
                "CIRCLE", "ARC", "HATCH", "DIMENSION"):
        c = len(re.findall(rf"\n\s*0\s*\r?\n{key}\s*\r?\n", head))
        if c:
            counts[key] = c
    n_ent = " ".join(f"{k}:{v}" for k, v in sorted(counts.items()))
    return f"layers({len(layers)}): {', '.join(layers[:10])} | {n_ent}"


def ifc_info(path):
    """Returns entity type counts for an IFC (STEP) file."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            blob = fh.read(60_000_000)
    except OSError as exc:
        return f"unreadable({type(exc).__name__})"
    schema = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", blob)
    counts = {}
    for m in re.finditer(r"=\s*IFC([A-Z0-9]+)\s*\(", blob):
        counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:10]
    head = " ".join(f"{k}:{v}" for k, v in top)
    return f"{(schema.group(1) if schema else '?')} n={sum(counts.values())} | {head}"


def csv_info(path):
    """Returns row and column counts plus the header names."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
            sample = fh.read(200_000)
    except OSError as exc:
        return f"unreadable({type(exc).__name__})"
    lines = sample.count("\n")
    try:
        rows = list(csv.reader(io.StringIO(sample)))
    except csv.Error:
        return f"{lines}rows (csv error)"
    if not rows:
        return "empty"
    width = max(len(r) for r in rows[:200])
    return f"{lines}rows x{width} | hdr: {', '.join(rows[0][:8])}"


def text_info(path):
    """Returns line count and the first non-blank line."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            sample = fh.read(120_000)
    except OSError as exc:
        return f"unreadable({type(exc).__name__})"
    lines = sample.count("\n") + 1
    first = ""
    for ln in sample.splitlines():
        if ln.strip():
            first = ln.strip()[:90]
            break
    return f"{lines}L | {first}"


def describe(path, ext):
    """Dispatches to the reader for `ext`."""
    if ext == ".pdf":
        return pdf_info(path)
    if ext in (".xlsx", ".xlsm"):
        return xlsx_info(path)
    if ext == ".docx":
        return docx_info(path)
    if ext == ".pptx":
        return pptx_info(path)
    if ext == ".dxf":
        return dxf_info(path)
    if ext == ".ifc":
        return ifc_info(path)
    if ext in (".csv", ".tsv"):
        return csv_info(path)
    if ext in TEXT_EXT:
        return text_info(path)
    if ext == ".zip":
        names, zf = zip_names(path)
        if zf is None:
            return "unreadable"
        try:
            return f"zip[{len(names)}]: {', '.join(names[:6])}"
        finally:
            zf.close()
    return ""


def walk(root, max_files):
    """Yields (relpath, abspath, size) for regular files under `root`."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            ap = os.path.join(dirpath, name)
            try:
                st = os.lstat(ap)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            rel = os.path.relpath(ap, root)
            out.append((rel, ap, st.st_size))
            if len(out) >= max_files:
                return out, True
    return out, False


def survey(root, max_files=400, chars=12000):
    """Builds the compact map string for `root`."""
    files, truncated = walk(root, max_files)
    if not files:
        return f"no regular files under {root}"
    by_ext = {}
    for rel, ap, size in files:
        ext = os.path.splitext(rel)[1].lower()
        by_ext.setdefault(ext or "(none)", []).append((rel, ap, size))
    total = sum(s for _, _, s in files)
    lines = [
        f"{root}: {len(files)} files, {human(total)}"
        + (" [TRUNCATED at max-files]" if truncated else ""),
        "by type: " + ", ".join(
            f"{k or 'none'}x{len(v)}" for k, v in
            sorted(by_ext.items(), key=lambda kv: -len(kv[1]))
        ),
    ]
    for ext in sorted(by_ext, key=lambda e: -len(by_ext[e])):
        lines.append(f"\n## {ext} ({len(by_ext[ext])})")
        for rel, ap, size in by_ext[ext]:
            detail = ""
            if ext in BINARY_EXT or ext in (".csv", ".tsv") or ext in TEXT_EXT:
                try:
                    detail = describe(ap, ext)
                except Exception as exc:  # noqa: BLE001 - never fail the map
                    detail = f"error({type(exc).__name__})"
            if detail:
                lines.append(f"  {rel} [{human(size)}] {detail}")
            else:
                lines.append(f"  {rel} [{human(size)}]")
    text = "\n".join(lines)
    if len(text) > chars:
        text = text[:chars] + f"\n[... map cut at {chars} chars; {len(files)} files total]"
    return text


CAP_COMMANDS = (
    "pdftotext", "pdfinfo", "pdftoppm", "tesseract", "gs", "convert", "magick",
    "libreoffice", "soffice", "unzip", "file", "jq", "sqlite3", "python3",
    "pip3", "node", "npm", "git", "ifcopenshell", "IfcConvert", "ezdxf",
    "dxf2svg", "osmctools", "pandoc",
)
CAP_MODULES = (
    "numpy", "pandas", "openpyxl", "xlrd", "pypdf", "PyPDF2", "fitz",
    "pdfplumber", "ezdxf", "ifcopenshell", "docx", "pptx", "PIL", "shapely",
    "lxml", "tabulate", "matplotlib", "reportlab", "WeasyPrint",
)


def caps():
    """Reports which parsing tools this container actually has.

    The point is to stop an agent from burning turns discovering that a library
    is missing: one call tells it what to reach for and what to plan around.
    """
    found_cmd = [c for c in CAP_COMMANDS if shutil.which(c)]
    found_mod = []
    for name in CAP_MODULES:
        try:
            if importlib.util.find_spec(name) is not None:
                found_mod.append(name)
        except (ImportError, ValueError):
            continue
    ver = "%d.%d" % sys.version_info[:2]
    lines = [
        f"python {ver} at {sys.executable}",
        "commands: " + (", ".join(found_cmd) if found_cmd else "none"),
        "python modules: "
        + (", ".join(found_mod) if found_mod else "none (standard library only)"),
    ]
    missing = [c for c in ("pdftotext", "tesseract", "libreoffice") if c not in found_cmd]
    if missing:
        lines.append("absent: " + ", ".join(missing))
    return "\n".join(lines)


def _shared_strings(zf, names):
    """Reads xl/sharedStrings.xml into a list of strings."""
    if "xl/sharedStrings.xml" not in names:
        return []
    xml = zf.read("xl/sharedStrings.xml").decode("utf-8", "replace")
    out = []
    for si in re.findall(r"<si>(.*?)</si>", xml, re.S):
        out.append("".join(re.findall(r"<t[^>]*>([^<]*)</t>", si)))
    return out


def sheet_rows(path, which, rows=25, cols=14):
    """Prints the first `rows` rows of one worksheet as `A=1 | B=name` lines.

    `which` is a 1-based index or a case-insensitive part of the sheet name.
    """
    names = zip_names(path)
    if names is None:
        return f"{path} is not a readable xlsx/xlsm archive"
    try:
        zf = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile):
        return f"{path} is not a readable xlsx/xlsm archive"
    try:
        wb = zf.read("xl/workbook.xml").decode("utf-8", "replace")
        sheets = re.findall(r'<sheet[^>]*name="([^"]+)"', wb)
        parts = [n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)]
        parts.sort(key=lambda n: int(re.search(r"sheet(\d+)\.xml", n).group(1)))
        idx = None
        if which.isdigit():
            idx = int(which) - 1
        elif which in sheets:
            idx = sheets.index(which)
        else:
            low = which.lower()
            for i, sname in enumerate(sheets):
                if low in sname.lower():
                    idx = i
                    break
        if idx is None:
            return f"no sheet matching {which!r}; sheets are: {', '.join(sheets)}"
        if idx < 0 or idx >= len(parts):
            return f"sheet {which!r} has no worksheet part; sheets are: {', '.join(sheets)}"
        xml = zf.read(parts[idx]).decode("utf-8", "replace")
        sst = _shared_strings(zf, names)
        out = [f"sheet {sheets[idx]!r}: first {rows} rows, columns left to right"]
        for rm in re.finditer(r'<row[^>]*\br="(\d+)"[^>]*>(.*?)</row>', xml, re.S):
            rn, body = rm.group(1), rm.group(2)
            cells = []
            for cm in re.finditer(
                r'<c\b[^>]*\br="([A-Z]+)\d+"([^>]*)>(.*?)</c>', body, re.S
            ):
                col, attrs, cbody = cm.group(1), cm.group(2), cm.group(3)
                v = re.search(r"<v>([^<]*)</v>", cbody)
                if v:
                    val = v.group(1)
                    if re.search(r'\bt="s"', attrs):
                        try:
                            val = sst[int(val)]
                        except (ValueError, IndexError):
                            pass
                else:
                    inline = re.search(r"<is>.*?<t[^>]*>([^<]*)</t>", cbody, re.S)
                    val = inline.group(1) if inline else ""
                val = val.replace("\n", " ").strip()
                if val:
                    cells.append(f"{col}={val}"
                                 if len(val) <= 60 else f"{col}={val[:57]}...")
            if cells:
                out.append(f"r{rn}: " + " | ".join(cells[:cols]))
            if len(out) > rows:
                break
        if len(out) == 1:
            return f"sheet {sheets[idx]!r} appears empty"
        return "\n".join(out)
    except (KeyError, OSError) as exc:
        return f"cannot read sheet: {type(exc).__name__}: {exc}"
    finally:
        zf.close()


def main(argv=None):
    """CLI entry point: `map`, `sheet`, or `caps`. A bare path means `map`."""
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] not in ("map", "sheet", "caps", "-h", "--help"):
        argv = ["map"] + argv
    if not argv:
        argv = ["map"]
    ap = argparse.ArgumentParser(prog="probe.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("map", help="compact map of a project folder")
    m.add_argument("root", nargs="?", default=".")
    m.add_argument("--max-files", type=int, default=400)
    m.add_argument("--chars", type=int, default=12000)
    s = sub.add_parser("sheet", help="first rows of one xlsx worksheet")
    s.add_argument("path")
    s.add_argument("which", nargs="?", default="1")
    s.add_argument("--rows", type=int, default=25)
    s.add_argument("--cols", type=int, default=14)
    sub.add_parser("caps", help="which parsing tools exist in this container")
    args = ap.parse_args(argv)
    if args.cmd == "caps":
        out = caps()
    elif args.cmd == "sheet":
        out = sheet_rows(args.path, args.which, args.rows, args.cols)
    else:
        out = survey(args.root, args.max_files, args.chars)
    sys.stdout.write(out + "\n")


def cli():
    """Console-script entry point (`corpus-probe` after pip install)."""
    main(sys.argv[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
