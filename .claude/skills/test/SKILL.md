---
name: test
description: Run the crypto_hft test suite (tests/, unittest.TestCase via pytest) and summarize failures. Use when asked to run tests, check if tests pass, or verify a change didn't break anything.
---

Run:

```
python -m pytest tests/ -v
```

All test files use `unittest.TestCase` but are invoked through pytest. If a test is skipped due to
`unittest.skipIf` (missing app modules like `config`, `pandas`, or strategy classes), note that
explicitly — it means the import failed, not that the behavior was verified.

Summarize: pass/fail count, and for each failure the test name, assertion message, and the
file/line it points to. Do not just paste raw pytest output — read it and report what actually broke.
