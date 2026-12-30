# Methods

Versions: `response@1.0.0`, `pool@1.0.0`, `simulate@1.2.0`, `monitor@1.1.0`, `availability@1.0.0`, `comeback@1.0.0`, `worker@1.0.0`. Numbered references are in [evidence-methods.md](evidence-methods.md); named ones in [evidence.md](evidence.md).

**Status words.** *Verified*: the code agrees with independent calculations. *Qualified on synthetic data*: its error rates were measured where the truth is known. *Empirically validated*: its forecasts were checked on real athletes, prospectively. **Nothing here is empirically validated yet.**

## 1. Response model for one athlete

**Estimand.** The athlete's expected test result on a future day under a stated training plan, and the difference between two plans.

**Model.** For test *i* on day *t*:

y = μ + a·F(t) + g·G(t) + D(t) + e

- F and G are exponentially weighted averages (time constants τ₁ > τ₂, in days) of the daily dose's relative departure from the athlete's habitual dose, the mean of the first 28 recorded days. A dose on day *s* affects only days after *s*.
- D is a slow drift: a random walk with variance λσ² per day. e is test-to-test noise with variance σ².
- Priors: τ₁ median 40 days, τ₂ median 9, both log-normal with SD 0.5; a and g have SD 0.6 of the outcome's level; noise CV about 5% with 4 degrees of freedom. g is expected to be negative but not forced to be.

**Computation.** Given τ₁, τ₂ and λ, everything else integrates out exactly (normal-inverse-gamma). The three are integrated on a 17 × 13 × 7 grid. No random sampling enters the fit.

**Why not the classic fitness-fatigue fit.** With one athlete's sparse tests its parameters cannot be identified [1–4]. So the parameters are not reported as measurements of "fitness" or "fatigue"; only forecasts and plan differences are, with their full uncertainty.

**Rows that count.** A row repeated later in a file, or a whole session given twice, is treated as a copy and listed. Equal rows side by side are kept: they are normal in a set-by-set log. A session whose load is unknown is never counted as zero. The model refuses until the person chooses to give it the athlete's mean training day.

**Start day.** Every plan starts the day after the squad's last record. An athlete whose records end earlier is assumed to follow their usual week until then.

**Minimum data.** 12 test days, 56 days of training records, at most 10% of training days unknown.

**The gate.** Tests are forecast one at a time using only earlier data. The model with training competes with models without it (drifting level; level plus trend). Training is "supported" when its summed log-score gain over the best of those is above 4 **and** above twice its standard error. Otherwise the app says that training does not improve forecasts, and does not simulate plans for that athlete alone.

**Independent checks.** Dense multivariate-normal likelihood; direct convolution; closed-form cases; recovery of known parameters; unit and shift invariance.

### Measured reliability, 40 synthetic athletes per case

From [qualification.json](qualification.json). Test noise 1.1 cm on a 38 cm jump, 30 weeks, a test every 4 days unless stated.

| Truth | Gate opens | 95% interval of a taper's effect contains the truth (all athletes) |
|---|---|---|
| No effect (3 cases, 120 athletes) | 0% | 97% |
| Small effect | 5% | 97% |
| Moderate effect | 68% | 95% |
| Large effect | 100% | 95% |
| Large effect with drift | 100% | 95% |
| Large, weekly tests | 60% | 97% |
| Large, 16 weeks of data | 60% | 93% |
| Large, slower athlete | 60% | 97% |
| Large, faster athlete | 100% | 90% |

**Known weaknesses.**
- Effects are somewhat overstated, most with little data: with 16 weeks and an open gate, a true gain of 1.36 cm was estimated 0.59 cm too high on average.
- When only athletes with an open gate are counted, coverage is lower with little data: 88% for a taper and for 30% more volume with 16 weeks (24 athletes), and 88% for more volume with weekly tests. More volume is made to look worse than it is: with 16 weeks its true effect of −0.20 cm was estimated at −1.16 cm.
- 80% intervals cover too little (62–93%). The app shows only 95% intervals.
- 40 athletes per case leave an uncertainty of about ±7 points on a 95% figure.

