"""Behavioral and accounting tests; all inputs are synthetic."""
import contextlib
import csv
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import ai_trader_toolkit as toolkit

ROOT = Path(__file__).resolve().parent


class ToolkitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def ledger(self, changes=None):
        with (ROOT / "sample_ledger.csv").open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            fields, rows = reader.fieldnames, list(reader)
        if changes:
            changes(rows)
        path = self.directory / "ledger.csv"
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def report(self, changes=None):
        return toolkit.ledger_report(self.ledger(changes), "USD")

    def test_signed_costs_and_profit_factor(self):
        report = self.report()
        summary = report["summary"]
        self.assertEqual(Decimal(summary["net"]), Decimal("5.8"))
        self.assertEqual((summary["wins"], summary["losses"], summary["breakeven"]), (2, 2, 1))
        self.assertEqual(Decimal(summary["profit_factor"]), Decimal("12.8") / Decimal("7"))
        self.assertEqual(Decimal(summary["cost_components"]["commission"]), -4)

    def test_rapid_and_reused_setup_flags_are_specific(self):
        candidates = self.report()["review"]["candidates"]
        rapid = [r["trade_id"] for r in candidates if r["kind"] == "rapid_round_trip"]
        self.assertEqual(rapid, ["demo-1", "demo-2"])
        reused = [r for r in candidates if r["kind"] == "reused_setup_id"]
        self.assertEqual(len(reused), 1)
        self.assertEqual(reused[0]["trade_id"], "demo-2")
        self.assertFalse(reused[0]["overlapping"])
        self.assertEqual(len([r for r in candidates if r["kind"] == "rapid_same_side_reentry"]), 1)

    def test_reused_setup_is_scoped_to_symbol_and_side(self):
        report = self.report(lambda rows: rows[1].update(side="sell"))
        self.assertFalse(any(c["kind"] == "reused_setup_id" for c in report["review"]["candidates"]))

    def test_missing_setup_does_not_invent_duplicate_identity(self):
        report = self.report(lambda rows: [row.update(setup_id="") for row in rows])
        self.assertEqual(report["review"]["missing_setup_id_count"], 5)
        self.assertFalse(any(c["kind"] == "reused_setup_id" for c in report["review"]["candidates"]))

    def test_timestamps_with_offsets_compare_as_instants(self):
        report = self.report(lambda rows: rows[0].update(available_time="2026-01-05T11:59:00+02:00"))
        self.assertEqual(report["chronology"]["status"], "passed_recorded_timestamps")

    def test_future_information_fails_chronology(self):
        report = self.report(lambda rows: rows[0].update(available_time="2026-01-05T10:00:10Z"))
        self.assertEqual(report["chronology"]["status"], "failed")
        self.assertIn("available_time <= signal_time", [v["rule"] for v in report["chronology"]["violations"]])

    def test_missing_timestamps_are_incomplete_not_passed(self):
        report = self.report(lambda rows: rows[0].update(available_time="", signal_time=""))
        self.assertEqual(report["chronology"]["status"], "incomplete")
        self.assertEqual(report["chronology"]["incomplete_trade_ids"], ["demo-1"])

    def test_negative_duration_is_a_violation_not_rapid_churn(self):
        report = self.report(lambda rows: rows[0].update(exit_time="2026-01-05T09:00:00Z"))
        self.assertEqual(report["chronology"]["status"], "failed")
        self.assertFalse(any(c["kind"] == "rapid_round_trip" and c["trade_id"] == "demo-1"
                             for c in report["review"]["candidates"]))

    def test_duplicate_ids_are_rejected_instead_of_double_counted(self):
        with self.assertRaisesRegex(ValueError, "repeated trade_id"):
            self.report(lambda rows: rows[1].update(trade_id="demo-1"))

    def test_naive_times_rejected(self):
        with self.assertRaisesRegex(ValueError, "UTC offset"):
            self.report(lambda rows: rows[0].update(entry_time="2026-01-05T10:00:00"))

    def test_blank_profit_and_duplicate_headers_rejected(self):
        with self.assertRaisesRegex(ValueError, "profit must not be blank"):
            self.report(lambda rows: rows[0].update(profit=""))
        path = self.directory / "duplicate-header.csv"
        path.write_text("trade_id,symbol,side,entry_time,exit_time,profit,profit\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "column names must be unique"):
            toolkit.read_ledger(path)

    def test_bad_thresholds_and_empty_currency_rejected(self):
        path = self.ledger()
        for threshold in (-1, float("inf"), float("nan")):
            with self.subTest(threshold=threshold), self.assertRaises(ValueError):
                toolkit.ledger_report(path, "USD", rapid_seconds=threshold)
        with self.assertRaises(ValueError):
            toolkit.ledger_report(path, "")

    def test_nonfinite_numbers_rejected(self):
        for value in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.report(lambda rows: rows[0].update(profit=value))

    def test_no_losses_has_null_profit_factor(self):
        report = self.report(lambda rows: [r.update(profit="10", commission="0", fee="0") for r in rows])
        self.assertIsNone(report["summary"]["profit_factor"])
        json.dumps(report, allow_nan=False)

    def test_strict_cli_returns_nonzero_on_missing_times(self):
        path = self.ledger(lambda rows: rows[0].update(signal_time=""))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(toolkit.main(["report", str(path), "--currency", "USD", "--strict"]), 2)

    def test_empty_and_malformed_csv_rejected(self):
        path = self.directory / "bad.csv"
        for text in ("trade_id\n", "trade_id,symbol,side,entry_time,exit_time,profit\n", 
                     "trade_id,symbol,side,entry_time,exit_time,profit\na,XAUUSD,buy\n"):
            path.write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaises(ValueError):
                toolkit.read_ledger(path)

    def test_mt5_summary_utf8_utf16_and_nested_cells(self):
        original = (ROOT / "sample_mt5_report.html").read_text(encoding="utf-8")
        for encoding in ("utf-8", "utf-16", "utf-16-le"):
            path = self.directory / (encoding + ".html")
            path.write_bytes(original.replace("5.80", "<b>5.80</b>").encode(encoding))
            report = toolkit.mt5_report(path)
            self.assertEqual(report["reported_metrics"]["Total Net Profit"], "5.80")

    def test_unrecognized_and_conflicting_html_rejected(self):
        path = self.directory / "bad.html"
        for text in ("<p>not a tester report</p>",
                     "<table><tr><td>Total Trades:</td><td>5</td></tr><tr><td>Total Trades:</td><td>6</td></tr></table>"):
            path.write_text(text, encoding="utf-8")
            with self.subTest(text=text), self.assertRaises(ValueError):
                toolkit.mt5_report(path)

    def test_deal_table_headers_are_not_summary_values(self):
        path = self.directory / "native-shaped.html"
        html = (ROOT / "sample_mt5_report.html").read_text(encoding="utf-8")
        html += "<table><tr><td>Symbol</td><td>Type</td><td>Time</td></tr></table>"
        path.write_text(html, encoding="utf-8")
        self.assertEqual(toolkit.mt5_report(path)["reported_metrics"]["Symbol"], "XAUUSD")

    def comparison(self, other):
        paths = [self.directory / "a.json", self.directory / "b.json"]
        toolkit.write_json(paths[0], self.report())
        toolkit.write_json(paths[1], other)
        return paths

    def test_comparison_refuses_currency_and_symbol_mismatch(self):
        for field in ("currency", "symbols"):
            other = self.report()
            if field == "currency":
                other["currency"] = "EUR"
            else:
                other["summary"]["symbols"] = ["EURUSD"]
            with self.subTest(field=field), self.assertRaises(ValueError):
                toolkit.compare_reports(self.comparison(other))

    def test_comparison_requires_explicit_window_override(self):
        other = self.report()
        other["summary"]["last_exit"] = "2026-01-07T00:00:00+00:00"
        paths = self.comparison(other)
        with self.assertRaisesRegex(ValueError, "windows differ"):
            toolkit.compare_reports(paths)
        self.assertTrue(toolkit.compare_reports(paths, True)["different_observed_windows"])

    def test_manifest_appends_preserves_history_and_detects_mutation(self):
        registry = self.directory / "runs.jsonl"
        artifact = self.ledger()
        toolkit.record_run(registry, "run-a", [artifact], {"delay_ms": 250})
        first_line = registry.read_text(encoding="utf-8")
        toolkit.record_run(registry, "run-b", [artifact], {})
        self.assertTrue(registry.read_text(encoding="utf-8").startswith(first_line))
        self.assertTrue(toolkit.verify_run(registry, "run-a", self.directory)["matches"])
        with self.assertRaisesRegex(ValueError, "already registered"):
            toolkit.record_run(registry, "run-a", [artifact], {})
        artifact.write_text("changed", encoding="utf-8")
        self.assertFalse(toolkit.verify_run(registry, "run-a", self.directory)["matches"])

    def test_registry_without_final_newline_is_not_corrupted(self):
        registry = self.directory / "runs.jsonl"
        artifact = self.ledger()
        toolkit.record_run(registry, "a", [artifact], {})
        registry.write_text(registry.read_text(encoding="utf-8").rstrip(), encoding="utf-8")
        toolkit.record_run(registry, "b", [artifact], {})
        self.assertEqual(len([json.loads(line) for line in registry.read_text(encoding="utf-8").splitlines()]), 2)

    def test_manifest_rejects_path_escape(self):
        path = self.directory / "bad.jsonl"
        path.write_text(json.dumps({"run_id": "a", "artifacts": [{"name": "../outside", "sha256": "0"}]}) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            toolkit.verify_run(path, "a", self.directory)


if __name__ == "__main__":
    unittest.main()
