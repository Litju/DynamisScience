# Positive measurement hierarchy

## Prespecified checks

Use a positive, scientifically meaningful reference in the outcome unit. Model log(measurement/reference) with a Gaussian group mean prior and half-normal priors on the between-person and residual SDs. Report log-scale inference and transform quantiles monotonically. Do not exponentiate a mean and label it an arithmetic expectation. Refuse nonpositive values or missing physical units. Display held-out predictions for each person's geometric mean and include the change-of-variable term in the original-unit negative log density. Never use those observations for fitting.

Before execution fix seeds 438000 through 438063. Simulate 12 independent people with four tests each and hold out the last two people. Reference 100 N, group mean N(0,0.2²), between SD half-normal scale 0.12, residual SD half-normal scale 0.08. Use the continuous posterior CDF at the true group mean as a simulation-based calibration diagnostic. Report four equal bins, central 95% inclusion and held-out geometric mean coverage. Retain numerical refusals. Flag any bin beyond three binomial standard errors of 16. This small synthetic diagnostic cannot establish empirical qualification.

Compare posterior means and a held-out density against separate tensor quadrature with a dense covariance including shared population and person effects. Absolute error limits are 0.001 log units and 0.01 nats. Check that shifting held-out data does not change fitted results, and that transforming outcomes and reference by the same factor preserves log inference. Keep the original additive model and historical evidence available.

Methods follow the [Stan calibration guide](https://mc-stan.org/docs/stan-users-guide/simulation-based-calibration.html), [predictive checking guide](https://mc-stan.org/docs/stan-users-guide/posterior-predictive-checks.html) and [lognormal change of variable](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.lognorm.html). This is numerical integration, with no chains or Hamiltonian diagnostics.
