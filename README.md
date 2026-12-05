# AI Trader Research Toolkit

Offline tools for checking trading research before trusting a result. Generate closed-trade reports, extract English MT5 tester summaries, flag repeated setups and fast round trips, check recorded event ordering, and keep experiment manifests with file hashes.

**Status: initial research release, v0.1.0.** This is a newly packaged implementation of reusable checks from an internal AI Trader research collection. It is not the full trading system. It contains no strategy models, private account history, broker credentials or proprietary EAs. All bundled data is synthetic.

## Run the example

Requires Python 3.10 or newer. No third-party runtime dependencies, network connection, broker account or MetaTrader installation are needed.

```sh
python demo.py
python -m unittest -v test_toolkit
```

The demo writes JSON reports, readable Markdown reports, a comparison, an extracted MT5 summary, an experiment registry, and a file-integrity check into `demo-output/`. Repeating the demo appends a new experiment entry. The report calculations are deterministic for the same inputs and thresholds; registry timestamps intentionally change.

Expected baseline: **5 closed trades, 2 wins, 2 losses, 1 breakeven, net 5.80 USD, 4 review flags, and no recorded timestamp violations**. These are invented examples, not strategy performance. The candidate ledger is also synthetic and demonstrates comparison only.

To install the optional command-line entry point:

```sh
python -m pip install .
ai-trader --help
```

All commands also work without installation as `python ai_trader_toolkit.py ...`.

## What is included

| Tool | What it does | What it does not establish |
| --- | --- | --- |
| `report` | Closed-trade accounting after costs, holding-time flags, setup reuse, event-time checks | Live profitability, equity drawdown, or whether a fast trade was wrong |
| `mt5-report` | Extracts recognized English summary cells from an MT5 HTML report | Independent verification of tester results or reconstruction of partial fills |
| `compare` | Shows reports together after currency, symbol and observed-window checks | Equal risk, equal test coverage, or a winning strategy |
| `register` | Appends a run ID, UTC registration time, parameters and artifact hashes | Tamper-proof records, authentic preregistration, or chronology of the underlying research |
| `verify` | Compares current artifact content with registered hashes | Authenticity of an editable registry or validity of the experiment |

## Closed-trade reports

```sh
python ai_trader_toolkit.py report sample_ledger.csv --currency USD --output demo-output/baseline.json --markdown demo-output/baseline.md --strict
python ai_trader_toolkit.py report sample_candidate.csv --currency USD --output demo-output/candidate.json --strict
python ai_trader_toolkit.py compare demo-output/baseline.json demo-output/candidate.json --output demo-output/comparison.json
```

Use **one row per fully closed position or research campaign**. Sum partial fills and partial exits into that row before importing. Raw MT5 deal exports are not this format. Open positions, account deposits, withdrawals and cross-currency ledgers must be handled separately.

Required CSV columns:

| Column | Contract |
| --- | --- |
| `trade_id` | Unique, non-empty position/campaign ID |
| `symbol` | Non-empty instrument identifier; keep broker symbol distinctions |
| `side` | `buy` or `sell` |
| `entry_time`, `exit_time` | ISO 8601 with `Z` or an explicit UTC offset |
| `profit` | Gross realized trading profit before the separate cost columns; plain decimal, no currency symbol or thousands separator |

Optional columns:

| Column | Contract |
| --- | --- |
| `commission`, `swap`, `fee` | Signed account-currency contributions; charges negative, credits positive; omitted/blank values are treated as zero |
| `available_time` | When the information used for a signal became available |
| `signal_time` | When the decision was made |
| `setup_id` | An identity for a specific setup/thesis, not a generic strategy name |

Net is `profit + commission + swap + fee`. Do not supply an already-net profit and then subtract the same costs again. The currency is explicitly supplied by the caller; the toolkit does not infer or convert it. Missing cost columns mean zero **assumed costs**, not verified zero broker charges. No equity drawdown or Sharpe ratio is inferred from a closed-position ledger.

### Review flags

- `rapid_round_trip`: holding duration of 0–60 seconds by default.
- `rapid_same_side_reentry`: entry within 0–300 seconds after the previous entry's exit for the same symbol and side. This checks consecutive entries, not every overlapping pair.
- `reused_setup_id`: another trade reuses the same non-empty setup identity for the same symbol and side. This can be legitimate scaling or an intended retry.

Change timing thresholds with `--rapid-seconds` and `--reentry-seconds`. These are retrospective review filters. They do not impose trading cooldowns or determine whether another entry has a valid reason. Missing setup IDs mean the identity-based check has incomplete coverage.

### Recorded chronology

Checks: `available_time <= signal_time <= entry_time <= exit_time`, including direct availability-to-entry ordering when a signal timestamp is missing. All timestamps are compared in UTC. Missing availability/signal timestamps produce `incomplete`, never a full pass. With `--strict`, violations **or** incomplete coverage return exit code 2 after writing the report. Invalid inputs return exit code 1. Normal report mode writes findings and returns 0 even when findings exist.

This cannot detect incorrectly constructed features, revised historical posts, contaminated training data, or fabricated timestamps. Those require independent source evidence and additional tests. It is not a general future-data leakage detector.

## Read an MT5 tester summary

```sh
python ai_trader_toolkit.py mt5-report sample_mt5_report.html --output demo-output/mt5-summary.json
```

Accepts UTF-8 and UTF-16 HTML with recognized English table labels. Values are preserved verbatim to avoid guessing decimal conventions. Unsupported layouts/languages are not normalized. The synthetic fixture checks table extraction; a local native report was also used during development, but is not distributed. Extraction is separate from the normalized CSV calculation, and the tool does not automatically reconcile those two sources.

## Register and verify experiments

```sh
python ai_trader_toolkit.py register --registry demo-output/experiments.jsonl --run-id example-v1 --artifact sample_ledger.csv --artifact ai_trader_toolkit.py --notes "Synthetic example"
python ai_trader_toolkit.py verify --registry demo-output/experiments.jsonl --run-id example-v1 --artifact-dir .
```

Use a fresh `--run-id` each time. Duplicate IDs are rejected rather than overwritten. `--parameters path/to/parameters.json` adds a JSON object of declared settings. Registration stores artifact basenames, sizes and SHA-256 hashes; it does not store their contents or absolute paths. Artifact basenames must be unique. Verification expects them in one supplied directory. Exit code 2 means an artifact is missing or changed.

This is a local, single-writer JSONL journal. External locking is needed for concurrent writers. Registration time is the time this command ran, not evidence that the hypothesis preceded the results. Store registries with version control and independent review if you need an audit trail. Check notes, parameters and filenames before publishing them; these are caller-supplied text.

## Compare fairly

By default comparisons reject different currencies, symbol sets and first-entry/last-exit windows. `--allow-different-windows` permits a clearly labeled descriptive comparison. Even matching observed trade windows do not prove matching tester start/end dates. Supply and review capital, lot sizes, risk settings, costs, broker data and test coverage separately. Reports preserve chronology status in comparison rows, and no automatic winner is selected.

## Development and contribution

```sh
python -m unittest -v test_toolkit
```

Tests cover signed costs, net profit, profit factor without losses, timestamp offsets, missing/future timestamps, negative holding time, duplicate IDs, MT5 summary encodings, incompatible comparisons, registry history and changed artifacts. See `PROVENANCE.md` for the distinction between prior research concepts and this release, and `CONTRIBUTING.md` for useful next steps.

MIT licensed. Research software only; it does not place orders or recommend trades.
