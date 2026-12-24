# Methods

Versions: `response@1.0.0`, `pool@1.0.0`, `simulate@1.1.0`. Numbered references are in [evidence-methods.md](evidence-methods.md); named ones in [evidence.md](evidence.md).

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

**Minimum data.** 12 test days, 56 days of training records, at most 10% of training days unknown.

**The gate.** Tests are forecast one at a time using only earlier data. The model with training competes with models without it (drifting level; level plus trend). Training is "supported" when its summed log-score gain over the best of those is above 4 **and** above twice its standard error. Otherwise the app says that training does not improve forecasts, and does not simulate plans for that athlete alone.

**Independent checks.** Dense multivariate-normal likelihood; direct convolution; closed-form cases; recovery of known parameters; unit and shift invariance.

### Measured reliability, 40 synthetic athletes per case

From [qualification.json](qualification.json). Test noise 1.1 cm on a 38 cm jump, 30 weeks, a test every 4 days unless stated.

| Truth | Gate opens | 95% interval of a taper's effect contains the truth |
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
| 95% interval of a taper's effect, responders / non-responders | 97% / 98% |
| 95% interval of the squad average | 100% (20 squads) |
| Average error of a taper's effect, squad model / alone when its gate opened | 0.32 / 0.46 cm |
| Picks the athlete who truly will be highest: model / last test / last four tests / all tests | 95% / 50% / 75% / 85% |
| Picks who will be highest against their own usual | 45% / 15% / 15% / 10% |

Non-responders are pulled toward the squad: a true effect of zero was estimated 0.14 cm above zero on average.

## 3. Plans, groups and match day

**Plan.** The athlete's own usual week (mean of the last 28 days by weekday) × volume, taper, completed share; matches with minutes × match RPE; days off after matches; and single-day changes. A plan may apply to some athletes only.

**Differences** use the same draws for both plans, so shared uncertainty cancels as it should. A group result is the equal-weight mean of these athletes, in percent of each one's own usual.

**Match day.** Ranks come from joint draws: chance of the top *k*, expected place and a 95% place interval. Comparisons can be against own usual, in raw units, or divided by body mass^0.67 (there is no universal exponent; see evidence §b6). When outcomes are combined the weights are the user's, and the app shows how often each athlete stays on top under any weights.

**Below usual** means more than 5% under the athlete's own average. The count for a squad is a joint distribution, not a sum of labels. It does not model events that hit everybody together, such as travel, so it can look too certain.

**What a result means.** It describes the athlete's underlying level, not one noisy test. It is a model consequence of observed training, **not a proven causal effect**: coaches choose training in response to how athletes feel. It is not match performance.

**Limits.** Plans must stay within the athlete's recorded 7- and 28-day mean dose, ±15%, and within the horizon where forecasts were checked (84 days at most). Records that end 14 days before the squad's are not compared.

## 4. Tools for one athlete

| Tool | Method | Check |
|---|---|---|
| Taper map | Mean difference over a grid of length × depth; cells beyond recorded loads stay empty | Agrees with single simulations |
| Session value | Effect of each session on the target day; worst missed sessions are exact because the model is linear | Brute force over all subsets |
| What matters | Sobol indices, 8 scrambled replicates; the whole posterior is one input because its parameters are correlated | Ishigami function; linear closed form |

## 5. Method matrix

| Method | Status | Next gate |
|---|---|---|
| Single-athlete response model | Verified; qualified on synthetic data | Prospective forecasts on real athletes |
| Squad partial pooling | Verified; qualified on synthetic data | Position as a predictor; real squad |
| Plan comparison, groups, match day, below usual | Verified; qualified on synthetic data | Real matches |
| Taper map, session value, sensitivity | Verified | Reliability study for the chosen cell |
| Test–retest change, mixed models, ICC (earlier application) | As documented in the earlier application; not re-qualified here | Bring into the lab when needed |
| Test calendar design | Planned; answerable with the present model | Simulate schedules |
| Position or role effects in general | Not possible with one squad | Several teams |
| Loss and regain over a break | Not possible without a recorded break | Data |
| Critical power, W′, heart-rate variability | Researched only (evidence-methods §4) | Own data and qualification |
| Force–time curves, video, wearables | Researched only (§6) | Separate modality issues |
| Randomised single-athlete experiments | Partly present in the earlier application | Link to the lab |
| Neural ODEs, physics-informed networks | Rejected for now: need far more data or a trusted governing equation | — |
| Acute:chronic workload ratio, injury risk, readiness score, automatic optimum | Rejected | — |

The classic model's own optimum is maximal training followed by complete rest (Ceddia 2026), which is why the app compares plans and does not search for one.
