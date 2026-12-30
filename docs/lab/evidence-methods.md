# Method qualification for athlete modelling, digital twins and scenario simulation

Compiled 2026-12-23. Evidence report for a cited method-qualification matrix.

**Reading level, stated for every reference.** `full text read`; `full text, passages` (I searched the full text and read the relevant passages only); `abstract read`; `partial abstract`; `record only` (title and bibliographic data seen, content not read: use for existence, not for a claim). Text marked **[inference]** is my judgement, not a published result. Text marked **[own calculation]** was computed in this session (section 10).

## 0. Decisions this evidence supports

| Question | Answer | Main support |
|---|---|---|
| Can a free two-component fitness-fatigue model (FFM) be identified for one athlete from sparse CMJ/IMTP/VBT? | No, not in practice. Refuse to interpret its parameters. | [1] [2] [3] [4], section 10 |
| Can any FFM forecast usefully? | Sometimes: in swimming, with weekly or twice-weekly tests over 15–20 training weeks and a low-noise criterion. None found out of sample for human CMJ, IMTP or bar velocity. | [5] [6] [7] |
| First-slice form | One linear-Gaussian state-space model per outcome, measurement error supplied, at most one load term with a fixed decay constant | **[inference]** from [1] [8] [3] [9] |
| Must beat | Last value, athlete mean, EWMA/local level of the outcome, linear trend, then fitness-only with fixed decay | [7] [1], section 10 |
| May it be called a digital twin? | Not with manual, periodic entry and no loop back to the athlete. "Model" or "shadow". | [10] [11] |
| May it recommend an optimal programme or predict injury? | No | [5] [12] [13] |

## 1. Topic A: fitness-fatigue / impulse-response models

### 1.1 Equations
- **FFM**: ŷ(t) = a0 + kG·Σ_{i<t} w(i)·e^{-(t-i)/τG} − kH·Σ_{i<t} w(i)·e^{-(t-i)/τH}; w = daily load, G = fitness, H = fatigue [1].
- **Fitness-only (FOM)**: the same without the H term [1].
- Half-life h and decay constant τ are related by τ = h/ln 2 [1].
- **Recursive form**: g(t) = e^{-1/τ}·(g(t−1) + w(t−1)). With τ fixed, the model is linear in a0, kG, kH, so ordinary least squares or a Kalman filter fits it.
- **Variable dose-response**: the fatigue gain depends on recent load, giving an inverted-U between daily load and performance [14].
- **State-space form**: the FFM can be written as a linear time-variant state-space model, and Kalman feedback improves tracking [8].

### 1.2 Identifiability evidence
| Study | Data | Finding | Read |
|---|---|---|---|
| Marchal 2025 [1] | 7 speed skaters, 10 wk, 35.4±2.2 performances each; 14 skaters, 13 wk, 53.9±5.4 each | Bayesian fit. In the 7-athlete set only 1–4 of 10 chains converged per athlete, and only near the prior peak; no likelihood optimum for τG in 6/7. In the 14-athlete set several athletes had no converging chain (the paper gives 6 in one passage and 5 in another). The FOM converged in all chains. | full text |
| Same | Blocked CV, ≥35 d training, 15 d test, 5 d gap | Adding fatigue cut training RMSE by 0.017 but not CV RMSE (+0.001, p=0.57; second set p=0.41). Authors advise against the FFM for prediction. | full text |
| Hellard 2006 [2] | 9 elite swimmers, 1 season | R² 0.79±0.13, but 95% CIs such as 38 (17–59) d and 19 (6–32) d; parameters highly correlated. Correlations 0.91 (gains) and 0.99 (time constants) are quoted from it by [1]. | abstract |
| Stephens Hemingway 2019 [3] | Simulation, resistance training, 16 wk, 210 scenarios, 10⁴ iterations | Error rises with measurement error and with sparser testing, and the two interact. Even with the model assumed true, a test CV above about 4% will not give satisfactory results. | abstract |
| Stephens Hemingway 2021 [4] | Noise-free refits, quasi-Newton | Only 69.1–70.3% of starts recovered the true parameters (17.6–17.9% for the fitness-delay variant); 275–353 false solutions, often with strong in-sample fit. | abstract |
| Vermeire 2022 [15], 2021 [16] | Cycling/endurance data | Parameters depend on starting values, fitting technique and load metric. Similar error across load metrics, but the derived "most useful training day" differed by up to 19.6 d. | abstract |
| Peng 2023 [17] | 1 runner, Bayesian | More plausible and precise parameters than nonlinear least squares. **[inference]** Part of that precision comes from the prior. | abstract |

Point to carry into the product: **a high in-sample R² is not evidence of identifiability**. Fisher-information standard errors can mislead; profile likelihood is recommended [18]. Structural (noise-free) identifiability is a separate, earlier check [19].

### 1.3 Out-of-sample evidence, including the evidence in favour
| Study | Design | Result | Read |
|---|---|---|---|
| Busso 2023 [5] | 11 swimmers, 61 wk, trials twice weekly, trained on 20 wk | MAPE 2.02±0.65% (next 8 wk) and 2.69±1.23% (next season), Banister. Authors: not satisfactory for individual planning. | abstract |
| Chalencon 2015 [6] | 10 swimmers, 15 wk train, 15 wk test, weekly tests | Bias −0.24%, precision 0.69±0.24% | abstract |
| Mitchell 2020 [7] | 3 swimmers, 1,610 loads, 108 performances | SEE 0.64/0.62 s (Banister) vs **0.57/0.63 s for an EWMA**; rolling average 1.32/1.36 | abstract |
| Imbach 2022 [20] | 7 speed skaters | Elastic net and principal-component regression generalised better than the variable dose-response model | full text, passages |
| Scarf 2019 [12] | Road cyclists, field data | Parameters are rider- and quality-specific; models not appropriate for optimising a schedule | abstract |

### 1.4 Resistance training and force/velocity outcomes
- Busso 1990: 6 elite weightlifters over a year, in-sample relationships only [21].
- Philippe 2015: 11 rats, mixed-effects model, R²=0.53, in-sample [22].
- Duanmu 2026: 12 climbers with session-RPE and CMJ. Many time constants sat on their optimiser bounds, one R² was 1.000, there was no out-of-sample test or naive baseline, and the CMJ term gave almost no RMSE gain [23]. **Use as a cautionary example, not as validation.**
- **I found no study validating an FFM out of sample on human CMJ, IMTP or bar velocity under resistance training.** Absence from my searches is not proof of absence.
- Short-term recovery is real and depends on the protocol: CMJ still reduced at 48 h after 3×8(8) but recovered by 6 h after 3×4(8) [24]; sets to failure slow recovery up to 24–48 h [25]. So hours since the last session must be recorded, or the "trend" may only reflect test timing.

