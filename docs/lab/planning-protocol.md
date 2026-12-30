# Planning protocol 1

Written before any confirmation seed is evaluated. Development seeds start at 2900000 and confirmation seeds at 3000000. No threshold or method choice may use a confirmation seed.

* **Aim.** Check that the timetable solver finds the true best plan under every kind of rule, and that `multifidelity`, `input_shares` and `information_value` hold their stated coverage.
* **Mechanisms.**
  * `exact`: 2 persons, 3 days, 2 sessions, 10 scenarios and random rules (rest, spacing, places, load, fewest, most, needed sessions, caution, bad share). Every one of the 4096 possible plans is judged by a separate program. Success means the same best goal value and a plan that keeps the rules, or the same finding that no plan exists.
  * `fidelity`: 400 cheap and 40 accurate runs with a curved relation. Success means the interval holds the true average, 1.5.
  * `moving_together`: 300 runs, three inputs, two of them correlated 0.6. Success means the interval holds the closed-form share.
  * `knowing`: 1000 worlds and two options with a normal difference. Success means the interval holds the closed-form worth of knowing everything, and of knowing one quantity.
* **Performance.** Share with its Monte Carlo SE. Refusals stay in the denominator as misses.
* **Size.** 2000 replicates per mechanism.
* **Acceptance.** `exact` agrees every time. Coverage from 0.93 to 0.97. Refusals at most 1%. A miss is kept, reported and written into the method's restriction.

These are synthetic mechanisms. They say nothing about real training plans.

## Confirmation result

Code frozen at `2e81e51` before the first confirmation seed. 2000 replicates each, no refusals. Monte Carlo SE at most 0.006.

| Mechanism | Result | Verdict |
| --- | --- | --- |
| exact | the best plan of all 4096, or the same finding that none exists, 2000 of 2000 times | Pass |
| fidelity | 0.946 | Pass |
| moving_together | 0.942, 0.945, 0.943 | Pass |
| knowing | everything 0.946, one quantity 0.941 | Pass |
