"""Automated checks for log parsing, reporting, filtering and exporting."""
import csv
import io
import tempfile
import unittest
from contextlib import redirect_stderr
from datetime import date
from pathlib import Path

from core import (
    build_report,
    filter_events,
    read_log,
    render_report,
    save_csv,
    parse_line,
)
from main import run, valid_day

class ParseTests(unittest.TestCase):
    def test_valid_line(self):
        event = parse_line("2026-11-23 10:01:02 | ERROR | api | Ошибка | с уточнением", 7)
        self.assertIsNotNone(event)
        self.assertEqual(event.message, "Ошибка | с уточнением")
        self.assertEqual(event.line_number, 7)

    def test_rejects_invalid_date(self):
        self.assertIsNone(parse_line("2026-02-30 10:01:02 | ERROR | api | Ошибка", 1))

    def test_rejects_unknown_level(self):
        self.assertIsNone(parse_line("2026-11-23 10:01:02 | TRACE | api | Ошибка", 1))

    def test_rejects_empty_message(self):
        self.assertIsNone(parse_line("2026-11-23 10:01:02 | INFO | api | ", 1))

    def test_rejects_service_with_spaces(self):
        self.assertIsNone(parse_line("2026-11-23 10:01:02 | INFO | my api | OK", 1))


class ReportsTests(unittest.TestCase):
    def setUp(self):
        self.data = read_log(Path(__file__).parent / "examples" / "demo.log")

    def test_sample_has_15_events_and_one_bad_line(self):
        self.assertEqual(len(self.data.events), 15)
        self.assertEqual(len(self.data.invalid_lines), 1)

    def test_counts_by_level(self):
        report = build_report(self.data.events)
        self.assertEqual(report.by_level["INFO"], 7)
        self.assertEqual(report.by_level["ERROR"], 4)
        self.assertEqual(report.by_level["CRITICAL"], 1)

    def test_common_error(self):
        report = build_report(self.data.events)
        self.assertEqual(report.top_errors[0], ("api: Таймаут при получении каталога", 3))

    def test_filter_by_service_and_level(self):
        selected = filter_events(self.data.events, levels={"ERROR"}, service="API")
        self.assertEqual(len(selected), 3)

    def test_filter_by_date_inclusive(self):
        selected = filter_events(self.data.events, since=date(2026, 11, 24), until=date(2026, 11, 24))
        self.assertEqual(len(selected), 7)

    def test_case_insensitive_search(self):
        selected = filter_events(self.data.events, phrase="ТАймаУт")
        self.assertEqual(len(selected), 3)

    def test_empty_selection(self):
        report = build_report(filter_events(self.data.events, service="unknown"))
        self.assertIn("событий не найдено", render_report(report))

    def test_export_csv_only_selected_events(self):
        with tempfile.TemporaryDirectory() as workdir:
            output = Path(workdir) / "result.csv"
            selected = filter_events(self.data.events, levels={"CRITICAL"})
            self.assertEqual(save_csv(selected, output), 1)
            with output.open("r", encoding="utf-8-sig", newline="") as source:
                rows = list(csv.DictReader(source))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["service"], "db")

    def test_missing_log_path_returns_error(self):
        with tempfile.TemporaryDirectory() as workdir:
            with redirect_stderr(io.StringIO()):
                self.assertEqual(run(["--file", str(Path(workdir) / "missing.log")]), 1)

    def test_bad_date_range_rejected(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                run(["--since", "2026-11-25", "--until", "2026-11-20"])

    def test_iso_date_check(self):
        self.assertEqual(valid_day("2026-11-23"), date(2026, 11, 23))


if __name__ == "__main__":
    unittest.main()
