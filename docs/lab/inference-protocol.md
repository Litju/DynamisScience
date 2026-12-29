# Advanced inference protocol 1

Written before any confirmation seed is evaluated. Development seeds start at 2300000 and confirmation seeds at 2400000. No threshold or method choice may use a confirmation seed.

* **Aim.** Check the stated error rates of `interrupted`, `bayesian_persons`, `missing_outcomes`, `response_spread` and the registered blocked and factorial designs in the mechanisms listed here.
* **Mechanisms.**
  * `series_0`, `series_4`, `series_7`: 40 equally spaced values, change after 20, jump 1, slope change 0.05, normal errors of SD 1 with neighbour correlation 0, 0.4 and 0.7.
  * `calibration`: simulation-based calibration. All unknowns are drawn from the stated priors (group mean 100, SD 20; SD between persons half-normal 10; SD of a test half-normal 5), then 12 persons with 1 to 5 tests each. The posterior probability below the true value must be uniform.
  * `missing`: 40 persons per group, first test known, outcome missing with a probability that rises with a low first test (about 25%), true difference 2.
  * `spread`: 30 persons per group, change SD 2 without treatment and 2.5 with it, so the true response SD is 1.5.
  * `blocked`: 24 persons in 4 blocks of 6 with block SD 3, error SD 2, effect 1.5.
  * `factorial`: 32 persons in 4 blocks of 8, two factors, effects 1 and 0, interaction 0.5, error SD 2.
* **Performance.** Coverage of 95% ranges with its Monte Carlo SE. For `calibration`, coverage of the 95% and 50% ranges and the Kolmogorov-Smirnov distance from uniform. Refusals stay in the denominator as misses.
* **Size.** 2000 replicates per mechanism.
* **Acceptance.** Coverage of 95% ranges from 0.93 to 0.97, and of 50% ranges from 0.46 to 0.54. Kolmogorov-Smirnov distance below 0.0436 (the 0.1% limit for 2000). Refusals at most 1%. A miss is kept, reported and written into the method's restriction.

These are synthetic mechanisms. They say nothing about real athletes.
