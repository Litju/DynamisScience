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

## Confirmation result

Code frozen at `0a341b1` before the first confirmation seed. 2000 replicates each, no refusals. Monte Carlo SE at most 0.006, and 0.011 for 50% ranges.

| Mechanism | Coverage of 95% ranges | Verdict |
| --- | --- | --- |
| series_0 | jump 0.955, slope 0.961 | Pass |
| series_4 | jump 0.947, slope 0.963 | Pass |
| series_7 | jump 0.935, slope 0.948 | Pass |
| calibration | mean 0.945, between 0.942, within 0.949, person 0.949 | Pass |
| calibration, 50% ranges | 0.501, 0.494, 0.498, 0.506 | Pass |
| calibration, distance from uniform | 0.015, 0.037, 0.015, 0.024 (limit 0.0436) | Pass |
| missing | 0.948 | Pass |
| spread | 0.950 | Pass |
| blocked | **0.972** | **Miss, too wide** |
| factorial | first **0.975**, second **0.980**, interaction **0.972** | **Miss, too wide** |

The two misses are on the cautious side: robust (HC3) intervals are wider than needed in small blocks, which costs power but does not raise false alarms. The analysis now says so for blocked designs under 50 persons. The limits were not changed.

## Hidden cause, added afterwards

`hidden_cause` reports how strong an unmeasured cause must be to remove a link (Cinelli and Hazlett 2020). It needs no random study: the formula is an identity. The test compares it with the regression that does include the hidden cause, and the two agree to rounding. It never says whether such a cause exists.
