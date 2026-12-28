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

An ok result establishes numerical execution only. Read qualification.intervals by result path. Nominal bounds have no independent approval. Withheld bounds are null. Refused requests have no result value. No method carries empirical validation. Use canonical.parse for raw input and verify the versioned evidence digest before consuming a stored result.

## What the catalogue says

`contracts.contracts()` returns one entry per stable method: estimand, unit policy, independent unit, minimum data, assumptions, missing-data rule, arguments and defaults, outputs, uncertainty, diagnostics and reference. The same document ships as `fixtures/contracts-0.3.0.json`.

Each method belongs to one category, and these are never interchangeable: `description`, `training_variability`, `measurement_error`, `simulation_uncertainty`, `experimental_inference`.

Four states are reported separately:

| State | Meaning today |
| --- | --- |
| Runtime | Whether the default call runs in the core or needs the inference runtime |
| Numerical | Lists the outputs checked in R within recorded tolerances. `separate` used another implementation. `formula` rewrote the published formula, which catches coding slips but not a wrong formula. An output in both lists was checked both ways. The lme4 ICC fits agree within 1e-5, the rest within the class in `references/tolerances.json`. Unlisted outputs have package tests only |
| Scientific | Candidate. Independent human approval is pending |
| Empirical | Not established for any method |

`dynamis_stats.research` holds eight experimental methods in a separate, opt-in catalogue. They are absent from `REGISTRY` and `evaluate`, and may change without a migration path.

## Known limits

- Repeated-measures limits of agreement and Deming regression return no confidence interval.
- The two-way agreement ICC interval uses an approximate denominator df. It is refused when it would exclude its own estimate, and its bounds are not truncated.
- The [current coverage study](references/coverage.json) retains the [historical designs and acceptance band](references/coverage-0.2.0.json). A fully withheld interval has null coverage and no pass. Two-occasion agreement ICC intervals and RMS intervals below 12 complete pairs are withheld. Difference-SD intervals invert the noncentral t distribution. See [restrictions and migration](COMPATIBILITY.md).
- `sem` from the agreement ICC is the residual SEM. It leaves out the shift between occasions, so a detectable change based on it does not cover that shift.
- When an output of `uncertainty.linear` is nearly but not exactly singular, passing it back in as an input can be refused as not symmetric.
- `limit_se_core` is defined for 95% limits only.
- Passing-Bablok leaves out pairs with equal reference values.
- Values whose spread is within 8 units in the last place of the largest value are treated as constant. This also refuses exact integers near 1e15 that differ by a few units, so subtract an offset first.
- `contrast.independent` slows down with many groups. Twelve groups of four took about 10 seconds.
- The signed-rank test compares the sizes of differences exactly. Ties that rounding breaks count as different sizes, so a change of unit can move its p value slightly.

## Verify

```
node --experimental-strip-types packages/dynamis-stats/fixtures/verify.ts
python -m pytest packages/dynamis-stats/tests
Rscript --vanilla packages/dynamis-stats/references/reference.R data.txt r.tsv
julia packages/dynamis-stats/references/reference.jl julia.tsv
python packages/dynamis-stats/references/coverage.py coverage.json
python packages/dynamis-stats/references/parity.py <0.1.0 src directory>
```

Tests use pytest 8.4.2 and jsonschema 4.26.0. Tolerances are fixed in `references/tolerances.json`. Tests that need the inference runtime skip when it is absent, so run the suite once with and once without it.

## Build and install offline

`python packages/dynamis-stats/build_offline.py <existing private directory>` needs a committed tree, Python 3.12, setuptools 84.2.1 and uv. It writes the wheel, licence, lock, fixtures and `build-receipt.json`. The wheel depends only on package content, so Windows and Linux builds of the same content have the same SHA-256.

`python packages/dynamis-stats/verify_install.py <that directory> --previous <old wheel>` installs into a new environment without network access, runs the consumer vectors, rolls back, upgrades again and records time and memory. Add `--wheelhouse` to include the inference runtime.

`inference.lock.txt` pins exact NumPy and SciPy wheels for CPython 3.12 on x86-64 Windows and glibc Linux. Third-party wheels are not redistributed here. A tested wheel does not authorize publication. See [`COMPATIBILITY.md`](COMPATIBILITY.md) before upgrading.

## Licences

| Component | Needed for | Licence |
| --- | --- | --- |
| dynamis-stats | always | Proprietary, in the bundled `LICENSE` |
| NumPy 2.5.3 | inference | BSD-3-Clause, with 0BSD, MIT, Zlib and CC0-1.0 parts |
| SciPy 1.18.1 | inference | BSD-3-Clause |
| OpenBLAS, LAPACK and the GCC runtime inside those wheels | inference | BSD-3-Clause, BSD-3-Clause-Open-MPI, and GPL-3.0-or-later with the GCC runtime exception |
| setuptools 84.2.1 | build only | MIT |

The full texts are in each third-party wheel. Keep them when you redistribute a wheelhouse.