### 1.5 Reliability of the outcomes
CV = coefficient of variation; SEE = standard error of the estimate; TE = typical error; MD95 = 95% minimum difference.

| Measure | Value | Population | Source |
|---|---|---|---|
| CMJ height, between-session | ICC 0.93 [0.81–0.97], CV 3.8% [1.1–6.4], MD95 3.5 cm, MD90 3.0 cm | 16 volleyball players | [26] |
| CMJ height | TE 1.5 cm (CV 5–10%) | Multi-centre force-velocity study | [27] |
| CMJ performance metrics, 24–48 h apart | CV 4.2–11.1%; 24 of 45 metrics had CV ≤10% | n=79 | [28] |
| CMJ and rebound-jump metrics | ICC 0.79–0.98, CV ≤9.83% | 33 active students | [29] |
| CMJ height | prior between-session CV 1.7–6.6% as cited by the paper; smallest detectable difference >7% | 17 adolescents | [30] |
| IMTP peak force (review, 16 studies) | ICC 0.73–0.99 (median 0.96); **CV 0.7–11.1%, median 4.9%**; 58% of CVs ≤5% | Mixed | [31] |
| IMTP peak force, youth (review, 20 studies) | ICC 0.72–0.99, CV 2.0–8.3%; early force CV 5.5–23.3% | 2,095 youth | [32] |
| IMTP peak force, youth basketball | ICC 0.77–0.98, CV 3.4–8.2%; rate of force development ICC <0.50 in 0–50/0–100 ms | n=59 | [33] |
| IMTP rate of force development | CV >15% | Position comparison | [34] |
| Back-squat mean velocity at 40/60/80/90% 1RM | ICC 0.77/0.83/0.83/0.79; SEM 3.9/4.8/5.8/7.9% | n=29 | [35] |
| Bench-press mean velocity at 80/90% 1RM | SEM 7.9/9.9% | n=29 | [35] |
| Squat 1RM: direct vs velocity-predicted | CV 2.1% vs 5.7% (SEE 10.6 kg) | Trained men | [36] |
| Velocity at 1RM | ICC 0.42, CV 22.5% | Trained men | [36] |
| Load-velocity 1RM prediction (individual-participant meta-analysis, 26 studies) | **SEE 9.8% [7.4–12.2]**, bias +3.7% 1RM [0.5–6.9] | Pooled | [37] |
| Velocity sensors, interday (review) | ICC 0.90 [0.85–0.93], study range 0.14–0.99; linear transducers more consistent than inertial units | Pooled | [38] |
| Force-velocity slope from jumps | CV 14–30%, ICC 0.36–0.79 | Multi-centre | [27] |

Implications:
- Typical CVs sit at or above the simulated ~4% limit in [3]. IMTP peak force and CMJ height are the best candidates; velocity at 1RM, rate of force development and force-velocity slope should not drive a model.
- Use the **average** of CMJ trials: it was more sensitive to change than the highest jump across 151 articles [39].
- Do not merge CMJ and IMTP into one latent "fitness": correlations were only r=0.20–0.46 in 112 people [9].
- These are group values. **[inference]** Use them as priors; estimate the athlete's own error from replicate trials and from repeated tests under stable conditions. Within-session replicates miss day-to-day variation, so they give a lower bound.

### 1.6 Error statistics
Definitions: TE = SD(differences)/√2; SEM = SD·√(1−ICC); MDC95 = 1.96·√2·SEM.
- TE is a within-person SD; a retest correlation depends on how varied the sample is [40]. ICC has several forms, and the choice changes the SEM [41].
- TE, confidence intervals and the smallest worthwhile change (SWC) can be combined for individual decisions, but biological variation must be separated from instrument error [42].
- Bayesian alternatives report a probability of exceeding the SWC [43], including an individual serial-testing method that is still a preprint [44].
- **Do not implement magnitude-based inference**: type I error two to six times the standard rate for some sample sizes [45]; see also [46].
- Rules **[inference]**: MDC95 answers "is this change larger than noise?"; SWC answers "would it matter?". Show both. If SWC < TE, a single retest cannot settle the question.
- Worked example **[own calculation]**: with CV 4.9%, MDC95 ≈ 1.96·√2·4.9 ≈ 13.6%; with CV 3.8%, about 10.5%. Averaging m independent test days per occasion divides this by √m.

### 1.7 Qualification card: response model
| Field | Fitness-only state-space (recommended) | Two-component FFM |
|---|---|---|
| Estimand | Athlete's expected test score on a future date, given the past | Same, plus separate fitness and fatigue effects |
| Model | y_t = μ_t + β·g_t(τ fixed) + γ·x_t + ε_t; μ_t = μ_{t−1} + η_t; ε~N(0,σ²_ε) with σ_ε supplied; x = hours since last session (transformed) | Section 1.1 |
| Minimum data **[inference]** | Baselines only below ~10 test days. Load term from ~20 test days over ≥8 weeks with real load variation | Not for a single sparse athlete; research mode only from ~50 test days, and still subject to the profile check |
| Assumptions | Linear, additive, Gaussian, stable measurement protocol, complete load log | Those plus constant gains and time constants |
| Diagnostics | Standardised one-step innovations (mean, variance, autocorrelation), prior-vs-posterior contraction, sensitivity to τ over 20–60 d | Those plus multi-start, profile likelihood, parameter correlations, estimates on bounds |
| Oracle | Kalman log-likelihood and smoothed states vs a direct multivariate-normal computation; statsmodels `UnobservedComponents` | Recursion vs direct convolution; noise-free parameter recovery; reproduce failure of single-start fits |
| Validation | Rolling origin with a gap; baselines in section 1.8 | Same, and must beat fitness-only |
| Legitimate use | Smoothing, change detection with uncertainty, short-horizon forecast | Teaching, simulation, hypothesis generation |
| Refuse when | Load log incomplete; protocol or device changed without a bridge; horizon longer than the validated one; posterior ≈ prior (report "not learned from data") | Any parameter on a bound, multimodal profile, abs(corr) > 0.95, or no out-of-sample gain |

