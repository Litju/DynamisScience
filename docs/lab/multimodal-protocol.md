# Multimodal protocol 1

Written before any confirmation seed is evaluated. Development seeds start at 2500000 and confirmation seeds at 2600000. No threshold or method choice may use a confirmation seed.

* **Aim.** Check the stated error rates of `registered_curves`, `sensor_fusion` and `device_drift` in the mechanisms listed here.
* **Mechanisms.**
  * `curve`: 15 persons, a two-peak curve of 81 samples whose peaks fall at person-specific times (SD 0.04 of a unit trace), smooth person differences in size. Success means the whole true mean curve lies inside the band.
  * `curves_equal`: two groups of 12 with equal mean and different spread (SD ratio 2). Success means zero lies inside the band everywhere.
  * `fusion`: a random walk (SD 1 per day) for 20 days, three channels with noise SD 0.5, 1 and 2, delays up to 3 days, 20% of readings empty at random. Success means the true value lies in the 95% range at a randomly chosen estimate.
  * `fusion_triple`: the same with the first channel three times as noisy as stated. The method must flag it: the share of flagged studies is reported.
  * `device`: 20 checks, offset 1, gain 1.03, drift 0.02 per day, error SD 0.5. Success means the true value behind one new reading lies in the range.
* **Performance.** Share with its Monte Carlo SE. Refusals stay in the denominator as misses.
* **Size.** 2000 replicates per mechanism.
* **Acceptance.** Coverage from 0.93 to 0.97. In `fusion`, false flags below 0.05. In `fusion_triple`, flags above 0.90. Refusals at most 1%. A miss is kept, reported and written into the method's restriction.

These are synthetic mechanisms. They say nothing about real athletes.

## Confirmation result

Code frozen at `e40223d` before the first confirmation seed. 2000 replicates each, no refusals.

| Mechanism | Result (MCSE) | Verdict |
| --- | --- | --- |
| curve | 0.948 (0.005) | Pass |
| curves_equal | 0.945 (0.005) | Pass |
| fusion | 0.953 (0.005), false flags 0.014 (0.003) | Pass |
| fusion_triple | flagged 0.994 (0.002) | Pass |
| device | 0.943 (0.005) | Pass |
