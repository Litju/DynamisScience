# Learned twin protocol 1

Written before any confirmation seed is evaluated. Development seeds start at 2700000 and confirmation seeds at 2800000. No threshold, prior or method choice may use a confirmation seed.

* **Aim.** Earlier twins took sensor noise, memory and individual differences as given, and their ranges failed when the noise was three times larger than stated. `learned_twin` estimates all of these. This study checks whether its forecasts hold their stated coverage on later days, and whether they beat simple rules.
* **Worlds.** 10 persons, 60 days, gamma doses with 30% rest days, level SD 25 N, a wandering state with SD 15 N and a memory of 6 days, a load memory of 12 days, force every second and speed every third day, some readings known a day late.
  * `nominal`: noise 12 N and 0.05 m/s, individual response 6 N (SD 2) per unit of built-up load.
  * `triple`: the same with noise 36 N and 0.15 m/s. The method is not told.
  * `saturating`: response saturates with dose.
  * `fatigue`: a fast negative effect with a memory of 3 days is added.
  * `no_effect`: load does nothing.
* **Design of the check.** Learn from days up to 32, forecast every reading from day 35 to 55 from what was known three days before it.
* **Performance.** Share of later readings inside the 95% range, for force and speed, pooled over squads, with a standard error between squads. Coverage of the 95% range for the noise of force. CRPS relative to the better of "same as last time" and "own average", and relative to a twin that sees force only.
* **Size.** 100 squads per world, about 100 force and 70 speed forecasts each. The standard error of pooled coverage is near 0.003.
* **Acceptance.** Pooled coverage from 0.92 to 0.98 in every world. Coverage of the noise range at least 0.90. Mean CRPS better than simple rules in every world except `no_effect`, and not more than 2% worse there. Refusals at most 1%. A miss is kept, reported and written into the method's restriction.

These are synthetic worlds. They do not show that the twin works for real athletes. That needs prospective data with permission.

Development note: over 75 development squads, the range for the noise of force held the true value 87% of the time. No change was made to the method because of it.