## 2. Squad model

**Why.** With published football test noise only 2 or 3 of 23 synthetic players show a training signal on their own, although 18 truly respond. Together the evidence is clear.

**Model.** Each athlete's two effects, relative to their level, come from a squad distribution: mean ~ N(0, 0.6²), spread ~ half-normal(0.3). Each athlete's own fit supplies the evidence with its wide prior removed; the squad mean and spread are integrated by adaptive importance sampling. Athletes are exchangeable: position and role do **not** enter the model, so a difference between positions is a description of these athletes.

**Minimum.** 5 athletes. The gate is the same rule on the summed gains. If the sampling is too thin (fewer than 300 effective draws) the model refuses.

**Shared uncertainty.** What the squad model does not know, it does not know for everyone at once. Draws stay aligned between athletes, so group averages do not look more certain than they are.

### Measured reliability, 20 responding and 20 silent squads of 12

From [qualification-squad.json](qualification-squad.json), run through the product from files to result.

| Check | Result |
|---|---|
| Gate opens when athletes respond / when none does | 100% / 0% |
| Same for athletes alone, responding squads | 22% |
| 95% interval of a taper's effect, responders / non-responders | 98% / 98% |
| 95% interval of the squad average | 100% (20 squads) |
| Average error of a taper's effect, squad model / alone when its gate opened (191 and 52 athletes, not the same ones) | 0.32 / 0.46 cm |
| Picks the athlete who truly will be highest: model / last test / last four tests / all tests | 95% / 50% / 75% / 85% |
| Picks who will be highest against their own usual | 45% / 15% / 15% / 10% |
| More than 1% under usual after two harder weeks: chance stated / how often it happened | 34% / 29% |
| More than 2% under usual: stated / happened | **14% / 2%** |
| More than 5% under usual (the app's setting): stated / happened | 0.9% / never in 240 athletes |

**Below-usual probabilities were withdrawn.** At 2% they were less accurate than giving every athlete the same chance. At 5% no events were observed. New exports omit these probabilities from historical results and identify the original record by its workspace digest.

Non-responders are pulled toward the squad: a true effect of zero was estimated 0.14 cm above zero on average.

## 3. Plans, groups and match day

**Plan.** The athlete's own usual week (mean of the last 28 days by weekday) × volume, taper, completed share; matches with minutes × match RPE; days off after matches; and single-day changes. A plan may apply to some athletes only.

**Differences** use the same draws for both plans, so shared uncertainty cancels as it should. A group result is the equal-weight mean of these athletes, in percent of each one's own usual.

**Match day.** Ranks come from joint draws: chance of the top *k*, expected place and a 95% place interval. Comparisons can be against own usual, in raw units, or divided by body mass^0.67 (there is no universal exponent; see evidence §b6). When outcomes are combined the weights are the user's, and the app shows how often each athlete stays on top under any weights.

**Below usual is withdrawn.** The app no longer states a chance of being under one's own usual level, in any screen, export or assistant answer. In a study on new seeds with the rule fixed beforehand, 11 of 12 checks failed ([qualification-below-holdout.json](qualification-below-holdout.json)):

| Under own usual by more than | Level: stated | Level: happened | Next test: stated | Next test: happened |
|---|---|---|---|---|
| 1% | 0.41 | 0.38 | 0.45 | 0.44 |
| 2% | 0.32 | 0.30 | 0.38 | 0.37 |
| 5% | 0.16 | 0.14 | 0.21 | 0.19 |

The averages are close, but the chances are not right for each athlete. Main cause: the model is unsure how much a level drifts by itself, and spreads its forecasts too widely when there is little drift (stated SD 1.76%, real 1.32%). It was not tuned until it passed. It returns only after a repair and a new study on seeds that nobody has seen.

**What a result means.** It describes the athlete's underlying level, not one noisy test. It is a model consequence of observed training, **not a proven causal effect**: coaches choose training in response to how athletes feel. It is not match performance.

**Limits.** Plans must stay within the athlete's recorded 7- and 28-day mean dose, ±15%, and within the horizon where forecasts were checked (84 days at most). Records that end 14 days before the squad's are not compared.

## 4. Tools for one athlete

| Tool | Method | Check |
|---|---|---|
| Taper map | Mean difference over a grid of length × depth; cells beyond recorded loads stay empty | Agrees with single simulations |
| Session value | Effect of each session on the target day; worst missed sessions are exact because the model is linear | Brute force over all subsets |
| What matters | Sobol indices, 8 scrambled replicates; the whole posterior is one input because its parameters are correlated | Linear closed form; the indices themselves come from SciPy |

## 5. Tools that read the records without a model

These need less data than a model, so they also serve athletes who cannot be modelled. All of them describe; none shows a cause.

| Tool | Method | Minimum | Check |
|---|---|---|---|
| This week's load | Last seven days against the lowest, median and highest of the athlete's own earlier weeks (up to eight); weeks without training are left out | 4 earlier weeks | Known weeks |
| After a match | Percent difference by days since the match, against the longest gap; athlete intercepts, errors clustered by athlete. Tests on a match day are left out | Two gaps, each with 10 tests from 3 athletes | Recovers a known dip; interval coverage |
| Real change | Latest test against the mean of the earlier ones. Noise comes from successive differences, and athletes with few tests borrow the squad's noise (Smyth 2004) | 5 test days | False flags stay near 5% when nothing changed; a true change is found as often as stated |
| Did a programme work | Difference in percent change between groups, adjusted for the starting level. Without a comparison group it shows a change and says it is not an effect | 4 athletes a side | Coverage of a known effect; spread of individual response |
| Coming back | Weekly load in equal steps up to the athlete's own usual before the break (last 8 weeks). Tests against their own level before it | 4 weeks before the break | Known ramp |
| Who we will have | Simulated seasons: Poisson injuries per hour, logged lengths of absence, 4,000 seasons that share the same luck | 8 athletes | Published rates give back the published absence |

**Availability, assumptions.** Rates start from 49 men's elite football clubs over 18 seasons ([doi 10.1136/bjsports-2020-103159](https://doi.org/10.1136/bjsports-2020-103159)): 3.4 injuries per 1,000 hours in training, 23.8 in matches. They count as 8 injuries' worth of evidence and give way to the squad's own record. The prevention programme uses the prediction interval for a new team, 0.38 to 1.32 ([doi 10.1007/s40279-022-01797-7](https://doi.org/10.1007/s40279-022-01797-7)), so it may do nothing. **Limits:** every athlete has the squad's rate per hour, and the higher risk just after a return is not modelled. Other sports, women's and youth squads need their own record; the starting rates do not describe them.

**What these never say.** Who will be injured, whether an athlete may return, or which load is dangerous.

**The studio page.** It calculates no science. Every number it shows is asked from the engine in the same words that saving uses, and a test checks that what is shown and what is stored are equal. The page gets a sample of the draws only to draw shapes with.

## 6. Sheets and statistics

A **sheet** is a table of any subjects, measurements and times. Each column has a type, a role (subject, time, group, condition, trial, outcome, exposure, covariate) and a unit. A cell that does not fit its type becomes missing and is listed with its row. A change is a recorded step that makes a new revision; nothing is overwritten. SQL questions only read.

The person is the unit of independence: methods that need one row per person average or refuse repeated rows, and say so. Every result is worded as an association. Checked against R on four datasets that come with R (`tests/lab_reference`), against direct maximisation of the likelihood, or against known simulated truth.

| Method | What it does |
|---|---|
| Describe, count | Centre, spread, missing values; chi-square only for independent rows |
| Relate | Correlation; within persons when they have several rows |
| Compare | Welch or paired difference with a small-sample effect size; several groups with Games-Howell pairs; repeated conditions with the Greenhouse-Geisser correction and Holm-adjusted pairs |
| Compare, others held equal | Groups that also differ in size, age or other measures: the raw difference beside the difference with those held equal, and whether it changes along them. Refused when the groups do not overlap |
| One person against others alike | Expected value and the range of 95 in 100 persons of the same group and size. The person is not counted among the others. The group is the sheet's own, not a published norm. Refused for a person nobody resembles |
| Regress | Linear regression with robust intervals; a power relation estimates a body-size exponent, it never assumes one |
| Mixed (R, `nlme`) | Own level and own slope per person; neighbouring tests may resemble each other |
| Reliability | Typical error, smallest detectable change, intraclass correlation |
| Components | Principal components, one row per person |
| Trend (Julia) | A drifting level at uneven times, with a forecast |
| Critical power or speed | The intensity that hard efforts of 2 to 15 minutes settle towards, and W′ or D′. At least three efforts per person; checked against R |
| Load–velocity | The maximum lift predicted from lighter lifts, with a stated speed at the maximum and its spread between persons |
| Work balance | How much W′ is left during a session, with the error of critical power and W′ carried through |
| Heart-rate variability | RMSSD and related measures from beat intervals; wrong beats are left out and counted. Time domain only |
| Regression with known errors | Studies or persons measured with different precision, plus scatter the errors do not explain |
| Multiple imputation | Missing terms filled in many times from the other columns, then combined (Rubin). Assumes that missingness depends on what was recorded |
| Change point | One moment at which a series shifts, with the set of moments it may be. Linked values are allowed for |
| Negative control | An outcome the exposure cannot affect, used to flag and correct a shared hidden cause. The correction assumes that the cause acts equally on both |

The last seven were checked on known truth in [gaps-protocol.md](gaps-protocol.md): coverage 0.94 to 0.95, false alarms 0.04 to 0.06.

**False alarms** with no true effect, 400 studies at the 5% level: two groups 6.8%, four groups 5.8%, paired 7.0%, regression 5.8%. The simulation error of such a figure is about 1.1 points, so paired and two-group results are at the upper edge of what chance explains.

**Holding body mass equal**, 300 studies of two clubs that differ in mass only: the raw comparison finds a false difference in 76% of studies, the adjusted one in 3.7%. A person's 95% range misses 4.3% of the time.

**Workers**, 100 repeats per case ([qualification-workers.json](qualification-workers.json)), share of 95% intervals that hold the truth:

| Trend (Julia) | Level | New test | | Mixed slope (R) | |
|---|---|---|---|---|---|
| No drift | 0.99 | 0.96 | | No effect | 0.95 |
| Slow drift | 0.88 | 0.95 | | 8 athletes | 0.98 |
| Fast drift | 0.93 | 0.95 | | 20 athletes, 30% missing | 0.94 |
| Heavy-tailed noise | 0.89 | 0.97 | | Own slopes, modelled / ignored | 0.98 / **0.74** |
| Sudden step | 1.00 | 0.99 | | Serial noise, modelled / ignored | 0.96 / **0.76** |

So the level's interval is somewhat too narrow with slow drift or heavy tails, and a mixed model that leaves out real own slopes or serial noise is far too sure. A job takes about 1 second and 110 to 225 MB.

## 7. Models of any repeated measurement

A model links repeated tests of many persons to what they were exposed to: minutes, load, sleep, a supplement. Each person has an own level and an own response. An exposure builds up and fades with a time constant that is estimated inside a range you give. The same exposure can be used twice, once slow and once fast, to hold a lasting gain and a short tiredness. Julia draws from the posterior; a run that did not settle (R-hat above 1.05 or fewer than 100 independent draws) is refused.

Every model is judged on later dates it has not seen, against simple forecasts. If a simple forecast wins, the model may not be used to plan. A model is fitted again only when somebody asks, and the two revisions can be compared.

**Measured reliability**, 40 studies per case on unused seeds, 16 persons with 12 tests in 180 days unless stated ([qualification-models.json](qualification-models.json)). Share of 95% ranges that hold the truth. The rule, fixed before the run, asks for 0.90; bold fails it. The last column is how often an effect is claimed.

| Truth | Plan, group | Plan, person | Fading time | Test scatter | Later tests | Claims an effect |
|---|---|---|---|---|---|---|
| As assumed | 1.00 | **0.889** | 1.00 | 0.90 | 0.96 | 100% |
| No effect | 0.97 | 1.00 | – | **0.897** | 0.96 | 3% |
| No effect, drifting | 0.97 | 0.98 | – | 0.93 | 0.94 | 2% |
| Drifting | 0.90 | **0.898** | 0.95 | **0.875** | 0.93 | 100% |
| 8 persons, 8 tests | 0.95 | 0.92 | 1.00 | 0.95 | 0.96 | 100% |
| Very different persons | 1.00 | 0.95 | 0.97 | 1.00 | 0.94 | 92% |
| Effect levels off | **0.65** | **0.82** | 0.97 | 0.95 | 0.96 | 100% |
| Heavy-tailed tests | 0.95 | 0.94 | 0.97 | **0.30** | 0.95 | 100% |
| Sudden shift for everybody | 0.93 | 0.91 | **0.85** | 0.90 | 0.93 | 100% |
| Slow fading (50 days) | 0.93 | 0.93 | 0.97 | 0.93 | 0.97 | 100% |
| Training follows form | **0.65** | 0.94 | – | 0.90 | 0.94 | 25% |

What this means:

- The effect of a plan on the **group** is qualified in 9 of 11 cases.
- The range for **one person** is a little too narrow even when every assumption holds. The app says so beside each projection.
- **An effect that levels off** is not recognised, and plans far from usual are then promised wrongly. A test for it was tried and removed: with this much data it found 1 of 8 curved effects and raised 1 false alarm in 8.
- **When training follows form**, for example when people train more on good days, a link is claimed in 25% of studies although training does nothing. Only an experiment settles that.
- The first verdict of this study looked only at the group effect. The rule covers every claim, so the verdicts were recomputed for each one from the recorded rates.

### Several outcomes, and who responds more

*Statistics, Who responds more.* One model for one to three outcomes, one or two exposures, and up to two things that may change the response: a group (role, cohort) or a number (body weight). For person *i*, outcome *o*, day *t*:

*y* = shared effects + own level + (common response + part of the group + own response) × fading average of the exposure + slow drift + scatter

- Own levels and own responses of all outcomes share one covariance matrix, and so do the scatters of one day. A person who misses an outcome still counts for the others; what is missing is assumed not to depend on its own value.
- Every level of a group gets its own deviation, pulled towards zero by a spread that is estimated. Whatever may change the response is also held equal for the level.
- Priors, in units of the scatter within a person: shared effects normal with SD 5, group spread half-normal with SD 2, own effects and scatter half-*t* with even correlations (Huang and Wand 2013), fading time even on the log scale between the limits given. A half-Cauchy spread was tried first and ran away with two groups, before any qualification run.
- A fit that has not settled (R-hat above 1.05 or fewer than 100 independent draws) gets one run three times as long and is then refused.
- Refused: fewer than 12 persons, fewer than two groups of 8, a number with fewer than 20 persons, a group that changes within a person, two groupings that carry the same information, a group without tests of one outcome. Smaller groups are counted but never reported, and nothing is carried over to other persons.
- Judged on the latest 30% of tests against the same model without groups, each outcome by itself, and the own usual level.
- Differences between groups are associations. A table shows what else differs between them, and a caution appears when their usual exposure differs.

The log density, shared effects and own effects agree with a dense multivariate normal calculation in Python to 10⁻⁶. Limits: at most 3,000 tests; about a minute for 24 persons and two outcomes, more than ten for 40 persons and three.

**Measured reliability**, 40 studies per case on unused seeds, two outcomes, 10 tests per person in 150 days ([qualification-joint.json](qualification-joint.json), run with 1.0.0). The rule, fixed before the run: 95% ranges hold the truth in at least 0.90 of studies, and a difference that is not there is claimed in at most 0.10. Bold fails it. How often a real difference is found is reported, not judged. Later tests were judged in the first 5 studies of each case.

| Truth | Response of a group | Difference | False difference | Real one found | Link of levels | Link of scatter | Later tests in 95% |
|---|---|---|---|---|---|---|---|
| Two groups of 12, alike | 0.97 | 0.96 | 0.07 | – | **0.88** | 0.95 | 0.95 |
| Two groups of 12, one responds 67% more | 0.93 | 0.91 | – | 0.88 | 0.95 | 0.97 | 0.95 |
| Two groups of 8, one responds 67% more | 0.95 | 0.95 | – | 0.75 | 0.97 | 0.93 | 0.96 |
| Two groups of 8, alike | 0.96 | 0.99 | 0.03 | – | 0.97 | 0.93 | 0.97 |
| Four groups of 10, one responds 67% more | 0.96 | 0.94 | **0.13** | 0.80 | 0.92 | 0.95 | 0.96 |
| Outcomes not linked, groups alike | 0.96 | 0.99 | 0.03 | – | 0.95 | 1.00 | 0.96 |
| A third of one outcome missing by chance | 0.95 | 0.93 | – | 0.90 | 0.95 | 0.95 | 0.98 |
| Slow sprints not written down | **0.78** | 0.96 | – | 0.81 | 0.93 | 1.00 | 0.94 |
| Some tests far off | 0.96 | 0.93 | – | 0.86 | 0.93 | **0.72** | 0.96 |
| Slow drift, groups alike | 0.95 | 0.97 | 0.05 | – | 0.97 | 0.95 | 0.96 |
| One group trains 60% more, response levels off | 0.91 | 0.96 | 0.07 | – | 0.95 | 0.93 | 0.96 |
| Body weight changes the response | – | 0.90 | – | 0.96 | 0.90 | 0.97 | 0.94 |

- **Two groups of 8 or more, or a number with 24 persons: the difference in response is qualified** for truths like these. With 40 studies a share of 0.90 is uncertain by about 0.09 either way, and single rows inside a case go lower (0.83 for body weight and sprint).
- **More than two groups: not qualified.** At least one false difference appeared in 5 of 39 studies. The page then says "may differ" and asks to treat a single one as a lead.
- **Low values left out on purpose: the response of that outcome is not qualified.** For the sprint its range held the truth in about 0.61 of cases. The difference between groups held. A caution appears when an outcome is missing on more than 5% of the test days.
- **Some tests far off: the link of scatter is not qualified**; its range is too narrow. A caution stands beside it.
- **Link of levels** missed the rule in the first case (35 of 40). Over all cases it held the truth in 0.94.
- **The link between own responses is practically never found.** A true correlation of −0.6 was seen in 0 to 15% of studies, because the ranges are very wide. Not finding one says nothing.
- **Groups rarely improve the forecast.** The model beat the same model without groups in 5 of 60 judged studies, and beat the own usual level in 55. A difference between groups is a description, not a better forecast.
- One of 480 studies was refused because the calculation did not settle.

Version 1.0.1 changed words and cautions after this study, not the calculation: two studies made again gave the same numbers. All of this is simulated by the authors of the model. No real squad and no independent reviewer has confirmed it.

## 8. Finding a plan

You give phases, limits, what must not get worse, and how cautious to be. The search finds the best percentages exactly, because the outcome is a straight line in them for each draw; caution means the mean of the worst share of draws. Half of the draws choose the plan and the other half judge it, so the promise is not flattered by the choice. Without your acceptance a plan stays inside what the persons have already done. If the limits contradict each other, the app names them.

**Measured reliability**, 30 studies per truth on unused seeds ([qualification-search.json](qualification-search.json)), rule fixed before the run:

| Truth | Plans given | Promised | True | Range holds the truth | Claims a gain | Qualified |
|---|---|---|---|---|---|---|
| One lasting effect | 30 of 30 | +0.15 | +0.15 | 0.93 | 100% | Yes |
| Lasting gain and short tiredness, both modelled | 29 of 30 | +0.65 | +0.69 | 0.93 | 100% | Yes |
| Lasting gain and short tiredness, tiredness not modelled | 10 of 30 | +0.31 | -0.08 | **0.10** | 90% | **No** |
| No effect | 30 of 30 | +0.00 | +0.00 | 0.97 | 3% | Yes |
| Effect levels off | 30 of 30 | +0.11 | +0.14 | **0.73** | 100% | **No** |

The third row is the important one. When a short tiredness exists and the model does not hold it, the plan found is **worse than changing nothing** while a gain is claimed in 9 of 10 cases. The search therefore refuses, unless the model was asked about a short tiredness or you state that the exposure leaves none. In the first two rows the best plan sits at the limits you set, so reaching it is easy; the value of the study is in the promised gain and its range.

## 9. Experiments

An experiment is registered before it starts: question, two conditions, persons, sessions, the smallest difference that matters and the scatter of the test. Chance draws who gets what and when, the chance of seeing the difference is worked out, and the analysis is fixed. A registration cannot be changed.

| Design | Analysis |
|---|---|
| One person, pairs of sessions | Mean paired difference. Enumerate all sign orders through 14 pairs, then sample 20,000 orders with the plus-one correction |
| Crossover | Difference per person, *t* interval over persons |
| Two groups | Welch interval |

Compare actual allocation, dates, outcome identity and masking with the registration. Record a minimum gap and a carry-over rationale for paired or crossover sessions. A common calendar can be registered as a list of ISO dates in session order. Deviations, missing allocation, unverifiable chronology, missing masking declarations or unconfirmed blinding make the result exploratory. A declaration cannot establish that masking or washout was effective. Repeated analyses require separate multiplicity review. The planning power is a t approximation. Neither an onset design nor estimation of residual carry-over is covered by these three designs.

The earlier simulation used 300 experiments per design. Its false alarms stayed under 8.5% and its 95% interval covered the truth in 91.5 to 98.5% of runs. Those results apply to the simulated designs and assumptions only.

## 10. Questions in plain words, and briefs

A question becomes a request that you read, change and then run. No language model is used: words are matched to methods and to the names in your workspace, so it works offline and the same question always gives the same request. Text can only fill in a form. Who will be injured, whether someone may play, diagnoses and safe-load ratios are declined with the reason. What is missing is named, never guessed.

A brief puts stored results beside one question and your conclusion. It keeps each result's own words, says what kind of evidence it is, warns when nothing comes from an experiment, and does not change afterwards.

## 11. What is covered for which kind of measurement

The general methods work on any column with a unit. That does not make them qualified for every measurement.

| Domain | State | What works | What is missing |
|---|---|---|---|
| Strength and neuromuscular (jump, sprint, force, bar speed as one value per trial) | Partial | All sheet methods, models, plans, experiments; the football twins | Load–velocity and one-repetition models; force–time curves |
| Endurance and cardiorespiratory | Partial | Critical power or speed with W′ or D′, checked against R; VO₂max or heart rate as any repeated measurement | A recovery speed of W′ per person; frequency-domain heart-rate variability; altitude and heat models |
| Mobility and functional tests | Partial | Description, reliability, trend and comparison of angles, distances and times | Norms; scores made of several tests |
| Body composition | Partial | As a measurement, or held equal in a comparison; own size exponent | Models of weight change |
| Processed tracking and biomechanics | Partial | One value per session, as outcome or exposure | Raw signals, video, physical simulation: out of scope |
| Injury, readiness, clearance | Declined | Squad rates only | – |

All of it is checked on known truth or against R, on synthetic or textbook data. **Nothing is qualified on real athletes yet.**

A column can be marked as **protocol** (device, surface, test version). Values from different protocols are then not put together by any method that does not name the column.

## 12. Method matrix

| Method | Status | Next gate |
|---|---|---|
| Single-athlete response model | Verified; qualified on synthetic data | Prospective forecasts on real athletes |
| Squad partial pooling | Verified; qualified on synthetic data | Position as a predictor; real squad |
| Plan comparison, groups, match day | Verified; qualified on synthetic data | Real matches |
| Below usual | **Withdrawn**: failed its check on new seeds | Repair of the drift uncertainty, then a new study on unseen seeds |
| Taper map, session value, sensitivity | Verified | Reliability study for the chosen cell |
| Load, after a match, real change, programme, coming back, availability | Verified on synthetic data | Real squads; other sports and women's football for the rates |
| Group and individual comparison with measures held equal | Verified against R; error rates measured on synthetic data | Independent review; real groups |
| Sheet statistics, mixed model (R), trend (Julia) | Verified against R; error rates measured on synthetic data | Independent review; real tables |
| Test calendar design | Planned; answerable with the present model | Simulate schedules |
| Position or role effects in general | Not possible with one squad | Several teams |
| Loss and regain over a break | Not possible without a recorded break | Data |
| Models of repeated measurements | Verified; the group effect is qualified on synthetic data when the link is straight and exposure does not follow form | Real data; the range for one person |
| Finding a plan | Qualified on synthetic data when short tiredness is modelled | Real data; effects that level off |
| Registered experiments | Verified on synthetic data | Real experiments; blocks, carry-over |
| Critical power, W′ | Verified against R; coverage measured on synthetic data | Real maximal efforts |
| Several outcomes in one model, effects that differ by group | Partial | Built for up to three outcomes and two groupings. Not qualified for more than two groups; no real data, no independent review |
| Yes/no outcomes and rates, three or more conditions, combining studies | Error rates measured on fresh synthetic seeds; all pass | Independent review; real tables |
| Resampled difference (`resample`) | Verified; **failed for skewed values in small groups** (coverage 0.927) | At least 50 persons a group when values are skewed |
| Change after a known date, Bayesian levels, missing outcomes, spread of response | Error rates measured on fresh synthetic seeds; all pass | Real records |
| Strength a hidden cause would need (`hidden_cause`) | Verified against the full regression | Judgement of a person about real causes |
| Blocked and factorial experiments | Verified; ranges wider than needed under 50 persons | Real experiments |
| Curves lined up at events, several sensors in one estimate, device drift | Error rates measured on fresh synthetic seeds; all pass | Real devices |
| Twin that learns its own noise (`learned_twin`) | Forecast ranges hold 0.954 to 0.958 on 500 fresh synthetic squads, also with three times the noise | Prospective forecasts on real athletes |
| Timetable, cheap and accurate runs together, what drives an outcome, value of measuring | The timetable matches every one of 2000 full searches; the rest pass on fresh synthetic seeds | A model that is itself qualified. The answer is only as good as its inputs |
| Endurance capacity (`capacity`) | Coverage 0.934 to 0.956 on fresh synthetic seeds | Real maximal efforts |
| Heart-rate variability | Time domain built and checked on synthetic beats | Real recordings, artefact rules per device, frequency domain |
| Force–time curves | Comparison and lining up verified on synthetic curves | Real recordings |
| Video and wearables | Any exported column can be used as a sheet; no device is supported by name | Device files with permission |
| Neural ODEs, physics-informed networks | Rejected for now: need far more data or a trusted governing equation | — |
| Acute:chronic workload ratio, injury risk, readiness score, automatic optimum | Rejected | — |

The classic model's own optimum is maximal training followed by complete rest (Ceddia 2026), which is why the football labs compare plans and do not search for one. The search in section 8 works only inside limits that a person sets, and says when those limits, not the data, decided the answer.