### 1.8 Baselines and scoring
1. Last value carried forward. 2. Athlete mean. 3. EWMA or local level of the outcome. 4. Linear trend. 5. Fitness-only, τ fixed. 6. FFM with both τ fixed. 7. Free FFM.

A model is promoted only if it beats all simpler ones out of sample. Score with RMSE/MAE, a proper score such as CRPS or log score [47], and 50%/90% interval coverage. Leave-one-out CV is too optimistic for forecasting because future data leak in; use leave-future-out [48]. Scale errors by the naive forecast [49]. The gap (5 d in [1]) limits leakage from residual fatigue.

## 2. Topic B: digital twins and VVUQ
- **Definition.** The 2024 US National Academies (NASEM) definition, read as quoted in [10], [50] and [51] (the report page itself was blocked to me): virtual constructs that mimic the structure, context and behaviour of a system, are dynamically updated with data from the physical twin, have predictive capability, and inform decisions that realise value. Two-way interaction is central.
- **Model / shadow / twin**: no automatic data exchange / one-way automatic / two-way automatic [11] [10].
- **Practice falls short**: 18 of 149 health studies (12.08%) met the NASEM criteria and only two mentioned VVUQ [10].
- **Sport**: a 32-paper review found the area less consolidated, mostly with fewer than 20 participants per evaluation [52]. Examples exist in endurance sport [53] [54].
- **Credibility**: the V&V 40 approach scales evidence to the context of use and the consequence of a wrong decision [55]; worked example in [56]. I did not read the ASME standard itself.

| Field | Entry |
|---|---|
| Estimand | Prediction for a named quantity of interest, horizon and context of use |
| Minimum data | Repeated paired predictions and later observations for the same athlete |
| Verification | Analytic cases, step-size/tolerance checks, seeded replay |
| Validation | Prospective: freeze the forecast before the outcome is seen, then score it |
| UQ | Parameter, state, measurement, input (planned vs done load) and model-form uncertainty, listed separately |
| Oracle | Closed-form linear-Gaussian case |
| Refuse when | No context of use; prediction outside observed load range; stale state; "twin" label without automatic updating and a feedback path |

Suggested wording **[inference]**: "athlete model" for manual entry; "digital shadow" once data flow in automatically; "digital twin" only when predictions also feed back into decisions that are tracked and used for updating.

## 3. Topic C: longitudinal, Bayesian, N-of-1 and causal limits

| Field | Linear mixed model | Bayesian hierarchical | N-of-1 / single case |
|---|---|---|---|
| Estimand | Population mean trend; between-athlete variance | Same plus athlete-level posterior | Effect of A vs B **in this athlete** |
| Equation | y_ij = x_ij'β + z_ij'b_i + ε_ij, b_i~N(0,Σ) [57] | Same with priors on β, Σ, σ | y_t = α + δ·A_t + trend + AR(1) error |
| Minimum data | ≥5–7 athletes at the very least; at 3 the variance components were biased and imprecise [58] | Works with fewer, but the prior then matters: default diffuse priors can be severely biased [59] | Several randomised period pairs with washout; one A-B switch is not enough **[inference]** |
| Assumptions | Normal random effects, data missing at random, correct residual correlation | Same plus defensible priors | Reversible effect, limited carry-over, stable condition |
| Diagnostics | Singular fit, boundary variances, residual autocorrelation | R-hat, ESS, divergences, prior/posterior predictive checks [60] [61], simulation-based calibration [62] | Autocorrelation, carry-over, period effects |
| Oracle | Balanced one-way ANOVA gives closed-form REML; compare with lme4 | Conjugate normal-normal posterior | Randomisation test by full enumeration |
| Validation | Leave-athlete-out for new athletes; leave-future-out for known ones | Same plus coverage | Pre-specified analysis; replicate cycles |
| Use | Group effects, borrowing strength | Small squads, individual shrinkage | Individual comparison of two reversible options |
| Refuse when | <5 athletes for variance claims | Non-converged, or conclusion flips under a reasonable prior | No randomisation (then describe, do not infer); slow, irreversible outcomes such as strength gain |

- Maximum likelihood and Bayesian multilevel estimates behave differently in small samples [63]. Report GLMMs completely [64].
- Serial data: ordinary t-tests are wrong when observations are autocorrelated; serial t-tests do better, with caution at few observations [65].
- **Responders**: a different observed change per athlete does not show different true response. Separating them needs repeated periods per person [66].
- **Reporting standards**: CENT 2015 for N-of-1 trials [67] [68]; SCRIBE 2016 for single-case designs [69].
- **Causality**: observational load is confounded by readiness, schedule and coach decisions. Causal claims need a stated target trial and adjustment set [70] [71]. I found no training-load paper using g-methods.
- **ACWR**: reviewers conclude there is no evidence supporting its use in load management or injury reduction [13]; its coupled form creates a spurious correlation (title-level evidence) [72]; the causal chain from load to injury is weakly supported [73]. Prefer exposure/dose language [74].
- Lagged effects: in simulation, a distributed lag non-linear model was the only one of seven methods to recover the true relation [75]; applied to wellbeing in [76]. It needs many more observations than one sparse athlete provides **[inference]**.

## 4. Topic D: critical power, W′ and heart-rate recovery

| Field | Critical power (CP) / W′ | W′ balance | HR / HRV |
|---|---|---|---|
| Estimand | Asymptote CP and finite work W′ | Remaining W′ during intermittent work | Change in resting HRV or post-exercise HR recovery |
| Equation | P = W′/t + CP [77] | Depletes at (P−CP) above CP; exponential recovery below [77] | lnRMSSD; HR drop at 60 s |
| Minimum data | ≥3 maximal efforts of about 2–15 min **[inference on count]** | CP and W′ plus individual recovery trials | Weekly average of near-daily values |
| Assumptions | Hyperbola valid only in range: fails <2 or >15 min, where a power law fits better [78] | Fixed recovery constant, contradicted below | Standard posture, time, breathing |
| Diagnostics | SEE of CP and W′, residuals by duration | Predicted vs actual exhaustion | Compare change with own CV |
| Oracle | Exact recovery from noise-free points; linear work-time form must agree | Closed form for constant-power segments; differential vs integral form differ by assumption [79] | RMSSD on a hand-computed RR series |
| Validation | Predict a held-out effort | Predict a held-out exhaustion | Repeatability in the athlete |
| Refuse when | <3 efforts, durations out of range, submaximal efforts | Using published τ without individual fitting | Artefacts, single readings, different protocol |

