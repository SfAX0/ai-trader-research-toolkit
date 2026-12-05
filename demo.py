"""Run the bundled synthetic example without installing dependencies."""
import json
from datetime import datetime, timezone
from pathlib import Path

from ai_trader_toolkit import compare_reports, ledger_report, markdown_report
from ai_trader_toolkit import mt5_report, record_run, verify_run, write_json


def main():
    root = Path(__file__).resolve().parent
    output = root / "demo-output"
    output.mkdir(exist_ok=True)
    reports = []
    for name in ("sample_ledger", "sample_candidate"):
        report = ledger_report(root / f"{name}.csv", "USD")
        path = output / f"{name}.json"
        write_json(path, report)
        (output / f"{name}.md").write_text(markdown_report(report), encoding="utf-8")
        reports.append(path)
    write_json(output / "comparison.json", compare_reports(reports))
    write_json(output / "mt5-summary.json", mt5_report(root / "sample_mt5_report.html"))
    run_id = "synthetic-demo-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    registry = output / "experiments.jsonl"
    artifacts = [root / "sample_ledger.csv", root / "sample_candidate.csv", root / "ai_trader_toolkit.py"]
    record_run(registry, run_id, artifacts,
               {"currency": "USD", "rapid_seconds": 60, "reentry_seconds": 300},
               "Synthetic inputs only. Registration time is not proof of preregistration.")
    checked = verify_run(registry, run_id, root)
    write_json(output / "integrity-check.json", checked)
    print(json.dumps({"synthetic": True, "output_directory": str(output),
                      "baseline_net": ledger_report(root / "sample_ledger.csv", "USD")["summary"]["net"],
                      "artifact_hashes_match": checked["matches"]}, indent=2))


if __name__ == "__main__":
    main()
