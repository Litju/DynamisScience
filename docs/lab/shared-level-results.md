# RES-1077 | Conditional model comparison stress

Protocol e424c18 and comparison code 24e1532. Reproduce with the project Python from services/science using python tests/test_shared_level.py. The JSON lines retain all seeds, log Bayes factors, prior-weighted probabilities, grid changes and per-person forecasts. The experiment tests the registered scale directly. Half and double scale fits are separate application sensitivity checks.

| Truth | Scored panels | Brier score | Common NLL | Separate NLL | Mixture NLL | Common coverage | Separate coverage | Mixture coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Shared | 63/64 | 0.0724 ± 0.0151 | 0.348 ± 0.128 | 0.380 ± 0.126 | 0.358 ± 0.128 | 94.44 ± 1.54% | 97.62 ± 1.09% | 95.63 ± 1.45% |
| Heterogeneous | 64/64 | 0.0706 ± 0.0214 | 1.972 ± 0.146 | 1.771 ± 0.103 | 1.770 ± 0.104 | 85.55 ± 2.21% | 97.27 ± 0.98% | 96.88 ± 1.04% |

NLL measures mean negative log predictive density for four unseen person means per panel. Lower is better. Uncertainty is one Monte Carlo standard error across independent panels within a world, in percentage points for coverage. Prior-only Brier score is 0.25. The shared model alone missed nominal 95% coverage under heterogeneity. The mixture and separate scores are too close to claim superiority. Shared seed 641127 reached the between-person grid edge and was refused. The absolute log-evidence change across resolutions stayed below 0.000004 in retained panels. An independent recomputation from component densities, means and predictive CDFs matched all 508 mixture scores within 1e-10.

This checks the normal model under its own priors. It does not address non-normal noise, serial dependence, informative enrollment, multivariate responses or empirical transfer. The half-normal scale priors contribute their density constants to the comparison. The observed log evidence change measures grid sensitivity, without bounding error outside the grid.