- Field CP: CV 2.4–6.5%, SEE 4.5–5.8% [80]. The 3-min all-out test was not a valid CP measure on an isokinetic ergometer [81]. CP falls about 10% after 2 h of heavy exercise (range <1–32%) [82], so a fresh CP should not be used late in long sessions. Background: [83].
- Published W′ recovery equations failed to predict exhaustion in 13 cyclists [84]. Bi-exponential recovery fitted better (AICc 30.2 vs 72.2) [85]. Recovery slows with repeats, and the balance model fitted repeated ramps poorly; reconstitution CV ≤9.2% overall [86]. Model forms disagree [87].
- Running analogue (critical speed, D′): 124 studies and no methodological consensus [88].
- HRV: weekly lnRMSSD CV 5.4±0.7% [89]; time-domain indices 4–17%, spectral 7–27%, ratios 41–82%; HR recovery CV 15–32% [90]. So do not use LF/HF ratios. HR recovery review: [91].

## 5. Topic E: uncertainty, sensitivity, scenarios and decisions

### 5.1 Monte Carlo and quasi-Monte Carlo
- Plain MC error scales as N^(−1/2). Scrambled nets reach variance of order n^(−3)(log n)^(s−1) for smooth integrands [92].
- Use powers of two, scramble, and do not drop the first Sobol point [93]. Independent scrambles give the error estimate.

### 5.2 Sobol indices
With matrices A, B and A_B^(j) (A with column j from B):
- S1_j = mean[f(B)·(f(A_B^(j)) − f(A))]/V; ST_j = mean[(f(A) − f(A_B^(j)))²]/(2V) [94] [95].
- The total-order form is usually credited to Jansen [96]. Jansen, Janon/Monod and Azzini–Rosati estimators performed best for total order [97]; see also [98] [99].
- Cost N(D+2), or N(2D+2) with second order [94].
- **Oracle: Ishigami function** [100], f = sin x1 + 7 sin²x2 + 0.1 x3⁴ sin x1 on [−π, π]³. **[own calculation]** V = 13.844588; S1 = (0.313905, 0.442411, 0); ST = (0.557589, 0.442411, 0.243684). At N=1,024 the RMSE over 50 seeds was 0.017–0.045 (MC) and 0.003–0.010 (scrambled Sobol).

### 5.3 Correlated inputs
Standard Sobol indices assume independent inputs. Load volume, intensity and frequency are not independent. Use Shapley effects [101], for which faster estimators exist [102], or group the correlated inputs. Oracle: linear-Gaussian model with a known covariance.

### 5.4 Robust choice, regret and value of information
- Minimax regret: choose argmin_a max_s [max_a' U(a',s) − U(a,s)] [103] [104]. The answer depends on which scenarios and options are listed, so show the list. I found no sport application.
- EVPI = E_θ[max_a U(a,θ)] − max_a E_θ[U(a,θ)]. EVPPI replaces the inner term with a conditional expectation. The maximum of noisy MC means is biased upward [105], so report inner sample size or use a method that avoids nesting [106] [107]. Good practice: [108] [109].
- Oracle: two actions with normal net benefit has a closed-form EVPI.
- Use here **[inference]**: rank which test to add next. Refuse without an explicit utility from the user.

### 5.5 Virtual athletes
Models of this kind are rarely identifiable, so many parameter sets fit equally well; select a virtual population that matches observed distributions [110] [111]. Virtual athletes test software and study designs. They are **not evidence about real athletes** and must be labelled synthetic in every export.

### 5.6 Qualification card
| Field | Entry |
|---|---|
| Estimand | Distribution of an outcome under a stated scenario, conditional on the model |
| Minimum | Until the reported quantile's MC error is below display precision; ≥1,024 base points for Sobol, then check convergence |
| Diagnostics | Repeat scrambles, bootstrap CI, small negative S1 flagged, not hidden |
| Validation | Oracle tests above; scenario forecasts need the prospective test in section 2 |
| Refuse when | Scenario outside the observed load range; correlated inputs treated as independent; ranking options whose intervals overlap |

## 6. Topic F: waveforms and scientific machine learning

| Method | Estimand | Minimum / data | Oracle | Use | Refuse when |
|---|---|---|---|---|---|
| SPM (1D random field) | Where along a curve two mean waveforms differ | Time-normalised, registered curves; enough subjects for a smooth residual field | Compare with a permutation test; simulated smooth Gaussian fields for false-positive rate | CMJ/IMTP force-time curves, group or paired | One athlete with few trials; unregistered phases |
| Functional data analysis | Modes of curve variation; curve reliability | Dense curves | Known basis recovery | Shape description, curve ICC | Interpreting components as mechanisms |
| Gaussian process | Posterior over a function | ~10+ points per athlete; kernel chosen in advance **[inference]** | Closed-form posterior; a Matérn-1/2 GP equals an AR(1)/OU state-space model | Irregular time series, interpolation | Long extrapolation |
| Neural ODE | Learned dynamics | Very large datasets | Known ODE recovery | Not for this product now | Sparse athlete data |
| PINN | ODE/PDE solution or inverse parameters | Trusted governing equation | Numerical ODE solver | Not justified: a solver is simpler | No accepted governing equation, as in training response |

- SPM validity under non-uniform smoothness has been studied [112]; two-way designs [113]; Bayesian form [114]. In 32 people SPM found interactions that peak-force analysis missed [115]. Curve-level ICC exists [116].
- Multi-task GPs share information between individuals on irregular grids [117].
- Neural ODEs [118]. The successful personalised heart-rate example used **270,707 workouts from 7,465 people** [119], which shows the data scale required.
- PINNs have documented training failures even on simple problems [120] [121]. The musculoskeletal example identifies parameters where equations are known [122].

## 7. Topic G: open datasets
Licence shown only when I saw it at the stated place. I read metadata only: **no file was downloaded or inspected**.

