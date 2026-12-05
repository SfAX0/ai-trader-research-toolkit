# Contributing

Start by running `python demo.py` and `python -m unittest -v test_toolkit` with Python 3.10 or newer. Runtime code currently uses only the standard library.

Useful contributions:

- Sanitized or invented MT5 HTML fixtures for additional report layouts and languages, with expected extracted values.
- A deal-to-position importer that correctly accounts for partial exits, entry costs, netting reversals and open positions. This is not implemented in v0.1.0.
- Declared test-coverage and risk metadata for stricter comparisons.
- Feature-availability and train/test-boundary checks with explicit evidence contracts.
- More efficient setup-history checks for very large ledgers.

For a bug report, include the command, Python version, expected result, observed result, and a minimal synthetic input. Never post credentials, account numbers, private trading history or datasets you cannot redistribute.

Add a behavioral test when changing accounting, chronology or parsing. Keep partial fills distinct from complete trade/campaign outcomes. Describe any new assumption in the README. Avoid profitability claims based on synthetic examples or historical research alone.
