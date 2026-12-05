"""Offline ledger reporting, review flags, chronology checks and run manifests.

Python 3.10+, standard library only. See README.md for the input contract.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path

__version__ = "0.1.0"
ZERO = Decimal("0")


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def number(value, field):
    try:
        result = Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValueError(f"{field}: expected a decimal number") from exc
    if not result.is_finite():
        raise ValueError(f"{field}: expected a finite number")
    return result


def timestamp(value, field):
    try:
        result = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"{field}: expected an ISO 8601 timestamp") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"{field}: include Z or an explicit UTC offset")
    return result.astimezone(timezone.utc)


def read_ledger(path):
    """Read closed positions/campaigns, never count partial deals as trades."""
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"trade_id", "symbol", "side", "entry_time", "exit_time", "profit"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("Ledger requires columns: " + ", ".join(sorted(required)))
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("CSV column names must be unique")
        trades, seen = [], set()
        for line, row in enumerate(reader, 2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"CSV row {line}: column count does not match header")
            row = {key: value.strip() for key, value in row.items()}
            trade_id = row["trade_id"]
            if not trade_id or trade_id in seen:
                raise ValueError(f"CSV row {line}: empty or repeated trade_id")
            seen.add(trade_id)
            if not row["symbol"] or row["side"].lower() not in {"buy", "sell"}:
                raise ValueError(f"CSV row {line}: symbol and side (buy/sell) required")
            row["side"] = row["side"].lower()
            if not row["profit"]:
                raise ValueError(f"CSV row {line}: profit must not be blank")
            for field in ("entry_time", "exit_time"):
                row[field] = timestamp(row[field], field)
            for field in ("available_time", "signal_time"):
                row[field] = timestamp(row[field], field) if row.get(field) else None
            for field in ("profit", "commission", "swap", "fee"):
                row[field] = number(row.get(field) or "0", field)
            row["net"] = sum((row[key] for key in ("profit", "commission", "swap", "fee")), ZERO)
            trades.append(row)
    if not trades:
        raise ValueError("Ledger contains no closed trades")
    return sorted(trades, key=lambda row: (row["entry_time"], row["trade_id"]))


def summarize(trades):
    net = [row["net"] for row in trades]
    positive = sum((value for value in net if value > 0), ZERO)
    negative = -sum((value for value in net if value < 0), ZERO)
    return {
        "closed_trades": len(trades),
        "wins": sum(value > 0 for value in net),
        "losses": sum(value < 0 for value in net),
        "breakeven": sum(value == 0 for value in net),
        "win_rate": sum(value > 0 for value in net) / len(trades),
        "gross_winning_net": str(positive),
        "gross_losing_net_absolute": str(negative),
        "net": str(sum(net, ZERO)),
        "profit_factor": str(positive / negative) if negative else None,
        "profit_factor_note": "Undefined when there are no losses" if not negative else None,
        "expectancy_per_trade": str(sum(net, ZERO) / len(trades)),
        "cost_components": {key: str(sum((r[key] for r in trades), ZERO))
                            for key in ("commission", "swap", "fee")},
        "first_entry": min(r["entry_time"] for r in trades).isoformat(),
        "last_exit": max(r["exit_time"] for r in trades).isoformat(),
        "symbols": sorted({r["symbol"] for r in trades}),
    }


def chronology(trades):
    violations, incomplete = [], []
    for row in trades:
        trade_id = row["trade_id"]
        if row["exit_time"] < row["entry_time"]:
            violations.append({"trade_id": trade_id, "rule": "entry_time <= exit_time"})
        if row["available_time"] is None or row["signal_time"] is None:
            incomplete.append(trade_id)
        if row["available_time"] is not None and row["signal_time"] is not None:
            if row["available_time"] > row["signal_time"]:
                violations.append({"trade_id": trade_id, "rule": "available_time <= signal_time"})
        if row["signal_time"] is not None and row["signal_time"] > row["entry_time"]:
            violations.append({"trade_id": trade_id, "rule": "signal_time <= entry_time"})
        # An available timestamp after entry is invalid even if signal time is absent.
        if row["available_time"] is not None and row["available_time"] > row["entry_time"]:
            violations.append({"trade_id": trade_id, "rule": "available_time <= entry_time"})
    return {
        "status": "failed" if violations else ("incomplete" if incomplete else "passed_recorded_timestamps"),
        "violation_count": len(violations), "violations": violations,
        "incomplete_trade_ids": incomplete,
        "scope": "Recorded event times only; does not prove causal features, training splits or source history.",
    }


def review_flags(trades, rapid_seconds=60, reentry_seconds=300):
    """Flag candidates; no cooldown, trading action or verdict about intent."""
    flags, last_by_side, last_by_setup = [], {}, {}
    for row in trades:
        trade_id = row["trade_id"]
        seconds = (row["exit_time"] - row["entry_time"]).total_seconds()
        if 0 <= seconds <= rapid_seconds:
            flags.append({"kind": "rapid_round_trip", "trade_id": trade_id,
                          "duration_seconds": seconds, "net": str(row["net"])})
        key = row["symbol"], row["side"]
        previous = last_by_side.get(key)
        if previous is not None:
            gap = (row["entry_time"] - previous["exit_time"]).total_seconds()
            if 0 <= gap <= reentry_seconds:
                flags.append({"kind": "rapid_same_side_reentry", "trade_id": trade_id,
                              "previous_trade_id": previous["trade_id"], "gap_seconds": gap})
        # Compare against the most recent entry, not a partially exited deal.
        last_by_side[key] = row
        if row.get("setup_id"):
            setup_key = key + (row["setup_id"],)
            previous = last_by_setup.get(setup_key)
            if previous is not None:
                flags.append({"kind": "reused_setup_id", "trade_id": trade_id,
                              "previous_trade_id": previous["trade_id"],
                              "overlapping": row["entry_time"] < previous["exit_time"]})
            last_by_setup[setup_key] = row
    return {
        "candidate_count": len(flags), "candidates": flags,
        "thresholds": {"rapid_seconds": rapid_seconds, "reentry_seconds": reentry_seconds},
        "missing_setup_id_count": sum(not r.get("setup_id") for r in trades),
        "interpretation": "Review candidates, not proven duplicate mistakes. Thresholds only flag history; they do not impose cooldowns.",
    }


def ledger_report(path, currency, rapid_seconds=60, reentry_seconds=300):
    if not currency.strip():
        raise ValueError("Currency must not be empty")
    for value in (rapid_seconds, reentry_seconds):
        if number(value, "review threshold") < 0:
            raise ValueError("Review thresholds must be non-negative")
    trades = read_ledger(path)
    return {
        "schema_version": 1, "toolkit_version": __version__, "kind": "closed_ledger_report",
        "source_sha256": sha256(path), "currency": currency,
        "summary": summarize(trades), "chronology": chronology(trades),
        "review": review_flags(trades, rapid_seconds, reentry_seconds),
        "limitations": ["Profit factor uses net per closed trade after signed cost components.",
                        "Closed-trade ledger does not establish equity drawdown, open risk or live performance."],
    }


class ReportTableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row, self.cell = None, None


MT5_LABELS = {
    "Expert", "Symbol", "Period", "Company", "Currency", "Initial Deposit", "Leverage",
    "History Quality", "Bars", "Ticks", "Total Net Profit", "Gross Profit", "Gross Loss",
    "Profit Factor", "Expected Payoff", "Sharpe Ratio", "Recovery Factor", "Total Trades",
    "Total Deals", "Balance Drawdown Absolute", "Balance Drawdown Maximal",
    "Balance Drawdown Relative", "Equity Drawdown Absolute", "Equity Drawdown Maximal",
    "Equity Drawdown Relative", "Profit Trades (% of total)", "Loss Trades (% of total)",
}


def mt5_report(path):
    raw = Path(path).read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        html = raw.decode("utf-16")
    elif b"\x00" in raw[:200]:
        html = raw.decode("utf-16-le")
    else:
        html = raw.decode("utf-8-sig")
    parser = ReportTableParser()
    parser.feed(html)
    metrics = {}
    for row in parser.rows:
        for index, cell in enumerate(row[:-1]):
            label = cell.rstrip(":").strip()
            # Summary labels end in a colon; deal-table column headers do not.
            if cell.endswith(":") and label in MT5_LABELS and row[index + 1]:
                value = row[index + 1]
                if label in metrics and metrics[label] != value:
                    raise ValueError(f"Conflicting MT5 summary values for {label}")
                metrics[label] = value
    if not {"Total Net Profit", "Total Trades"}.intersection(metrics):
        raise ValueError("No supported English MT5 tester summary found")
    return {"schema_version": 1, "kind": "mt5_summary", "toolkit_version": __version__,
            "source_sha256": sha256(path), "reported_metrics": metrics,
            "scope": "English table labels; values preserved verbatim. No trade reconstruction or independent performance verification."}


def compare_reports(paths, allow_different_windows=False):
    reports = [json.loads(Path(path).read_text(encoding="utf-8")) for path in paths]
    if len(reports) < 2:
        raise ValueError("Comparison requires at least two ledger reports")
    for report in reports:
        if report.get("kind") != "closed_ledger_report" or report.get("schema_version") != 1:
            raise ValueError("Comparison accepts toolkit closed-ledger reports only")
    if len({r["currency"] for r in reports}) != 1:
        raise ValueError("Cannot compare reports in different currencies")
    if len({tuple(r["summary"]["symbols"]) for r in reports}) != 1:
        raise ValueError("Cannot compare different symbol sets")
    windows = {(r["summary"]["first_entry"], r["summary"]["last_exit"]) for r in reports}
    if len(windows) != 1 and not allow_different_windows:
        raise ValueError("Observed trade windows differ; pass --allow-different-windows for a descriptive comparison")
    return {"schema_version": 1, "kind": "descriptive_comparison", "currency": reports[0]["currency"],
            "different_observed_windows": len(windows) != 1,
            "rows": [{"source_sha256": r["source_sha256"],
                      "chronology_status": r["chronology"]["status"], **r["summary"]} for r in reports],
            "limitations": ["Trade timestamps are observed activity, not declared test coverage.",
                            "No automatic ranking: lot size, capital, risk, costs and data quality may differ."]}


def record_run(registry, run_id, artifacts, parameters, notes=""):
    registry = Path(registry)
    existing = []
    if registry.exists():
        with registry.open(encoding="utf-8") as stream:
            existing = [json.loads(line) for line in stream if line.strip()]
    if any(row["run_id"] == run_id for row in existing):
        raise ValueError("run_id already registered; use a new ID to preserve history")
    if not run_id.strip():
        raise ValueError("run_id must not be empty")
    files = []
    names = set()
    for path in artifacts:
        path = Path(path)
        if path.name in names:
            raise ValueError("Artifact basenames must be unique")
        names.add(path.name)
        files.append({"name": path.name, "size_bytes": path.stat().st_size, "sha256": sha256(path)})
    if not files:
        raise ValueError("At least one artifact is required")
    row = {"schema_version": 1, "run_id": run_id,
           "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
           "toolkit_version": __version__, "parameters": parameters, "notes": notes,
           "artifacts": files}
    registry.parent.mkdir(parents=True, exist_ok=True)
    # Single writer: concurrent writes require external locking.
    with registry.open("a", encoding="utf-8", newline="\n") as stream:
        if registry.stat().st_size and not registry.read_bytes().endswith(b"\n"):
            stream.write("\n")
        stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")
    return row


def verify_run(registry, run_id, artifact_dir):
    rows = [json.loads(line) for line in Path(registry).read_text(encoding="utf-8").splitlines() if line.strip()]
    matches = [row for row in rows if row["run_id"] == run_id]
    if len(matches) != 1:
        raise ValueError("Expected exactly one matching run_id")
    checks = []
    base = Path(artifact_dir).resolve()
    for artifact in matches[0]["artifacts"]:
        path = (base / artifact["name"]).resolve()
        if path.parent != base:
            raise ValueError("Manifest artifact name must be a basename")
        checks.append({"name": artifact["name"],
                       "matches": path.is_file() and sha256(path) == artifact["sha256"]})
    return {"run_id": run_id, "matches": all(c["matches"] for c in checks), "artifacts": checks,
            "scope": "Content integrity only; a local JSONL registry is editable and not tamper-proof."}


def markdown_report(report):
    if report.get("kind") != "closed_ledger_report":
        raise ValueError("Markdown output currently supports ledger reports only")
    summary = report["summary"]
    lines = ["# Closed-trade research report", "", f"Currency: {report['currency']}", "",
             "| Metric | Value |", "| --- | ---: |"]
    for key in ("closed_trades", "wins", "losses", "breakeven", "net", "profit_factor", "expectancy_per_trade"):
        value = summary[key] if summary[key] is not None else "undefined"
        lines.append(f"| {key} | {value} |")
    lines += ["", f"Chronology: {report['chronology']['status']}",
              f"Review candidates: {report['review']['candidate_count']}", "",
              "See the JSON report for individual flags and missing timestamp coverage.", "",
              "Review flags do not establish faulty intent. Recorded chronology does not prove freedom from future-data leakage.",
              "Closed-trade totals do not measure equity drawdown or live performance."]
    return "\n".join(lines) + "\n"


def write_json(path, value):
    output = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if path:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(output, encoding="utf-8")
    else:
        print(output, end="")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    ledger = commands.add_parser("report", help="Analyze a normalized closed-trade CSV")
    ledger.add_argument("ledger")
    ledger.add_argument("--currency", required=True, help="Explicit account currency, e.g. USD")
    ledger.add_argument("--rapid-seconds", type=float, default=60)
    ledger.add_argument("--reentry-seconds", type=float, default=300)
    ledger.add_argument("--output")
    ledger.add_argument("--markdown")
    ledger.add_argument("--strict", action="store_true", help="Exit 2 for invalid OR incomplete chronology")
    mt5 = commands.add_parser("mt5-report", help="Extract an English MT5 HTML summary")
    mt5.add_argument("html")
    mt5.add_argument("--output")
    compare = commands.add_parser("compare", help="Describe comparable ledger reports")
    compare.add_argument("reports", nargs="+")
    compare.add_argument("--allow-different-windows", action="store_true")
    compare.add_argument("--output")
    register = commands.add_parser("register", help="Append an experiment manifest to JSONL")
    register.add_argument("--registry", required=True)
    register.add_argument("--run-id", required=True)
    register.add_argument("--artifact", action="append", required=True)
    register.add_argument("--parameters", help="Path to a JSON object")
    register.add_argument("--notes", default="")
    verify = commands.add_parser("verify", help="Check registered artifact hashes")
    verify.add_argument("--registry", required=True)
    verify.add_argument("--run-id", required=True)
    verify.add_argument("--artifact-dir", required=True)
    verify.add_argument("--output")
    args = parser.parse_args(argv)
    try:
        if args.command == "report":
            for key in ("rapid_seconds", "reentry_seconds"):
                number(getattr(args, key), key)
                if getattr(args, key) < 0:
                    raise ValueError("Review thresholds must be non-negative")
            result = ledger_report(args.ledger, args.currency, args.rapid_seconds, args.reentry_seconds)
            write_json(args.output, result)
            if args.markdown:
                Path(args.markdown).parent.mkdir(parents=True, exist_ok=True)
                Path(args.markdown).write_text(markdown_report(result), encoding="utf-8")
            return 2 if args.strict and result["chronology"]["status"] != "passed_recorded_timestamps" else 0
        if args.command == "mt5-report":
            result = mt5_report(args.html)
        elif args.command == "compare":
            result = compare_reports(args.reports, args.allow_different_windows)
        elif args.command == "register":
            parameters = json.loads(Path(args.parameters).read_text(encoding="utf-8")) if args.parameters else {}
            if not isinstance(parameters, dict):
                raise ValueError("Parameters must be a JSON object")
            result = record_run(args.registry, args.run_id, args.artifact, parameters, args.notes)
        else:
            result = verify_run(args.registry, args.run_id, args.artifact_dir)
        write_json(getattr(args, "output", None), result)
        return 2 if args.command == "verify" and not result["matches"] else 0
    except (ValueError, OSError, KeyError, TypeError, csv.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