| Dataset | Content | Licence seen | Fit |
|---|---|---|---|
| figshare 34588998 (10.6084/m9.figshare.34588998) | 96 collegiate badminton players, 10 monitoring weeks, 960 athlete-weeks; weekly CMJ change, session-RPE load, HRV, sleep, recovery scale; one 286 kB xlsx | CC BY 4.0 in DataCite record; the figshare API licence field was empty | **Best candidate found.** Weekly CMJ plus load. Published R² 0.448 mostly from same-day recovery ratings, so it is estimation, not forecasting. Not resistance-training specific |
| Zenodo 23674963 | 10 youth swimmers, pre/post 6-wk jump-squat block, 3 jumps per occasion, code | CC BY 4.0 (Zenodo) | Typical error and paired change |
| Zenodo 22184533 | Raw data and R code on 1RM-prediction error in squat, bench, deadlift | CC BY 4.0 (DataCite) | Load-velocity validation |
| Zenodo 15205417 | 30 elite soccer players, crossover, 3 time points; CMJ, HRV, RPE, GPS | CC BY 4.0 (Zenodo) | Mixed models |
| Zenodo 17881835 | 45 youth players, 12-wk trial, pre/post CMJ | CC BY 4.0 (Zenodo) | Group change |
| Zenodo 25409570 | CMJ force-time recovery after running and cycling | CC BY 4.0 (Zenodo) | Short-term fatigue term; design not read |
| Zenodo 10975077 | Wearable CMJ signals, 119 + 347 jumps | CC BY 4.0 (Zenodo) | Waveforms |
| figshare 28624694 | 20 men, 6 wk velocity- vs percentage-based squat training, pre/post | CC BY 4.0 (DataCite) | Group change |
| SoccerMon [123] | Two women's elite teams, 2 seasons; 33,849 subjective and 10,075 GPS reports | CC BY 4.0 (stated in the article) | Load and wellness pipeline; no CMJ seen |
| PMData | 16 people, 5 months, wellness, session-RPE, wearable | **Conflict**: the Hugging Face mirror header says CC BY 4.0, its text says CC BY-NC 4.0 | Do not bundle until resolved |
| GoldenCheetah OpenData (10.17605/OSF.IO/6HFPZ) | Endurance activity files | CC0 1.0 (OSF API) | Power-duration, CP |
| OpenPowerlifting | 4.1 M competition rows (18 Dec 2026), named lifters | Data waived to the public domain (project README) | Long 1RM series per person; no training load. Personal names need a privacy decision |

**No open dataset was found with long, repeated CMJ/IMTP/bar velocity plus resistance-training exposure per athlete.** The first slice therefore needs synthetic data for verification and the user's own data for validation.

## 8. Topic H: software (PyPI JSON metadata, read 2026-12-23)
"Wheel" means a cp312 win_amd64 or pure-Python wheel is listed. **I did not install any of these.**

| Package | Version (date) | Licence | Python | Windows 3.12 wheel | Notes |
|---|---|---|---|---|---|
| statsmodels | 0.15.0 (2026-08-27) | BSD-3 | ≥3.10 | yes, 11 MB | Mixed models and state space; first choice. Paper [124] |
| scipy | 1.18.1 (2026-08-21) | BSD-type (field shows copyright text only) | ≥3.12 | yes, 37 MB | `stats.qmc`, optimisers |
| scikit-learn | 1.10.0 (2026-12-09) | BSD-3 | ≥3.12 | yes, 9 MB | GP regression, CV |
| SALib | 1.6.0 (2026-09-19) | MIT | ≥3.10 | pure Python | Needs numpy ≥2, matplotlib, pandas |
| PyMC | 6.5.1 (2026-12-19) | Apache-2.0 | 3.12–3.15 | pure Python | Pulls PyTensor and ArviZ 1.x. Paper [125] |
| PyTensor | 3.4.1 (2026-12-04) | BSD-3 | 3.12–3.15 | yes, 2 MB | Requires numba (llvmlite wheel 42 MB) |
| ArviZ | 1.4.0 (2026-12-21) | Apache | ≥3.12 | pure Python | Split into base/stats/plots. Paper [126] |
| nutpie | 0.16.11 (2026-06-30) | MIT | ≥3.12 | yes, 10 MB | Fast sampler; many dependencies (pyarrow, zarr) |
| emcee | 3.1.6 (2024-04-19) | MIT | any | pure Python | numpy only. Paper [127] |
| filterpy | 2.0.0 (2026-10-26) | MIT | not stated | pure Python | Teaching-style filters |
| pykalman | 0.11.2 (2026-01-31) | BSD, one file under separate terms | 3.10–3.14 | pure Python | EM for linear-Gaussian models |
| simdkalman | 1.0.4 (2023-12-16) | MIT | any | pure Python | numpy only; many series at once |
| spm1d | 0.5.1 (2026-12-04) | **GPL-3.0-or-later** | ≥3.10 | pure Python | Licence review before bundling |
| jaxlib / torch | 0.12.2 / 2.16.0 | Apache-2.0 / mixed | ≥3.12 / ≥3.11 | yes, 70 / 132 MB | Heavy; not needed |
| cmdstanpy | 2.0.0 (2026-12-15) | BSD-3 | ≥3.10 | pure Python | Drives CmdStan, a separate C++ toolchain (from general knowledge, not checked) |

- PyMC's current install page (GitHub main) recommends `pip`, treats the C backend as legacy (conda recommended for it) and prefers nutpie. So a C compiler appears no longer necessary by default. That is my reading, not a tested result. Numba compiles at run time, so expect first-run delay and test it inside a frozen desktop build.
- **Recommendation [inference]**: statsmodels + scipy + numpy for the first slice. A linear-Gaussian model with fixed τ has an exact Kalman likelihood, so MCMC is unnecessary. Put uncertainty on the 2–3 variance/gain parameters by grid integration, or with emcee. Add PyMC later as an optional component for hierarchical squads.

## 9. Product claims

| Allowed | Conditional | Not allowed |
|---|---|---|
| "Change larger than measurement error" with TE source shown | "Forecast" once it beats the baselines prospectively for that athlete | "Optimal programme" |
| "Smoothed trend with 90% interval" | "Load-associated" with an observational label | "Fitness" and "fatigue" as measured quantities |
| "Scenario under model assumptions" | "Digital shadow" with automatic inflow | "Digital twin" for manual entry |
| "Synthetic athlete" clearly labelled | "Individual effect" from a randomised N-of-1 | Injury risk, ACWR zones, "responder" from one pre/post |

## 10. Own calculations
The two short scripts were not kept. Python 3.11.9, numpy 2.4.4, scipy 1.17.1, seed 20261223. **Not peer reviewed; synthetic; one load pattern (3 sessions/week with a 4-week cycle).**

Set-up: the two-component model is **true**; baseline 100; τ1=45 d; τ2=2 or 10 d; one session costs about 4% at 24 h; noise SD 2 or 4 units (≈ CV%).

