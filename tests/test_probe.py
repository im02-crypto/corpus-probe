"""Tests for probe.py. Standard library only, no downloads, no network.

The fixtures come from ``fixtures.py``, which is also standard-library-only, so
this suite runs anywhere Python does.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import fixtures  # noqa: E402  (path set up above)
import probe  # noqa: E402


class ProbeTest(unittest.TestCase):
    """Builds one fixture folder for the whole class."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="probe-tests-")
        fixtures.build(cls.tmp)
        cls.map_text = probe.survey(cls.tmp, max_files=400, chars=20000)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_map_lists_types(self):
        self.assertIn("by type:", self.map_text)
        self.assertIn(".pdf", self.map_text)
        self.assertIn(".xlsx", self.map_text)

    def test_map_skips_dot_git(self):
        self.assertNotIn(".git", self.map_text)

    def test_pdf_text_layer_distinguished(self):
        self.assertIn("7pp text", self.map_text)
        self.assertIn("3pp no-font", self.map_text)

    def test_ifc_entity_counts(self):
        self.assertIn("IFC4", self.map_text)
        self.assertIn("WALL:88", self.map_text)

    def test_dxf_layers(self):
        self.assertIn("A-WALL", self.map_text)
        self.assertIn("S-GRID", self.map_text)
        self.assertIn("LINE:120", self.map_text)

    def test_xlsx_sheet_ranges(self):
        self.assertIn("Panel Schedule[A1:H240]", self.map_text)

    def test_docx_counts(self):
        self.assertIn("45par", self.map_text)
        self.assertIn("3tbl", self.map_text)

    def test_csv_header(self):
        self.assertIn("circuit, awg, length_ft, amps", self.map_text)

    def test_sheet_by_name_reads_shared_strings(self):
        out = probe.sheet_rows(
            os.path.join(self.tmp, "panel_schedule.xlsx"), "Panel Schedule"
        )
        self.assertIn("DP-1", out)
        self.assertIn("Breaker", out)
        self.assertIn("Chiller CH-1", out)

    def test_sheet_by_index(self):
        out = probe.sheet_rows(os.path.join(self.tmp, "panel_schedule.xlsx"), "2")
        self.assertIn("Feeder", out)
        self.assertIn("MSB", out)

    def test_sheet_fuzzy_name(self):
        out = probe.sheet_rows(os.path.join(self.tmp, "panel_schedule.xlsx"), "feed")
        self.assertIn("F-01", out)

    def test_sheet_empty_reported(self):
        out = probe.sheet_rows(os.path.join(self.tmp, "panel_schedule.xlsx"), "Notes")
        self.assertIn("appears empty", out)

    def test_sheet_missing_lists_names(self):
        out = probe.sheet_rows(os.path.join(self.tmp, "panel_schedule.xlsx"), "nope")
        self.assertIn("no sheet matching", out)
        self.assertIn("Feeders", out)

    def test_sheet_on_non_xlsx(self):
        out = probe.sheet_rows(os.path.join(self.tmp, "spec_section.txt"), "1")
        self.assertIn("not a readable xlsx", out)

    def test_caps_reports_python(self):
        out = probe.caps()
        self.assertIn("python", out)
        self.assertIn("commands:", out)

    def test_empty_dir(self):
        empty = tempfile.mkdtemp(prefix="probe-empty-")
        try:
            self.assertIn("no regular files", probe.survey(empty))
        finally:
            shutil.rmtree(empty, ignore_errors=True)

    def test_truncation_is_marked(self):
        short = probe.survey(self.tmp, max_files=400, chars=200)
        self.assertIn("map cut at 200 chars", short)

    def test_max_files_reports_truncation(self):
        out = probe.survey(self.tmp, max_files=2, chars=20000)
        self.assertIn("TRUNCATED at max-files", out)

    def test_cli_map_default(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "probe.py"), self.tmp, "--chars", "300"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("by type:", proc.stdout)

    def test_cli_caps(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "probe.py"), "caps"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("python", proc.stdout)


class ScanHintTest(unittest.TestCase):
    """The effective-DPI estimate, which is what decides if a scan is worth OCR.

    Built from the page box in points and the image in pixels, so it needs no
    imaging library and no OCR engine -- and unlike an engine's own confidence,
    it actually tracks whether the page carries enough resolution to read.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="probe-scan-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _make(self, name, **kw):
        path = os.path.join(self.tmp, name)
        fixtures.mk_scan_pdf(path, **kw)
        return path

    def test_reports_the_dpi_it_was_built_at(self):
        for dpi in (120, 150, 200, 300, 600):
            with self.subTest(dpi=dpi):
                info = probe.pdf_info(self._make("s%d.pdf" % dpi, dpi=dpi))
                self.assertIn("scan~%ddpi" % dpi, info)

    def test_low_resolution_is_flagged(self):
        self.assertIn("LOW-RES", probe.pdf_info(self._make("lo.pdf", dpi=120)))
        self.assertNotIn("LOW-RES", probe.pdf_info(self._make("hi.pdf", dpi=200)))

    def test_lossy_encoding_is_named(self):
        self.assertIn("jpeg", probe.pdf_info(self._make("j.pdf", dpi=200, jpeg=True)))
        self.assertNotIn("jpeg", probe.pdf_info(self._make("f.pdf", dpi=200, jpeg=False)))

    def test_scan_still_reports_pages_and_no_font(self):
        info = probe.pdf_info(self._make("s.pdf", dpi=200, pages=3))
        self.assertIn("3pp no-font", info)
        self.assertIn("3img", info)

    def test_no_dpi_without_images(self):
        path = os.path.join(self.tmp, "plain.pdf")
        fixtures.mk_pdf(path, pages=2)
        info = probe.pdf_info(path)
        self.assertIn("2pp text", info)
        self.assertNotIn("dpi", info)

    def test_missing_page_box_leaves_dpi_unknown(self):
        path = os.path.join(self.tmp, "nobox.pdf")
        with open(path, "wb") as fh:
            fh.write(b"%PDF-1.4\n")
            fh.write(b"1 0 obj << /Type /XObject /Subtype /Image /Width 100 /Height 100 >> endobj\n")
            fh.write(b"2 0 obj << /Type /Page /Parent 3 0 R >> endobj\n%%EOF\n")
        info = probe.pdf_info(path)
        self.assertIn("1img", info)
        self.assertNotIn("scan~", info)

    def test_scan_hint_on_garbage_returns_none(self):
        self.assertIsNone(probe.scan_hint(b"%PDF-1.4\nnothing here\n"))


if __name__ == "__main__":
    unittest.main()
