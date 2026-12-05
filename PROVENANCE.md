# Provenance and release boundaries

## Starting material

The initial package was prepared from a read-only review of the owner's local AI Trader research collection. The reviewed evidence included:

- `community_result_audit.py`: per-trade net statistics, information/signal/entry/exit ordering, and overlap checks.
- `community_strict_validation.py`: stricter event-order assertions, complete-candle availability, session reset and missing-candle considerations.
- Saved v100 run manifests and audits: source/model/input fingerprints, declared test settings, signed costs, native-report reconciliation, and holding-duration groups.
- A v104 campaign-ownership audit and v112 research protocol: campaign identity, ownership and explicitly limited research claims.

These references document conceptual origins. They are not bundled dependencies or a claim that every historical experiment passed those checks. No account identifiers, original trade ledgers, private model weights, historical market datasets, proprietary compiled EAs, third-party source trees, or machine-specific paths are included.

## What was packaged

The distributed Python implementation was written for this release using the standard library, with explicit input contracts and independent synthetic tests. The general accounting and event-order ideas come from the reviewed research. The standalone command-line interface, HTML table reader, reusable review flags, JSONL registration/verification interface and synthetic fixtures were prepared during packaging.

This is a clean implementation, not a verbatim export of the old scripts. It does not reproduce the original strategies, their training procedures, MT5 execution engines or performance claims. Setup reuse and timing flags are review heuristics added to make the existing research concerns inspectable; they are not a verified extraction of an existing intent classifier.

## Data and licensing

Both sample CSV ledgers and the HTML fixture were invented for this repository. They contain no real trading records and may be redistributed under the repository's MIT license. No rights to external broker data, third-party code, EAs or the broader research archive are granted by this release.

## Verification boundary

Automated tests run offline against synthetic fixtures. A native local MT5 HTML report was read to check summary compatibility, without distributing it or rerunning its backtest. Historical strategy performance, causal feature construction, training leakage, live order behavior and repeatability of the full private research collection have not been validated by this package.
