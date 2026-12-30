# General inference protocol 1

Written before any confirmation seed is evaluated. Development seeds are 2100000 to 2109999. Confirmation seeds are 2200000 to 2209999. No threshold or method choice may use a confirmation seed.

* **Aim.** Check that intervals and tests of `generalized`, `repeated_conditions`, `resample` and `random_effects` hold their stated error rates in the designs listed here. Agreement with a second implementation is a separate unit test.
* **Data-generating mechanisms.**
  * `binary`: 60 persons, 3 rows each, person intercept SD 0.8 on the logit scale, a person-level continuous term with no conditional effect. The target is the population-averaged log odds ratio, zero.
  * `count`: 60 persons, one row each, exposure time uniform 5 to 20, gamma-mixed Poisson counts (mixing variance 0.3), log rate ratio 0.3 per unit.
  * `conditions`: 14 persons, 4 conditions, person SD 2, error SDs 1, 1.5, 2 and 3, no condition effect.
  * `skewed`: two groups of 16 and 24 persons, exponential with equal means of 2 (one shifted), so the shapes and spreads differ while the means are equal.
  * `studies`: 12 studies, standard errors uniform 0.1 to 0.5, average effect 0.4, between-study SD 0.3.
* **Estimands.** Log odds ratio, log rate ratio, equality of condition means, difference in means, average effect and between-study SD.
* **Performance.** Coverage of the 95% interval, or rejection at 5%, with its Monte Carlo SE, mean width, mean bias, and refusals. A refusal stays in the denominator as a miss and is reported.
* **Size.** 2000 replicates per mechanism, so the Monte Carlo SE at 95% is 0.0049.
* **Acceptance.** Coverage from 0.93 to 0.97. Rejection from 0.03 to 0.07. Refusals at most 1%. A miss is kept, reported and written into the method's restriction.

These are synthetic designs. They say nothing about real athletes.

## Confirmation result

Code frozen at `bf92b5b` before the first confirmation seed. 2000 replicates each, no refusals.

| Mechanism | Coverage (MCSE) | Rejection at 5% (MCSE) | Bias | Verdict |
| --- | --- | --- | --- | --- |
| binary | 0.964 (0.004) | | -0.001 | Pass |
| count | 0.939 (0.005) | | -0.001 | Pass |
| conditions | | 0.0435 (0.005) | | Pass |
| skewed | **0.927** (0.006) | **0.0805** (0.006) | -0.012 | **Miss** |
| studies | 0.949 (0.005), spread 0.944 (0.005) | | 0.000 | Pass |

The miss stays. `resample` is not qualified for strongly skewed values in small groups. The method now says so whenever a group has fewer than 50 persons. The acceptance limits were not changed and no replacement was tuned on these seeds.
