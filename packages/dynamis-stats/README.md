# DynamisStats

`dynamis-stats` is the shared statistical library for the Dynamis applications. The core is pure Python with no dependencies. Contrasts and selected intervals use the pinned optional `inference` runtime (NumPy and SciPy). The package starts no service or worker, and it does not depend on the DynamisScience desktop app.

Products keep responsibility for measurement eligibility, rights, identity, disclosure, replay of old results and domain policy.

## Use it

Inside a Python process, resolve a versioned reference and call the kernel:

```python
from dynamis_stats.registry import REGISTRY

reference = {"schema_version": "dynamis-stats/local-1", "method": "reliability.icc.agreement.point",
             "method_version": "1.0.0", "policy": "agreement", "units": ["kg"]}
REGISTRY.capability(reference)   # status, reason, and any output withheld without the optional runtime
result = REGISTRY.bind(reference)([[50, 52], [60, 59], [71, 73], [80, 82]])
```

Across a process or language boundary, send strict JSON to `contracts.evaluate`:

```python
from dynamis_stats.contracts import evaluate

evaluate({"schema_version": "dynamis-stats/request-1", "reference": reference,
          "inputs": {"values": [[50, 52], [60, 59], [71, 73], [80, 82]]}})
```

The result has `status` `ok` or `refused`. A refusal carries a stable `code` and a message for people, never a partial value. Every returned number is finite. [`fixtures/envelope.schema.json`](fixtures/envelope.schema.json) defines both envelopes.

## What the catalogue says

`contracts.contracts()` returns one entry per stable method: estimand, unit policy, independent unit, minimum data, assumptions, missing-data rule, arguments and defaults, outputs, uncertainty, diagnostics and reference. The same document ships as `fixtures/contracts-0.2.0.json`.

Each method belongs to one category, and these are never interchangeable: `description`, `training_variability`, `measurement_error`, `simulation_uncertainty`, `experimental_inference`.

Four states are reported separately:

| State | Meaning today |
| --- | --- |
| Runtime | Whether the default call runs in the core or needs the inference runtime |
| Numerical | Checked against independent R and 256-bit Julia values within recorded tolerances |
| Scientific | Candidate. Independent human approval is pending |
| Empirical | Not established for any method |

`dynamis_stats.research` holds eight experimental methods in a separate, opt-in catalogue. They are absent from `REGISTRY` and `evaluate`, and may change without a migration path.

## Known limits

- Repeated-measures limits of agreement and Deming regression return no confidence interval.
- The two-way agreement ICC interval uses an approximate denominator df. It is refused when it would exclude its own estimate, and its bounds are not truncated.
- Nominal 95% intervals are approximate in small samples. [`references/coverage.json`](references/coverage.json) records simulated coverage for each one.
- Values whose spread cannot be told apart from binary64 rounding are treated as constant.

## Verify

```
python -m pytest packages/dynamis-stats/tests
Rscript packages/dynamis-stats/references/reference.R data.txt r.tsv
julia packages/dynamis-stats/references/reference.jl julia.tsv
python packages/dynamis-stats/references/coverage.py coverage.json
```

Tolerances are fixed in `references/tolerances.json`. Tests that need the inference runtime skip when it is absent, so run the suite once with and once without it.

## Build and install offline

`python packages/dynamis-stats/build_offline.py <existing private directory>` needs a committed tree, Python 3.12, setuptools 84.2.1 and uv. It writes the wheel, licence, lock, fixtures and `build-receipt.json`. The wheel depends only on package content, so Windows and Linux builds of the same content have the same SHA-256.

`python packages/dynamis-stats/verify_install.py <that directory> --previous <old wheel>` installs into a new environment without network access, runs the consumer vectors, rolls back, upgrades again and records time and memory. Add `--wheelhouse` to include the inference runtime.

`inference.lock.txt` pins exact NumPy and SciPy wheels for CPython 3.12 on x86-64 Windows and glibc Linux. Third-party wheels are not redistributed here. A tested wheel does not authorize publication. See [`COMPATIBILITY.md`](COMPATIBILITY.md) before upgrading.
