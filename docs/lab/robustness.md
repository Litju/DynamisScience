# Robustness record and restrictions

Every preset check that failed, whether it repeats, and what the app does about it. No failed result was removed, no limit was changed after a run, and no seed was replaced. All of it is synthetic. **Nothing here is validated on athletes, and no person outside the project has reviewed it.**

## Failures that were repeated

The panel, joint, optimizer and below-usual studies ran again from the start on a hosted Windows machine, on their original seeds, at commit `65812c2`. The model, joint and search code has not changed since. Every verdict and every rounded number is the same as in the stored records.

| Study | Passed | Repeat | Record |
|---|---|---|---|
| Model of repeated measurements (panel) | 4 of 11 cases | Same 7 fail | [qualification-models.json](qualification-models.json) |
| Several outcomes in one model (joint) | 8 of 12 cases | Same 4 fail | [qualification-joint.json](qualification-joint.json) |
| Finding a plan | 3 of 5 cases | Same 2 fail, and the same 2 on 30 fresh seeds each | [qualification-search.json](qualification-search.json) |
| Chance of being below usual | 1 of 12 checks | Withdrawn | [qualification-below-holdout.json](qualification-below-holdout.json) |

## What each failure means for the user

| Failure | What the app does now | Standing |
|---|---|---|
| Panel: the range for one person is too narrow in several cases | Says that the range for one person is less certain than it looks. `learned_twin` is a separate method with its own study | Restricted |
| Panel: the effect levels off | The panel is not qualified here. `learned_twin` and the saturation model test whether the response levels off | Restricted |
| Panel: exposure follows form, and an absent effect is claimed | Results are worded as links, not effects. `hidden_cause` states how strong an unmeasured cause must be to remove the link. A causal answer needs a registered experiment | Restricted: no model of these records can repair it |
| Panel: scatter of the tests is misjudged in three cases (no effect, drift, heavy tails) | Kept as a stated limit. `sensor_fusion` and `learned_twin` estimate the noise and flag readings that do not fit | Restricted |
| Panel: a sudden shift for everybody spoils the estimate of how fast an effect fades | Kept as a stated limit. Do not read the fading time when everybody shifted at once | Restricted |
| Joint: more than two groups | Says that groups "may differ", never that they do | Restricted |
| Joint: low values go missing | `missing_outcomes` shows the answer over a range of assumptions about the missing values | Restricted: the data cannot settle it |
| Joint: the link of levels (groups alike) and the link of scatter (heavy tails) | Not qualified there; kept in the record | Restricted |
| Search: short tiredness left out | Refuses, unless the user states that there is none, and then says that the plan can do harm | Refused by default |
| Search: the effect levels off | Finds the best plan, but promises too narrow a range (0.73 and 0.83 instead of 0.90). Says that it is not a recommendation | Restricted |
| Below usual | Refused in every screen, answer, command, export and old record. The Studio's charts of the future no longer change colour at the usual level, because that drew the same chance | Withdrawn |
| Random slopes: noise three times larger than stated | Needs a reviewed calibration from outside, and withholds coefficients when either tail check fails. A passing check does not prove the calibration | Restricted |
| Two decisions in a row: 800 persons | Coverage and availability missed. Kept, with the second protocol in [sequential-recovery.md](sequential-recovery.md) | Restricted |
| Two decisions in a row: hidden cause | The true bias is outside the range by design. The app shows the size of the bias it assumes and gives no causal claim | Restricted: a limit of the data |

## Limits found in the new methods

| Method | Result on fresh seeds | What the app says |
|---|---|---|
| `resample` | Skewed values in small groups: coverage 0.927, false alarms 0.081 | Not reliable under 50 persons a group with skewed values |
| Blocked and factorial experiments | Ranges too wide: 0.972 to 0.980 | Conservative under 50 persons |
| `capacity` | Coverage 0.934 to 0.956, passes. Its warning also appears for nine in ten healthy groups | The warning does not show that an effort was not maximal |
| `learned_twin` | All five worlds pass. One squad of 500 crashed the frozen method; repaired, tested and rerun. The gain over force alone is only about 1 to 2% | Compares itself with simple rules and with the first sensor alone in every answer |
| Load–velocity, work balance, heart-rate variability, known errors, multiple imputation, change point, negative control | All 13 mechanisms of [gaps-protocol.md](gaps-protocol.md) pass, one setting each | Each states its assumptions. Imputation assumes that what is missing depends on recorded values only |
| `hidden_cause` | An identity, checked against the full regression | Never says whether a hidden cause exists |
| Bayesian methods | Exact or grid integration in small models | No general sampler (HMC) is included. It would need a new runtime |

The other new methods met their preset limits. Their protocols and results are in [general](general-protocol.md), [inference](inference-protocol.md), [multimodal](multimodal-protocol.md), [learned](learned-protocol.md), [planning](planning-protocol.md) and [capacity](capacity-protocol.md).

## Never offered

A readiness score, a chance of injury, a clearance to return, an acute:chronic ratio, and an automatic training prescription.
