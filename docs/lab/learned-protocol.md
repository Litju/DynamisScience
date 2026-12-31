> **RES-1079 correction.** The version 1 study below is preserved as historical evidence conditional on realized doses. It used doses available by the final cutoff even for earlier predictions. Its scores cannot establish prospective performance. Version 2 has no inherited qualification.

## Version 2 prospective check

Fix the daily plan before evaluation. At each target minus horizon, use only readings and doses then known, including a known dose exactly at that origin. Refuse missing earlier doses. Apply the constant plan to unavailable doses from the origin onward and zero to those same days in the rest contrast. Count substitutions by target. If more than 300 targets are available, sample evenly within outcome in participant and time order with equal caps. The descriptive screen needs 20 paired targets per outcome, at least 85% coverage and strictly better mean CRPS than persistence, personal mean and no-load. It does not qualify an individual. Test future-dose perturbation at fixed origin and compare the exposure vector to a hand calculation before repeating the historical simulation design. Report the repeat separately.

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

## Confirmation result

Method frozen before the first confirmation seed. 100 squads per world, standard error between squads in brackets.

| World | Force inside 95% | Speed inside 95% | Noise range holds the truth | Better than simple rules (CRPS) | Better than force alone | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| nominal | 0.958 (0.002) | 0.956 (0.003) | 0.98 | 17.7% (0.5) | 2.1% (0.3) | Pass |
| triple noise | 0.954 (0.002) | 0.954 (0.003) | 0.95 | 6.2% (0.5) | 0.9% (0.2) | Pass |
| saturating | 0.956 (0.002) | 0.956 (0.003) | 0.98 | 13.9% (0.6) | 2.1% (0.3) | Pass |
| fatigue | 0.956 (0.002) | 0.955 (0.003) | 0.98 | 17.5% (0.7) | 2.2% (0.3) | Pass |
| no_effect | 0.956 (0.002) | 0.955 (0.003) | 0.97 | 6.3% (0.5) | 1.8% (0.3) | Pass |

**One squad of the 500 crashed the frozen method.** In the `triple` world, one trial draw had noise so small that its matrix was singular in floating point, and the whole answer was lost. Such a draw now gets no weight. The change acts only where the frozen code stopped, and two squads that had already finished gave identical numbers after it. The 20 squads of the interrupted part, seeds 2800060 to 2800079, were run again with the repair and are in the table. Counted as a refusal, the crash is 1 in 100 for that world, exactly at the limit.

The gain over a twin that sees force alone is real but small. The method is not worse than simple rules when load does nothing.

## Hosted repeat at corrected origins

The optional [prospective] qualification step runs the 500 squads serially with the original paired seeds 2800000 through 2800099 for each of the five worlds. The preliminary first seed in each world was inspected before repeating this historical panel. This is a reproduction with a corrected information set, not an independent fresh confirmatory panel. The analysis uses the original fixed 210 AU daily plan. Each three-day forecast receives the known dose at its origin and two planned doses. Reject unpaired baseline dates. Report pooled coverage weighted by number of forecasts, with squad-level ratio-estimator standard errors. Use mean force CRPS across squads against the better simple comparator per squad. Retain the no-load and single-sensor comparisons separately. Each log row preserves its seed, observed result or failure, and duration. A completed computation does not imply a passing scientific screen. Restrict any failed world and do not infer measured-data validity.
