# Positive measurement hierarchy

## Prespecified checks

Use a positive, scientifically meaningful reference in the outcome unit. Model log(measurement/reference) with a Gaussian group mean prior and half-normal priors on the between-person and residual SDs. Report log-scale inference and transform quantiles monotonically. Do not exponentiate a mean and label it an arithmetic expectation. Refuse nonpositive values or missing physical units. Display held-out predictions for each person's geometric mean and include the change-of-variable term in the original-unit negative log density. Never use those observations for fitting.

Before execution fix seeds 438000 through 438063. Simulate 12 independent people with four tests each and hold out the last two people. Reference 100 N, group mean N(0,0.2²), between SD half-normal scale 0.12, residual SD half-normal scale 0.08. Use the continuous posterior CDF at the true group mean as a simulation-based calibration diagnostic. Report four equal bins, central 95% inclusion and held-out geometric mean coverage. Retain numerical refusals. Flag any bin beyond three binomial standard errors of 16. This small synthetic diagnostic cannot establish empirical qualification.

Compare posterior means and a held-out density against separate tensor quadrature with a dense covariance including shared population and person effects. Absolute error limits are 0.001 log units and 0.01 nats. Check that shifting held-out data does not change fitted results, and that transforming outcomes and reference by the same factor preserves log inference. Keep the original additive model and historical evidence available.

Methods follow the [Stan calibration guide](https://mc-stan.org/docs/stan-users-guide/simulation-based-calibration.html), [predictive checking guide](https://mc-stan.org/docs/stan-users-guide/posterior-predictive-checks.html) and [lognormal change of variable](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.lognorm.html). This is numerical integration, with no chains or Hamiltonian diagnostics.

## Observations

The [raw CDF values](positive-hierarchy-results.txt) give seed, posterior CDF of the group mean, and both unseen-person predictive CDFs. The grid support check accepted all 64 panels. Counts by quarter were 17, 18, 15 and 14, with no prespecified flags. The central 95% range included 64/64 true means and 125/128 held-out geometric means. These unusually high rates on a small ensemble merit a larger independent check. They do not justify a coverage guarantee. The test script exercises the numerical kernel and support gate for every panel, and the full analysis route for the reference seed. The independent covariance check and the scaling and partition invariance checks passed on the reference fixture.

Use the log ratio reference only for strictly positive ratio-scale outcomes. All input prior scales refer to log ratios, including the half-normal SD scales. The model is Gaussian and independent conditional on the latent levels in that space. The predictive median and bounds on the original scale integrate population and measurement uncertainty before transformation. The original-unit density is the log-ratio density divided by the observed geometric mean. Do not compare density scores across units. The additive option remains available by leaving the reference blank.
