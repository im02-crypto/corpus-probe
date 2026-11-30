"""Tests for probe.py. Standard library only, no downloads, no network.

The fixtures are built by running ``tests/make_fixtures.py``, which is also
standard-library-only, so this suite runs anywhere Python does.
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

import probe  # noqa: E402  (path set up above)


class ProbeTest(unittest.TestCase):
    """Builds one fixture folder for the whole class."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="probe-tests-")
        subprocess.run(
            [sys.executable, os.path.join(HERE, "make_fixtures.py"), cls.tmp],
            check=True,
            capture_output=True,
        )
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


if __name__ == "__main__":
    unittest.main()
