# Conditional grid study results

All 1,024 panels specified in [the protocol](conditional-grid-protocol.md) computed without refusal or error. [Per-world receipts](conditional-grid-results.jsonl) include Wilson intervals, median widths and paired misses. Run `python -m scripts.qualify_grid` from services/science.

| Panel type | Multiplier covered / 256 | Gaussian grid covered / 256 |
|---|---:|---:|
| Smooth Gaussian |239|256|
| Independent Gaussian |213|241|
| Independent Gaussian, two groups |243|256|
| Centered lognormal stress |1|14|

The multiplier band failed the independent-point screen. Retain its estimates as exploratory even when alignment visibly reduces spread. The separate t limits passed the three Gaussian screens at a cost in precision. In two groups median width increased from 4.71 to 8.28. The grid guarantee follows from marginal t pivots and the union bound under the declared assumptions. It does not depend on passing the simulation. Neither procedure supports inference for the skewed world. Do not apply the Gaussian option to such data.

These experiments isolate the conditional band calculation. They do not test population registration error, continuous extrema between samples or predictive coverage on new individuals. Timing sensitivity is a separate descriptive envelope. Archived results retain their original wording and bytes. Prior whole-curve claims should be read as exploratory, including when numerical replay agrees.