**Cramér–Rao relative SE (%) at noise 4** (best case for an unbiased estimator, local approximation):

| Weeks × tests/wk | τ2=2: k1, τ1, k2, τ2 | τ2=10: k1, τ1, k2, τ2 |
|---|---|---|
| 12 × 1 (n=12) | 243, 275, 3698, 2020 | 577, 432, 152, 299 |
| 12 × 3 (n=36) | 95, 118, 162, 133 | 259, 193, 77, 133 |
| 24 × 3 (n=72) | 52, 45, 109, 89 | 79, 44, 31, 61 |
| 24 × 7 (n=168) | 34, 29, 26, 39 | 48, 27, 19, 34 |

corr(k1, τ1) was −0.96 to −1.00 in every design. Weekly tests always on the same weekday cannot see a 2-day fatigue term at all.

**Four-week-ahead RMSE against the true curve, noise 4, 400 replicates:**

| Case | Free FFM | FFM, τ fixed | Fitness-only, τ fixed | Mean | Last | EWMA | Trend |
|---|---|---|---|---|---|---|---|
| τ2=2, 12 wk × 1 | 6.24 | 2.24 | 2.24 | 4.47 | 4.15 | 2.68 | 3.81 |
| τ2=2, 12 wk × 3 | 2.02 | 1.34 | 1.47 | 4.73 | 3.90 | 2.02 | 2.84 |
| τ2=2, 24 wk × 3 | 1.19 | 0.92 | 1.22 | 4.22 | 4.17 | 1.92 | 2.89 |
| τ2=10, 12 wk × 1 | 5.90 | 3.61 | 3.86 | 8.91 | 5.45 | 5.29 | 3.50 |
| τ2=10, 12 wk × 3 | 2.41 | 2.60 | 3.19 | 9.03 | 4.31 | 3.24 | 2.58 |
| τ2=10, 24 wk × 3 | 1.30 | 1.47 | 1.90 | 8.10 | 4.02 | 2.15 | 4.76 |

Reading:
- With weekly tests, the free FFM is worse than an EWMA **even though it is the true model**.
- With three tests a week it becomes competitive, and with slow fatigue it can win. The case against it rests on sparse data, not on the model being useless in principle.
- The fixed-τ columns are flattered: τ1 was fixed at its true value (45 d) and τ2 at 3 d. Real athletes will not be so kind.
- With slow fatigue and weekly tests, a plain linear trend beat both fixed-τ models. Keep it as a baseline.

## 11. Not verified
- **Blocked or not read**: NASEM report page; ASME V&V 40 text; full texts of [3], [2], [44], [17]. Where only an abstract was read, methods and exclusions were not checked.
- [3]: the symbol before "4%" was lost in the abstract; I read it as approximately 4%.
- Believed but not located in this session: a published W′ test-retest CV for the standard protocol; the original Banister 1975 paper; a primary source for the 0.2×SD smallest worthwhile change; a training-load study using g-methods.
- Minimum-observation thresholds marked [inference] have no direct published source. Replace them with simulation at the user's own test schedule.
- Dataset contents, row counts and usability were not inspected. Package installs, frozen-build behaviour and transitive licences were not tested.

