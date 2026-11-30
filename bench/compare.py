"""Compare three ways to look at a project folder before deciding what to read.

    python3 bench/compare.py [--scale 25]

Builds a folder of synthetic engineering files, then measures the output an
agent would have to put in its context for each approach:

    find .  -type f          every path, one per line
    ls -lhR                  every path with a size
    probe.py .               one line per file, carrying what the file contains

The two shell equivalents are reproduced in Python so the numbers are identical
on Windows, macOS and Linux. They are what those commands print, not a
strawman: `find` gives paths, `ls -R` gives paths and sizes, and neither can say
whether a PDF has a text layer.
"""

import argparse
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import fixtures  # noqa: E402
import probe  # noqa: E402


def find_like(root):
    """What `find . -type f` prints."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            out.append(os.path.relpath(full, root).replace(os.sep, "/"))
    return "\n".join(sorted(out))


def ls_like(root):
    """What `ls -lhR` prints: a header per directory, then name and size."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        rel = os.path.relpath(dirpath, root)
        out.append(f"./{rel}:" if rel != "." else ".:")
        for name in sorted(filenames):
            size = os.path.getsize(os.path.join(dirpath, name))
            out.append(f"-rw-r--r-- 1 user user {size:>8} {name}")
        out.append("")
    return "\n".join(out)


def timed(fn, *args):
    """Runs `fn` and returns (result, seconds)."""
    start = time.perf_counter()
    result = fn(*args)
    return result, time.perf_counter() - start


def main():
    """Builds the fixture, measures each approach, prints the comparison."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", type=int, default=25)
    args = ap.parse_args()

    root = tempfile.mkdtemp(prefix="probe-bench-")
    try:
        fixtures.build(root, scale=args.scale)
        total_files = sum(len(f) for _, _, f in os.walk(root))
        total_bytes = sum(
            os.path.getsize(os.path.join(d, f))
            for d, _, fs in os.walk(root)
            for f in fs
        )

        results = []
        for label, fn in (
            ("find . -type f", find_like),
            ("ls -lhR", ls_like),
            ("probe.py .", lambda r: probe.survey(r, max_files=400, chars=12000)),
        ):
            text, secs = timed(fn, root)
            results.append({
                "label": label,
                "chars": len(text),
                "lines": text.count("\n") + 1,
                "tokens": len(text) // 4,
                "secs": secs,
            })

        print(f"fixture: {total_files} files, {total_bytes / 1024:.0f} KiB\n")
        print(f"{'approach':<18}{'chars':>10}{'lines':>8}{'~tokens':>10}{'seconds':>10}")
        print("-" * 56)
        for r in results:
            print(
                f"{r['label']:<18}{r['chars']:>10}{r['lines']:>8}"
                f"{r['tokens']:>10}{r['secs']:>10.2f}"
            )

        print("\ncan the output answer these questions?")
        print("-" * 56)
        rows = [
            ("which PDFs are scans (no text layer)?", "no", "no", "yes"),
            ("which sheet names does each xlsx hold?", "no", "no", "yes"),
            ("how many walls does the IFC contain?", "no", "no", "yes"),
            ("which DXF layers are in the drawing?", "no", "no", "yes"),
            ("which parser should I reach for?", "no", "no", "caps"),
        ]
        print(f"{'question':<42}{'find':>6}{'ls':>5}{'probe':>7}")
        for q, a, b, c in rows:
            print(f"{q:<42}{a:>6}{b:>5}{c:>7}")

        # The map is not free. What it buys is not having to read the wrong file.
        biggest = max(
            (os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(root) for f in fs),
            default=0,
        )
        probe_tokens = results[2]["tokens"]
        print("\nwhat the map buys")
        print("-" * 56)
        print(f"whole folder into context : {total_bytes/1024:>8.0f} KiB "
              f"~{total_bytes//4:>9} tokens  (does not fit)")
        print(f"largest single file       : {biggest/1024:>8.0f} KiB "
              f"~{biggest//4:>9} tokens  (likely a scan)")
        print(f"the probe map             : {results[2]['chars']/1024:>8.1f} KiB "
              f"~{probe_tokens:>9} tokens  (names every file)")
        if biggest and probe_tokens:
            print(f"\nmap costs {probe_tokens} tokens and prevents reading "
                  f"{biggest/1024:.0f} KiB (~{biggest//4} tokens) of the wrong file.")
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
