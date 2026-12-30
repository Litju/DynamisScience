# Sport and estimation protocol 1

Written before any confirmation seed is evaluated. Development seeds start at 3100000 and confirmation seeds at 3200000. No threshold or method choice may use a confirmation seed.

* **Aim.** Check that seven added methods hold their stated coverage and false-alarm rate where the truth is known.
* **Mechanisms.**
  * `lift`: 15 persons, 5 loads from 40 to 80% of their maximum, velocity noise 0.03 m/s, and a speed at the maximum that differs between persons (SD 0.04 m/s, stated to the method). Success means the interval of the first person holds the true maximum.
  * `work`: a 20 minute session of random efforts. The critical power and W′ are known with error (5 W, 1500 J, correlation -0.7). Success means the interval holds the true lowest and last balance, computed by a separate program in small steps.
  * `heart`, `heart_lost`: 400 linked beat intervals, without and with 8 wrong beats. Success means the interval holds the true RMSSD.
  * `precision`: 60 persons whose standard errors differ up to eightfold, and scatter the errors do not explain. Success means the interval holds the true effect.
  * `holes`: 120 persons, about a third of one term missing, depending on the outcome. Success means the interval holds the true effect.
  * `still_0`, `still_4`, `still_7`, `still_trend`: 60 linked values without a change (link 0, 0.4, 0.7, and 0.4 with a trend in the model). A claimed change is a false alarm.
  * `jump`: a change of 2.5 SD at a random moment, link 0.3. Counted: the change is claimed, and the claimed set misses the true moment.
  * `control_clean`, `control_hidden`: 80 persons, without and with a hidden cause that acts equally on both outcomes. Counted: the corrected interval holds the truth, and the control raises a flag.
* **Performance.** Share with its Monte Carlo SE. Refusals stay in the denominator as misses.
* **Size.** 2000 replicates per mechanism.
* **Acceptance.** Coverage from 0.93 to 0.97. False alarms (`still_*`, and `flagged` in `control_clean`) at most 0.07. `set_wrong` at most 0.07. Refusals at most 1%. `found` and `flagged` in `control_hidden` are reported without a limit. A miss is kept, reported and written into the method's restriction.

These are synthetic mechanisms. They do not show that a straight load–velocity line, the W′ recovery equation or RMSSD describes a real athlete.

## Result

Run once on 29 December 2026 at commit `c15fa56`, 2000 replicates per mechanism on the confirmation seeds. No refusals. **Every check with a limit passes.** Monte Carlo SE is 0.003 to 0.005.

| Mechanism | Measured | Share |
|---|---|---|
| `lift` | Interval holds the maximum | 0.953 |
| `work` | Interval holds the lowest / last balance | 0.944 / 0.949 |
| `heart` | Interval holds the RMSSD | 0.945 |
| `heart_lost` | Same, with 8 wrong beats | 0.948 |
| `precision` | Interval holds the group effect / the slope | 0.942 / 0.946 |
| `holes` | Interval holds the effect of the full / the incomplete term | 0.954 / 0.954 |
| `still_0`, `still_4`, `still_7`, `still_trend` | False alarm | 0.046, 0.045, 0.040, 0.047 |
| `jump` | Change found / claimed set misses the moment | 0.984 / 0.015 |
| `control_clean` | Interval holds the truth / false flag | 0.951 / 0.060 |
| `control_hidden` | Interval holds the truth / flag raised | 0.943 / 0.997 |

The study covers one setting per mechanism. Other sizes, several changes in one series and stronger dependence were not studied.