## 12. References
1. Marchal et al. 2025. Sci Rep 15:3706. doi:10.1038/s41598-025-88153-7. PMID 39881202. *full text read*
2. Hellard et al. 2006. J Sports Sci 24:509-20. doi:10.1080/02640410500244697. PMID 16608765. *abstract read*
3. Stephens Hemingway et al. 2019. Int J Sports Sci Coach. doi:10.1177/1747954119887721. *abstract read*
4. Stephens Hemingway, Swinton, Ogorek 2021. Preprint. doi:10.31236/osf.io/dx7gm. *abstract read*
5. Busso, Chalencon 2023. Med Sci Sports Exerc 55:1274-85. doi:10.1249/MSS.0000000000003139. PMID 36791017. *abstract read*
6. Chalencon et al. 2015. Eur J Appl Physiol. doi:10.1007/s00421-014-3035-2. PMID 25359446. *abstract read*
7. Mitchell et al. 2020. Eur J Sport Sci. doi:10.1080/17461391.2020.1719211. PMID 31955652. *abstract read*
8. Kolossa et al. 2017. Int J Comput Sci Sport. doi:10.1515/ijcss-2017-0010. *abstract read*
9. Merrigan et al. 2020. Sports 9:4. doi:10.3390/sports9010004. *abstract read*
10. Tudor et al. 2025. npj Digit Med. doi:10.1038/s41746-025-01910-w. PMC12484800. *full text, passages*
11. Kritzinger et al. 2018. IFAC-PapersOnLine 51(11):1016-22. doi:10.1016/j.ifacol.2018.08.474. *abstract read*
12. Scarf et al. 2019. Preprint. doi:10.48550/arxiv.1902.02061. *abstract read*
13. Impellizzeri et al. 2020. Int J Sports Physiol Perform 15:907-13. doi:10.1123/ijspp.2019-0864. PMID 32502973. *abstract read*
14. Busso 2003. Med Sci Sports Exerc 35:1188-95. doi:10.1249/01.MSS.0000074465.13621.37. PMID 12840641. *abstract read*
15. Vermeire et al. 2022. Int J Sports Physiol Perform 17:810-3. doi:10.1123/ijspp.2021-0494. PMID 35320776. *abstract read*
16. Vermeire et al. 2021. Int J Sports Physiol Perform 16:1261-9. doi:10.1123/ijspp.2020-0662. PMID 33691278. *abstract read*
17. Peng et al. 2023. Preprint doi:10.51224/srxiv.246; journal version doi:10.1080/24748668.2023.2268480. *abstract read*
18. Wieland et al. 2021. Curr Opin Syst Biol. doi:10.1016/j.coisb.2021.03.005. *abstract read*
19. Villaverde et al. 2016. PLoS Comput Biol. doi:10.1371/journal.pcbi.1005153. *abstract read*
20. Imbach et al. 2022. Sci Rep. doi:10.1038/s41598-022-05392-8. PMC8799698. *full text, passages*
21. Busso et al. 1990. Eur J Appl Physiol 61:48-54. doi:10.1007/BF00236693. PMID 2289497. *abstract read*
22. Philippe et al. 2015. doi:10.1155/2015/914860. *abstract read*
23. Duanmu et al. 2026. Appl Sci. doi:10.3390/app16157692. *full text, passages*
24. González-Badillo et al. 2016. Int J Sports Med 37:295-304. doi:10.1055/s-0035-1564254. PMID 26667923. *abstract read*
25. Morán-Navarro et al. 2017. Eur J Appl Physiol 117:2387-99. doi:10.1007/s00421-017-3725-7. PMID 28965198. *abstract read*
26. González-García et al. 2024. Appl Sci 14:2662. doi:10.3390/app14062662. *abstract read*
27. Lindberg et al. 2021. PLoS One. doi:10.1371/journal.pone.0245791. *abstract read*
28. Aničić et al. 2023. Life 13:190. doi:10.3390/life13010190. PMID 36676138. *abstract read*
29. Xu et al. 2023. J Strength Cond Res 38:e150-9. doi:10.1519/jsc.0000000000004687. *abstract read*
30. Thomas et al. 2017. Sports 5:15. doi:10.3390/sports5010015. PMC5969001. *full text, passages*
31. Grgic, Scapec, Mikulic 2022. Biol Sport 39:407-14. doi:10.5114/biolsport.2022.106149. PMID 35309521. *abstract read*
32. Bruno et al. 2025. Int J Sports Sci Coach. doi:10.1177/17479541251351840. *abstract read*
33. Kamada et al. 2026. J Sports Sci Med 25:556. doi:10.52082/jssm.2026.556. *abstract read*
34. Guppy et al. 2018. Sports 6:162. doi:10.3390/sports6040162. *abstract read*
35. Orange et al. J Strength Cond Res. doi:10.1519/jsc.0000000000002715. *abstract read*
36. Banyard, Nosaka, Haff 2017. J Strength Cond Res 31:1897-904. doi:10.1519/jsc.0000000000001657. *abstract read*
37. Greig et al. 2023. Sports Med. doi:10.1007/s40279-023-01854-9. PMC10432349. *abstract read*
38. Claassen et al. 2026. Sports Med Open. doi:10.1186/s40798-026-01102-0. PMC13542044. *full text, passages*
39. Claudino et al. 2017. J Sci Med Sport. doi:10.1016/j.jsams.2016.08.011. PMID 27663764. *abstract read*
40. Hopkins 2000. Sports Med 30:1-15. doi:10.2165/00007256-200030010-00001. PMID 10907753. *abstract read*
41. Weir 2005. J Strength Cond Res. doi:10.1519/15184.1. PMID 15705040. *abstract read*
42. Swinton et al. 2018. Front Nutr. doi:10.3389/fnut.2018.00041. *abstract read*
43. Wilson et al. 2022. J Sports Sci. doi:10.1080/02640414.2022.2100676. *abstract read*
44. Ward et al. 2025. medRxiv preprint. doi:10.1101/2025.09.22.25336149. *abstract read*
45. Sainani 2018. Med Sci Sports Exerc. doi:10.1249/MSS.0000000000001645. PMID 29683920. *abstract read*
46. Lohse et al. 2020. PLoS One. doi:10.1371/journal.pone.0235318. *abstract read*
47. Gneiting, Raftery 2007. J Am Stat Assoc 102:359-78. doi:10.1198/016214506000001437. *abstract read*
48. Bürkner et al. 2020. J Stat Comput Simul. doi:10.1080/00949655.2020.1783262. *abstract read*
49. Hyndman, Koehler 2006. Int J Forecast. doi:10.1016/j.ijforecast.2006.03.001. *record only*
50. Sel et al. 2025. npj Digit Med 8:40. doi:10.1038/s41746-025-01447-y. PMID 39825103. *full text, passages*
51. An et al. 2024. doi:10.48550/arxiv.2405.05301. PMC11100920. *full text, passages*
52. Barricelli et al. 2026. Behav Inf Technol. doi:10.1080/0144929x.2026.2660222. *abstract read*
53. Hliš et al. 2024. Expert Syst Appl. doi:10.1016/j.eswa.2024.125104. *abstract read*
54. Lukač et al. 2022. Appl Sci. doi:10.3390/app122412741. *abstract read*
55. Morrison et al. 2019. ASAIO J. doi:10.1097/mat.0000000000000996. PMC6493688. *abstract read*
56. Aldieri et al. 2023. Comput Methods Programs Biomed. doi:10.1016/j.cmpb.2023.107727. *abstract read*
57. Bates et al. 2015. J Stat Softw 67(1). doi:10.18637/jss.v067.i01. *abstract read*
58. Moeyaert et al. 2017. Psychol Methods. doi:10.1037/met0000136. *abstract read*
59. Smid et al. 2019. Struct Equ Modeling. doi:10.1080/10705511.2019.1577140. *abstract read*
60. Gabry et al. 2019. J R Stat Soc A. doi:10.1111/rssa.12378. *abstract read*
61. Gelman et al. Bayesian Workflow. arXiv 2011.01808. *abstract read*
62. Modrák et al. 2023. Bayesian Anal. doi:10.1214/23-ba1404. *abstract read*
63. Browne, Draper 2006. Bayesian Anal. doi:10.1214/06-ba117. *abstract read*
64. Casals et al. 2025. doi:10.1177/22150218251384557. *abstract read*
65. Tang et al. 2020. PLoS One. doi:10.1371/journal.pone.0228077. *abstract read*
66. Senn 2016. Stat Med 35:966-77. doi:10.1002/sim.6739. PMID 26415869. *abstract read*
67. Vohra et al. 2015. CENT statement. BMJ. doi:10.1136/bmj.h1738. PMID 25976398. *record only*
68. Vohra et al. 2016. CENT 2015 statement (parallel publication). J Clin Epidemiol. doi:10.1016/j.jclinepi.2015.05.004. PMID 26272792. *abstract read*
69. Tate et al. 2016. SCRIBE. Phys Ther. doi:10.2522/ptj.2016.96.7.e1. *abstract read*
70. Hernán, Robins 2016. Am J Epidemiol 183:758-64. doi:10.1093/aje/kwv254. PMID 26994063. *partial abstract*
71. Pearl 1995. Biometrika 82:669-88. doi:10.1093/biomet/82.4.669. *record only*
72. Lolli et al. 2019. Br J Sports Med. doi:10.1136/bjsports-2017-098110. PMID 29101104. *record only*
73. Kalkhoven et al. 2021. Sports Med. doi:10.1007/s40279-020-01413-6. *abstract read*
74. Impellizzeri et al. 2023. Sports Med. doi:10.1007/s40279-023-01833-0. *abstract read*
75. Bache-Mathiesen et al. 2022. BMJ Open Sport Exerc Med. doi:10.1136/bmjsem-2022-001342. PMID 35722043. *abstract read*
76. Crewther et al. 2025. Biol Sport. doi:10.5114/biolsport.2025.139080. *abstract read*
77. Skiba et al. 2012. Med Sci Sports Exerc. doi:10.1249/MSS.0b013e3182517a80. PMID 22382171. *abstract read*
78. Drake et al. 2023. Eur J Appl Physiol. doi:10.1007/s00421-023-05274-5. *abstract read*
79. Skiba, Clarke 2021. Int J Sports Physiol Perform. doi:10.1123/ijspp.2021-0205. *abstract read*
80. Karsten et al. 2015. Eur J Appl Physiol 115:197-204. doi:10.1007/s00421-014-3001-z. PMID 25260244. *abstract read*
81. Karsten et al. 2014. Int J Sports Med. doi:10.1055/s-0033-1349093. *abstract read*
82. Jones 2023. J Physiol. doi:10.1113/jp284205. *abstract read*
83. Poole et al. 2016. Med Sci Sports Exerc. doi:10.1249/mss.0000000000000939. *abstract read*
84. Welburn et al. 2025. Eur J Appl Physiol. doi:10.1007/s00421-025-05912-0. *abstract read*
85. Chorley et al. 2021. Eur J Appl Physiol 122:677-89. doi:10.1007/s00421-021-04874-3. *abstract read*
86. Chorley et al. 2019. Int J Sports Physiol Perform 14:149-55. doi:10.1123/ijspp.2018-0256. PMID 29952673. *abstract read*
87. Townsend et al. 2017. Front Physiol. doi:10.3389/fphys.2017.00180. *abstract read*
88. Anderson et al. 2026. Sports Med. doi:10.1007/s40279-026-02410-x. *abstract read*
89. Bellenger et al. 2022. Sensors 22:6723. doi:10.3390/s22186723. *abstract read*
90. Al Haddad et al. 2011. Int J Sports Med 32:598-605. doi:10.1055/s-0031-1275356. PMID 21574126. *abstract read*
91. Daanen et al. 2012. Int J Sports Physiol Perform. doi:10.1123/ijspp.7.3.251. *abstract read*
92. Owen 1997. Ann Stat. doi:10.1214/aos/1031594731. *abstract read*
93. Owen 2022. On dropping the first Sobol' point. doi:10.1007/978-3-030-98319-2_4. *record only*
94. SALib source, `analyze/sobol.py`, GitHub main branch. *source code read*
95. Saltelli et al. 2010. Comput Phys Commun 181:259-70. doi:10.1016/j.cpc.2009.09.018. *record only*
96. Jansen 1999. Comput Phys Commun 117:35-43. doi:10.1016/S0010-4655(98)00154-4. *record only*
97. Puy et al. 2021. Int J Uncertain Quantif. doi:10.1615/int.j.uncertaintyquantification.2021038133. *abstract read*
98. Azzini et al. 2021. Environ Model Softw. doi:10.1016/j.envsoft.2021.105167. *abstract read*
99. Lo Piano et al. 2020. Reliab Eng Syst Saf. doi:10.1016/j.ress.2020.107300. *record only*
100. Ishigami, Homma 1990. Proc ISUMA 398-403. doi:10.1109/ISUMA.1990.151285. *record only*
101. Iooss, Prieur 2019. Int J Uncertain Quantif. doi:10.1615/int.j.uncertaintyquantification.2019028372. *abstract read*
102. Plischke et al. 2021. doi:10.1137/19m1304738. *abstract read*
103. Shah 2012. World Bank WPS6193. doi:10.1596/1813-9450-6193. *abstract read*
104. DeCanio et al. 2022. NBER w29716. doi:10.3386/w29716. *abstract read*
105. Brennan et al. 2007. Med Decis Making. doi:10.1177/0272989x07302555. *abstract read*
106. Goda 2016. arXiv 1604.01120. *abstract read*
107. Madan et al. 2014. Med Decis Making. doi:10.1177/0272989x13514774. *abstract read*
108. Fenwick et al. 2020. Value Health. doi:10.1016/j.jval.2020.01.001. *record only*
109. Rothery et al. 2020. Value Health 23:277-86. doi:10.1016/j.jval.2020.01.004. *record only*
110. Allen et al. 2016. CPT Pharmacometrics Syst Pharmacol. doi:10.1002/psp4.12063. *abstract read*
111. Cheng et al. 2022. doi:10.1007/978-1-0716-2265-0_8. *abstract read*
112. Pataky et al. 2019. J Biomech. doi:10.1016/j.jbiomech.2019.05.018. *record only*
113. Pataky et al. 2015. J Biomech. doi:10.1016/j.jbiomech.2015.02.051. *record only*
114. Serrien et al. 2019. doi:10.1080/23335432.2019.1597643. *abstract read*
115. Hughes et al. 2021. J Strength Cond Res. doi:10.1519/jsc.0000000000003955. *abstract read*
116. Seydi et al. 2024. J Biomech. doi:10.1016/j.jbiomech.2024.112232. *abstract read*
117. Leroy et al. 2022. Mach Learn. doi:10.1007/s10994-022-06172-1. *abstract read*
118. Chen et al. 2018. arXiv 1806.07366. *abstract read*
119. Nazaret et al. 2023. npj Digit Med 6:207. doi:10.1038/s41746-023-00926-4. PMID 37968567. *abstract read*
120. Krishnapriyan et al. 2021. arXiv 2109.01050. *abstract read*
121. Basir 2023. Commun Comput Phys. doi:10.4208/cicp.oa-2022-0239. *abstract read*
122. Taneja et al. 2022. J Biomech Eng. doi:10.1115/1.4055238. *abstract read*
123. SoccerMon. Sci Data 2024. doi:10.1038/s41597-024-03386-x. PMC11139986. *full text, passages*
124. Seabold, Perktold 2010. doi:10.25080/majora-92bf1922-011. *abstract read*
125. Abril-Pla et al. 2023. PeerJ Comput Sci. doi:10.7717/peerj-cs.1516. *abstract read*
126. Kumar et al. 2019. J Open Source Softw. doi:10.21105/joss.01143. *abstract read*
127. Foreman-Mackey et al. 2013. PASP. doi:10.1086/670067. *abstract read*
