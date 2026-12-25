# Field research: what practitioners ask that an athlete-modelling lab could answer

Searched 2026-12-23 (PubMed, Consensus, general web). Reading level is marked on every source:

- **[FT-x]** full text retrieved, only the tables or passages used here were extracted (not read end to end)
- **[WEB]** article page read through an automated page reader; figures were not checked by eye
- **[ABS]** abstract only
- **[CALC]** my own arithmetic or simulation, not a published value

Citations use short keys, e.g. (Silva 2018); the full list with DOI/link is in section 9.

Status labels in table (a) judge whether *exposure + CMJ/IMTP/bar-velocity histories* contain the information needed. I did not inspect the product, so they do not say that a feature already exists. "Answerable now" always means: with uncertainty shown, and only where the athlete's model beats a simple baseline out of sample.

---

## (a) Real practitioner questions

The questions are my wording, derived from the cited surveys and studies. Except where the citation is a practitioner survey, they are inferred from what the applied literature studies, not quoted from staff.

| # | Question | Who asks | Unit | Decision and horizon | Data needed | Computation | Status and reason | Citation |
|---|---|---|---|---|---|---|---|---|
| 1 | Has this athlete really changed, or is it test noise? | S&C, sport scientist | athlete | Adjust training; days to weeks | Repeated CMJ/IMTP/velocity, test error | Posterior for change vs own baseline; P(change > meaningful amount) | **answerable now**. Tracking change is what staff value most (91%) | Asimakidis 2026; Shaw 2026; Grgic 2021 |
| 2 | Who is back to their own baseline by match day (or in 48/72/96 h)? | Fitness coach, head coach | athlete; hand-picked set | Session content, minutes; 1-4 days | Match exposure, dated CMJ, baseline | Recovery curve per athlete; P(within own normal band on date) | **answerable now** for test recovery. Not for soreness, muscle damage or "ready to play" | Silva 2018; Brownstein 2017; Drayton 2025 |
| 3 | Who is best placed for the crucial match? | Head coach | squad, position | Selection; days | As 2, plus tactical, medical, skill inputs | Reframe: rank by P(physical test status at/above own baseline), with rank intervals | **answerable now only as reframed**; the literal form **should be refused**: test status is not match performance, and selection rests on much more | Fiander 2021; Evans 2021; Barrientos 2022 |
| 4 | How do we prepare the few players who will carry many minutes? | Fitness coach | hand-picked set | 2-8 week plan | Planned minutes, match RPE, training load, tests | Simulate each player under 2-3 staff-written plans with high match load; compare test trajectory and P(below baseline) on each match date | **answerable now** as plan comparison, if planned load lies within loads already observed. Beyond that range: **needs new model** | Julian 2021; Oliveira 2019; Busso 2023 |
| 5 | We play 3 matches in 8 days: what happens to each player if we rotate vs not? | Head coach, performance lead | squad | Rotation; 1-2 weeks | Fixture list, minutes scenarios, recovery curves | Scenario simulation of minutes allocation; count of players below own band per match | **answerable now** for CMJ/strength status; **needs new model** for running output. Do not output injury | Page 2023; Julian 2021 |
| 6 | Are the non-starters doing enough? How big should the top-up be? | S&C, fitness coach | squad status group | Next-day session; weekly | Minutes, session RPE x duration, (GPS for sprint exposure) | Weekly load gap vs starters; load needed to close it; simulated test effect | **answerable now** for internal load; **needs new model/data** for high-speed running, which is the deficit staff try to fix | Hills 2020a; Hills 2020b; Oliveira 2023; Ribeiro 2025 |
| 7 | One shared session for everyone: which of these plans suits the group best, and who does it suit worst? | Fitness coach | squad or group | Next session / microcycle | Individual models, candidate plans | Same plan through every athlete; report group mean, spread, worst-off athletes, P(plan A better than B) per athlete | **answerable now** for comparing given plans. Automatic optimisation **needs new model** (see 18) | Rakovic 2018; Connor 2021 |
| 8 | Do forwards recover more slowly than backs/midfielders? | Sport scientist | position | Position-specific week; season | Tests + exposure + position for enough players | Hierarchical model with position effect; group difference with interval | **answerable now for "these forwards"**; for forwards in general **needs new model** and more teams | Freire 2021; Izquierdo 2020; Naughton 2021 |
| 9 | How does this player compare with others in the same role or body size? | S&C, recruitment | athlete vs position | Training priority; season | Tests, body mass, position | Position-within-group percentile with interval; show raw, per kg and allometric | **answerable now**. State the exponent and check residual mass correlation | Suchomel 2020; Oba 2014; Crewther 2009; Czyz 2026 |
| 10 | What should this athlete work on: strength, power or speed? | S&C | athlete | Next block; 4-12 weeks | IMTP, CMJ, load-velocity | Profile vs own history and peers | **answerable now** as description. "This focus will give the larger gain" **needs new model**: an individualised sprint programme did not beat a generic one (n=17) | Rakovic 2018; Rago 2024 |
| 11 | How long and how deep should the taper be for this date? | S&C, coach (strength, track, endurance) | athlete; event group | Competition; 1-3 weeks | Load history, dense tests near past tapers | Compare taper scenarios; show uncertainty and whether the athlete has ever tapered in the data | **answerable now** as comparison of stated tapers; an optimal individual taper **needs new model** | Busso 2023; Ceddia 2026; Wang 2023; Vachon 2020; Winwood 2026 |
| 12 | How much is lost in an off-season or a 2-4 week break, and how long to regain it? | S&C, returning-player staff | athlete, squad | Pre-season plan; 2-8 weeks | Tests before and after previous breaks, exposure | Decay simulation with wide intervals; staged return scenarios | **answerable now** if the athlete/squad has at least one observed break; otherwise prior-driven, label it so | Clemente 2021; Bosquet 2013 |
| 13 | When should we test, and how often, to be able to decide? | Sport scientist | squad | Test calendar; season | Test error, between-day variation, trend size | Simulate schedules; expected interval width, P(detecting a given change) | **answerable now**; high value because staff lack time and people | Akenhead 2016; Washif 2025; Shaw 2026 |
| 14 | How many players are likely to be below their own band on date X? | Performance lead | squad | Congested block; 1-4 weeks | Individual predictions, shared shocks | Joint simulation; distribution of a count, not a sum of single labels | **answerable now**. Model shared match/travel effects or the count will look too certain | Silva 2018; Brownstein 2017 |
| 15 | Which 3 of these 8 should we put into the extra strength block? | S&C | hand-picked set | 4-8 weeks | Tests, planned load, simulated change | P(in top 3), expected rank, shrunken estimates, cost of a wrong pick | **answerable now** for test outcomes; show ties | Barrientos 2022; Trinquart 2016; Efron 1975 |
| 16 | Is this athlete a non-responder to our programme? | S&C, researcher | athlete | Change programme; block | Replicated blocks or a control/repeatability estimate | Compare spread of change with noise; individual slope posterior | **needs new model/design** (repeat blocks or comparator). A single pre-post label **should be refused** | Atkinson 2015; Bonafiglia 2021; Xiao 2025 |
| 17 | Can this athlete make weight without losing strength or power? | Combat/weight-class S&C | athlete, weight class | Weigh-in; days | Tests at different body mass, hydration, timing | Test change vs mass, with recovery window | **needs new model** (body-mass and hydration dynamics absent). Recommending a dehydration protocol **should be refused**; it is a health decision | Brechney 2022; Mauricio 2022 |
| 18 | What is the optimal training plan? | Coach | athlete, squad | Block; weeks | As 4 and 11, plus constraints | Constrained search over plans | **needs new model**. In the classic fitness-fatigue model the mathematical optimum is always maximal training then complete rest, which nobody should prescribe | Ceddia 2026; Busso 2023 |
| 19 | Did the altitude or heat camp work, and will it work next time for this athlete? | Endurance coach, physiologist | athlete, group | Camp planning; months | Haemoglobin mass or event data before/after repeated camps | Within-athlete replicated effect | **needs new model/data**. Exposure + jump tests cannot see it; responses did not repeat (r = 0.01 between camps) | Skattebo 2022; Nummela 2020 |
| 20 | How will long-haul travel affect us, and when should we arrive? | Performance lead | squad | Tournament; days | Time zones, sleep, arrival time, tests | Would need a travel term with repeated trips | **needs new model**; follow consensus guidance instead. A before/after trip comparison of CMJ is possible as description only | Janse van Rensburg 2021 |
| 21 | If he starts and plays 90, how much high-speed running will he deliver? | Coach, analyst | athlete, position | Match; days | Repeated match tracking, opponent, role, tests | Mixed model with match context | **needs new model/data**. Tests explain a modest and inconsistent share | Aquino 2020; Kavanagh 2025; Ishida 2022; Evans 2021 |
| 22 | Will this load get him injured? | Everyone | athlete | Next week | Not available in adequate form | none | **should be refused**. No causal basis; load-ratio thresholds are not supported | Impellizzeri 2020; Jiang 2022 |
| 23 | Give me one readiness number per player | Head coach | squad | Daily | Several indicators | Instead: show each indicator with its own uncertainty, plus the staff's explicit weights and a sensitivity check | A black-box score **should be refused**; a transparent, user-weighted index is **answerable now** if it shows how ranks change with the weights | Doherty 2025; Asimakidis 2026 |
| 24 | Is he cleared to return after injury? | Medical + S&C | athlete | Return stages | Medical, psychological, field exposure, strength | At most: "test X is Y% of pre-injury own baseline, interval Z" | Clearance **should be refused**; test-vs-baseline is **answerable now** as one input. Elite practitioners use many criteria | Perna 2026; Compagnin 2026 |

**Requested example 1 = row 3; example 2 = rows 4-5.** The most frequently evidenced needs beyond them: real change vs noise (1), shared session (7), non-starter load (6), test timing (13), squad count at risk of being below band (14).

---

## (b) Numbers for a realistic synthetic football squad

### b1. Load by day
Professional women, 10 players, 87 sessions, 15 matches (Fernandes 2022, **[FT-x]**, table 3 and table 1). CR-10 scale.

| Day | RPE | session RPE (AU) | Duration (min) |
|---|---|---|---|
| MD-5 | 5.9 ± 0.3 | 508 ± 29 | 85 |
| MD-4 | 5.4 ± 0.2 | 474 ± 21 | 91 |
| MD-2 | 4.4 ± 0.3 | 354 ± 22 | 78 |
| Match | 7.9 ± 0.3 | 605 ± 37 | 87 |

- These ± values are for *squad averages*. Do **not** use them as between-player SDs; they are far too small.
- RPE x duration for the match gives 689 **[CALC]**, not 605. The published means do not multiply out (likely averaging or different minutes). Generate RPE and minutes, then derive load.
- Another elite women's sample, quoted in the same paper (secondary citation, original not read): match RPE 8.4 and 792 AU; training RPE 3.1-6.2 and 167-579 AU.
- Professional men, review of 25 studies: team session RPE load 26-936 AU per session (Oliveira 2022, **[ABS]**). Day-by-day men's values are in its full text, which I did not get.
- MD-1 is the lightest day in top-division men (Malone 2015; Kelly 2020, **[ABS]**).

### b2. Weekly load and status
Men, European first division, 16 weeks, 10 starters and 7 non-starters (Oliveira 2023, **[FT-x]**, tables 1-2). Week includes the match.

| | Starters | Non-starters |
|---|---|---|
| Weekly session RPE load (AU) | 1837 ± 106 | 1552 ± 171 |
| Weekly minutes | 291 ± 12 | 270 ± 16 |
| Match-day minutes | 80 ± 17 | 44 ± 16 (treated as a training session) |
| Body mass (kg) | 73.4 ± 8.7 | 71.4 ± 7.2 |

- Gap 285 AU, about 16% **[CALC]**. SDs are between players of 16-week means, so single-week spread must be larger.
- Session minutes by day, starters: MD+1 24, MD-5 38, MD-4 45, MD-3 39, MD-2 35, MD-1 39. These are short compared with the women's team above: clubs differ a lot (or measure duration differently).
- Starter here = started and played at least 60 min in three consecutive matches.
- In a reserve team, the weekly match alone explained the higher starter load (Los Arcos 2017, **[ABS]**). In another top club, starters and non-starters did not differ in load variation indices (Oliveira 2021, **[FT-x]**). So include squads with and without a gap.
- Post-match top-up: 17 ± 7 min, about 1.7 km total and 0.4 km high-speed (Hills 2020b, **[ABS]**; the printed distance SDs, ± 6.2 and ± 1.7 km, look implausible, do not use). Top-ups gave less than half of match distance on most running metrics (Ribeiro 2025, **[ABS]**).

### b3. Post-match recovery
Men, semi-professional, n=16, 90 min (Brownstein 2017, **[WEB]**; MVC and time-course statements also in **[ABS]**).

| | Pre | 0 h | +24 h | +48 h | +72 h |
|---|---|---|---|---|---|
| CMJ height (cm) | 43.4 ± 5.1 | 41.0 (-5 ± 8%) | 41.5 (-4 ± 6%) | 42.8 (n.s.; about -1% **[CALC]**) | not given |
| Reactive strength index | 189 ± 35 | -17 ± 8% | -7 ± 9% | 188 (n.s.) | not given |
| Knee-extensor MVC (N) | 726 ± 109 | -14 ± 9% | not extracted | about -4% | about -2%, n.s. |
| Fatigue, visual scale (0-10) | 1.1 | 7.3 | 6.2 | 4.2 | 2.6 |
| Soreness, visual scale (0-10) | 1.7 | 7.1 | 6.5 | 5.0 | 2.3 |

(The page reader labelled the scales "mm"; the values look like a 0-10 scale.)

- Meta-analysis, 77 studies, n=1105: at +72 h hamstring force ES -0.7, physical performance still 2-4% down (ES 0.3-0.5), soreness ES 0.6-1.3 (Silva 2018, **[ABS]**).
- Professional men, 13 studies: sprint recovered by 72 h, but some studies still found jump and hamstring deficits; large differences between studies (Drayton 2025, **[ABS]**).
- Women, 26 studies, n=465: CMJ ES -0.04 immediately, -0.38 at 12 h, -0.42 at 24 h (Goulart 2022, **[ABS]**).
- Rugby union meta-analysis: CMJ ES -0.43 at 24 h with 95% CI -3.99 to 3.21, i.e. inconclusive; soreness was the clearer marker (Grainger 2023, **[ABS]**). Rugby review: flight time down under 4%, back by 48 h; peak power back by 48-72 h (Aben 2020, **[ABS]**).
- What drives it: hard changes of direction vs CMJ loss at 24 h r = -0.55 (CI -0.84 to -0.03; 14 observations) (Nedelec 2014, **[ABS]**).
- Position: under-19 players lost 1.5-4.6% CMJ right after a match, except defenders (Izquierdo 2020, n=198, **[ABS]**). I found no good adult position-specific CMJ *recovery curve*.
- Congestion: no pooled effect on total distance (p = 0.134) (Julian 2021, **[ABS]**). Match injury incidence rose in 5 of the 8 reviewed studies (Page 2023, **[ABS]**).

**Suggested generator default (my judgement):** mean CMJ change -5% at 0 h, -4% at 24 h, -1 to -2% at 48 h, 0 to -2% at 72 h, scaled by minutes. Minutes scaling is an assumption, not a cited law.

**Warning on individual spread [CALC]:** with a CMJ test CV of 4.2-6.6%, noise alone gives an SD of 5.9-9.3% in a single pre-post change. The observed ± 6-8% above is therefore no evidence that players truly recover differently. Do not feed 6-8% into the generator as true variation *and* add test noise.

### b4. Between-player spread and test error

| Quantity | Value | Source |
|---|---|---|
| CMJ height, men | 43.4 ± 5.1 cm (semi-pro); 41.7 ± 3.4 cm (national team, n=22) | Brownstein 2017 [WEB]; Mexican national team study 2025 [FT-x] |
| CMJ height between-session CV | 6.6%, ICC 0.78 (academy rugby league, n=41) | Shaw 2026 [ABS] |
| CMJ performance variables CV | 4.2-11.1% (active adults, n=79) | Anicic 2023 [ABS] |
| Jump momentum CV | 3.6%, ICC 0.90 | Shaw 2026 [ABS] |
| IMTP peak force CV | median 4.9%, range 0.7-11.1%; median ICC 0.96 (16 studies) | Grgic 2021 [ABS] |
| Off-season cessation, vertical jump | ES -0.81 (breaks of 2 weeks or more, men) | Clemente 2021 [ABS] |
| Stopping resistance training | max force -0.46, max power -0.20 (standardised) | Bosquet 2013 [ABS] |
| Taper, team sports, max power | +0.44 (0.32-0.56) standardised | Vachon 2020 [ABS] |

IMTP peak force in newtons for professional football: **not found**. Mark any value as an assumption.

### b5. Body mass by position (kg)

Men's national team, median (IQR), n=36 (2025 study, **[FT-x]**, table 1):

| GK (4) | Full-back (5) | Centre-back (6) | Def. mid (6) | Off. mid (7) | Forward (8) | All |
|---|---|---|---|---|---|---|
| 83.9 (83.5-84.9) | 75.0 (72.7-76.3) | 82.8 (79.2-83.9) | 74.0 (72.4-78.0) | 69.7 (63.8-70.9) | 79.5 (76.5-81.7) | 77.9 (71.3-82.9) |

- Pooled professional mean about 76.8 kg and 180 cm; keepers heaviest, midfielders lightest (Sebastia-Rico 2023, **[WEB]**; position values were in an image, not read).
- Contact code for comparison: rugby league forwards 102.9 ± 9.4, backs 88.7 ± 7.9 (McMahon 2022, **[WEB]**). Overlap between positions is considerable.

### b6. Body-mass exponents (performance = a x mass^b)

| Test | b | Sample | Source |
|---|---|---|---|
| IMTP peak force | 0.20 baseball; **1.20 soccer** | 51 college athletes | Suchomel 2020 [ABS] |
| Box squat 1RM | 0.33 ± 0.31 (95% CI) | 38 elite rugby | Crewther 2009 [ABS] |
| Bench press 1RM | 0.45 ± 0.30 | same | same |
| Squat-jump peak power | 0.64 ± 0.31 | same | same |
| Bench / squat / clean 1RM | 0.56 / 0.50 / 0.29 | college American football, n=207/86/88 | Oba 2014 [ABS] |
| Powerlifting | 0.55 men, 0.50 women; elite 0.47 / 0.41 | 457,471 entries | Montenegro 2026 [ABS] |

- There is no universal exponent. The soccer/baseball split above made the authors reject allometric scaling for that dataset.
- Per-kg scaling favours light players, absolute favours heavy ones; positions that differ in absolute terms can tie after scaling (Crewther 2009, 2012; Czyz 2026).
- When to normalise: **no** for one athlete at stable mass or for momentum/collision roles; **yes** for between-athlete comparisons. Model mass as a covariate rather than dividing by it, and fit the exponent only with adequate range and n; otherwise show results at 0.67 and 1.0 as sensitivity.
- CMJ height is already a velocity outcome, so do not divide it by mass (mechanical argument, mine). Mass vs CMJ height was r = 0.23 in 23 college players (Ishida 2021, **[FT-x]**). Forwards had lower jump height but higher momentum in rugby league.
- Weight classes: compare within class. Cutting weight showed small losses before regain (strength g -0.29, repeated effort -0.37) and none clearly after 3-36 h regain (g 0.22, CI -0.18 to 0.62) (Brechney 2022, **[ABS]**). Absence of a clear effect is not proof of safety.

---

## (c) Claims the product must not make

1. "Highest test score = best match performer." Associations are with *running*, not winning or playing quality. In professional or senior samples: jump test not reported among the significant correlates, running-test r = 0.58-0.65 (Rampinini 2007, n=18); laboratory running tests R² 20-50%, anthropometry 4-36% (Aquino 2020). CMJ five days before explained 5% of accelerations/decelerations in youth players, and the authors concluded CMJ did not influence later output (Evans 2021). One small women's study found relative peak power, but not jump height, predicted high-speed running (Ishida 2022, 14 players).
2. "Recovered" or "ready to play" from CMJ alone. Soreness and hamstring force lag behind.
3. Any injury probability, safe zone or load-ratio threshold (Impellizzeri 2020).
4. "Optimal plan" or "optimal taper". Two leading impulse-response models predicted swimmers' performance with about 2-3% error, which the authors judged not good enough for individual planning (Busso 2023).
5. "Responder/non-responder" from one block.
6. "Forwards need X" from one club's handful of forwards.
7. "Player A is better than B" when rank intervals overlap. In 58 treatment-ranking networks, 28% had at least a 50% chance that the top-ranked option was not actually best (Trinquart 2016; medical analogy, not athletes).
8. A readiness score as a measurement. None of 10 wearable makers disclosed its exact formula, and few gave validation (Doherty 2025).
9. That a scenario result is causal. Past load was chosen by coaches in response to athlete state, so observational histories are confounded.
10. Medical clearance, weight-cutting advice, or any prediction for travel, altitude or heat from jump tests.

---

## 4. What the practitioner surveys say

- **41 of 82 invited top clubs** (Akenhead 2016, **[ABS]**): all used GPS and heart rate, 28 used RPE; 68% questionnaires, 41% submaximal tests. Staff rated actual effectiveness clearly below what they expected. Barriers: too few people first, then coach buy-in.
- **145 elite soccer practitioners** (Asimakidis 2026, **[ABS]**): change over time 91%, benchmarks 61%, position comparison 58%; 42% want both individual and team views; raw scores 62%, standardised 37%, composite 24%. They like interactive dashboards, quadrant charts, traffic lights. Design implication: lead with change over time and raw units.
- **58 S&C practitioners, 25 sports, Asia** (Washif 2025, **[ABS]**): programmes change mostly on athlete feedback (90%) and observation (78%); top problem is managing fatigue (72%); strength tested 2-4 times a year (67%); force plates 21%, velocity devices 23%. **Many users will have sparse data**, so the product must work, or say it cannot, with 2-4 tests a year.
- **33 soccer practitioners on substitutes** (Hills 2020a, **[ABS]**): 96% said substitutes often do extra conditioning, mainly for high-speed running; resources limit it.
- **80 soccer practitioners on recovery** (Field 2021, **[ABS]**): perceived effectiveness and actual use of methods often do not match.
- **1,055 professional players** (2022 survey, **[FT-x]**): about 50% said three back-to-back matches should be the maximum; only 14% saw high-level club-country load collaboration. Opinion data; a players'-union page reports related figures and the two web readings I got disagreed on who gave the 72% "limit to four" answer, so I do not use it.
- **19 Olympic sprint and jump coaches** (Loturco 2023, **[ABS]**) rarely used traditional periodisation. **Weight-lifting sports** (Winwood 2026, **[ABS]**): step tapers most common, usually 5-9 days, longer in powerlifting.
- **Selection:** a scoping review found only 16 studies and could not say why players are selected (Fiander 2021, **[ABS]**). There is no evidence base for a "correct" selection weighting.

---

## 5. Ranking under uncertainty

Show, from joint posterior draws: P(best), P(top k), expected rank and a rank interval, on shrunken estimates.

- Many players have similar latent ability, so a single ranked list misleads (Barrientos 2022). Shrinkage more than halved squared error in the classic examples (Efron 1975).
- P(best) alone rewards uncertainty: a poorly measured athlete can have a high chance of being both best and worst. Always pair it with expected rank and test count.
- **How often is the top scorer truly the top athlete? [CALC]** 24 athletes, true SD 4 cm, mean 42 cm, independent normal errors, 6,000 runs:

| CMJ CV | Tests averaged | P(observed best is true best) | Top-3 overlap |
|---|---|---|---|
| 4.2% | 1 | 0.60 | 70% |
| 4.2% | 4 | 0.78 | 83% |
| 6.6% | 1 | 0.45 | 59% |
| 6.6% | 4 | 0.67 | 76% |

- Multi-criteria: weights are a value judgement of the staff. Avoid double counting correlated tests (CMJ height, peak power and squat jump correlated 0.8-0.9 in Ishida 2021), rank reversal when athletes are added, and min-max scaling driven by one outlier. Let one poor critical item block a high average. Report how often the top 3 change when weights move (general method advice, no single source located).

---

## 6. From individuals to groups

| Statement | Uncertainty that belongs in it |
|---|---|
| "These 6 forwards average X" | Each athlete's own estimation error only |
| "The next forward joining this squad" | Above + between-athlete spread |
| "Forwards in general" | Above + few athletes sampled + differences between clubs (not estimable from one club) |

- Use partial pooling: position as a predictor, athletes as random effects, informative priors when n is small (Hecksteden 2022, **[ABS]**, n=7 worked example). Position effects should be shrunk toward the squad, not estimated in separate models.
- **Minimum numbers:** I found no accepted threshold. Guide **[CALC]**: 95% half-width of a group mean, in between-athlete SDs, ignoring test error and using a normal quantile (too narrow for tiny n): n=4 0.98; 6 0.80; 8 0.69; 12 0.57; 24 0.40. Suggested rule: below about 5 per group, describe the named athletes only; below about 10, no general statement.
- Subgroup differences need far more data than main effects; in meta-analysis 3-4 times as many studies in a worked example (Cuijpers 2021). Clusters need roughly 20-30 per cluster *and* large separation (Dalmaijer 2022), so do not auto-cluster a 25-man squad into "types".
- Multiplicity: sport-science papers in one review reported a median of 30 tests with about 10 per group (Lohse 2020). Fix the filter before looking; show how many filters were tried. Filtering by a past result ("those who dropped most") guarantees regression to the mean.
- Overlapping filters (position + mass + status) confound: heavy forwards vs light backs is partly a mass comparison.
- Shared session: report mean benefit, share of athletes better under plan A, and the worst-off athletes. The same session gives different internal loads, so simulate load per athlete, not one squad value. Published optimisers judged benefit largely inside their own model (Connor 2021), so treat as unproven.

---

## 7. What is quantifiable

| Situation | With exposure + repeated tests | Not from these data |
|---|---|---|
| Match recovery | CMJ/strength curve, 0-96 h | Muscle damage, motivation, tactical readiness |
| Off-season / detraining | Loss and regain in the same tests, if a break was observed | Loss in match skill or sport endurance |
| Taper / peaking | Test-level change for stated plans; standardised gains around 0.4 in team sports | Competition result; guaranteed peak date |
| Tournament block | Projected test status under fixture and minutes scenarios | Progression odds, opponent, extra time unless entered as scenario |
| Camp | Test change before/after, load actually done | Cause of the change without a comparison |
| Travel / time zones | Description only | Forecast; evidence is weak even for guidance (Janse van Rensburg 2021) |
| Altitude / heat | Nothing useful | Haemoglobin response, which needs its own measurement |

Endurance taper reference: volume down 41-60%, intensity and frequency kept, up to 21 days (Wang 2023, **[ABS]**). Do not transfer it to football weeks without saying so.

---

## 8. (d) Limits and what I could not verify

- Mostly abstracts. Full texts were mined for specific tables, not appraised. No risk-of-bias assessment was done. This is a targeted scan of about 15-40 minutes, not a systematic review.
- Consensus returned only 3 results per query; the bioRxiv tool has no keyword search and was not used. Regional and non-English evidence is under-represented.
- **Not found:** IMTP newtons for professional football; adult position-specific CMJ recovery curves; true between-player SD of recovery rate; day-by-day men's session RPE; adult professional CMJ by position; typical season minutes distribution; bar-velocity recovery after matches; accepted minimum n per position.
- Evidence is thin for combat, track and endurance practitioners' *questions* specifically; those rows lean on intervention reviews.
- Some 2026 items are very recent with few citations (Ceddia, Shaw, Montenegro, Winwood, Czyz, Asimakidis): treat as provisional.
- Printed oddities flagged rather than corrected: top-up distance SDs (Hills 2020b), women's match load vs RPE x duration (Fernandes 2022).
- Years follow the database record; a few papers have an earlier online year.

---

## 9. Sources

PubMed-indexed records were retrieved from PubMed; others from Consensus or the publisher page.

| Key | Paper | Link | Read |
|---|---|---|---|
| Aben 2020 | Post-match recovery in male rugby, systematic review | [record](https://consensus.app/papers/details/w:89e01e19-89da-4980-b8fc-fcc41daaa5e5/) | ABS |
| Akenhead 2016 | Training load and player monitoring in high-level football | [doi](https://doi.org/10.1123/ijspp.2015-0331) | ABS |
| Anicic 2023 | Assessment of countermovement jump: what should we report? | [record](https://consensus.app/papers/details/w:5d92bbe7-87b5-4e88-8110-7c9939c7b5c4/) | ABS |
| Aquino 2020 | Match running demands vs fitness, systematic review (27 studies, 991 players) | [record](https://consensus.app/papers/details/w:64c0354b-09bf-423e-b6c8-00ea89258ec8/) | ABS |
| Asimakidis 2026 | Fitness testing reporting and visualisation, practitioner survey | [doi](https://doi.org/10.1519/JSC.0000000000005355) | ABS |
| Atkinson 2015 | True and false interindividual differences | [record](https://consensus.app/papers/details/w:f3dc04d1-712a-4189-a6de-dc1a6eaa7f8d/) | ABS |
| Barrientos 2022 | Bayesian inferences on uncertain ranks and orderings | [record](https://consensus.app/papers/details/w:c2d36d65-ca5f-4ec8-95a9-c02c7e4311cd/) | ABS |
| Bonafiglia 2021 | Classifying individual responses, systematic review | [record](https://consensus.app/papers/details/w:22cb4d97-90a7-49b4-8559-81415bc98a73/) | ABS |
| Bosquet 2013 | Training cessation and muscular performance, meta-analysis | [record](https://consensus.app/papers/details/w:792bdf3b-dbfb-48a8-b492-23ac63e0633a/) | ABS |
| Brechney 2022 | Weight cutting in combat athletes, meta-analysis | [doi](https://doi.org/10.1123/ijspp.2021-0104) | ABS |
| Brownstein 2017 | Neuromuscular fatigue after competitive soccer | [doi](https://doi.org/10.3389/fphys.2017.00831) | WEB + ABS |
| Busso 2023 | Validity of impulse-response models in swimmers | [record](https://consensus.app/papers/details/w:253693a5-7237-4272-9258-f4f6f711080e/) | ABS |
| Ceddia 2026 | Mathematical optimisation: tapering and periodisation | [record](https://consensus.app/papers/details/w:d07c401a-8540-4c58-bbb5-f92092fb49b3/) | ABS |
| Clemente 2021 | Off-season effects in soccer, meta-analysis | [doi](https://doi.org/10.1007/s40279-020-01407-4) | ABS |
| Compagnin 2026 | Force and power testing in ACL rehabilitation, survey (n=1154) | [doi](https://doi.org/10.1007/s40279-025-02374-4) | ABS |
| Connor 2021 | Optimising team training with evolutionary computation | [record](https://consensus.app/papers/details/w:3d022662-707b-4017-a623-9954ad13d6d6/) | ABS |
| Crewther 2009 | Ratio vs allometric scaling in elite rugby | [doi](https://doi.org/10.1080/02640410903348657) | ABS |
| Crewther 2012 | Scaling strength and power in rugby union (PMID 22327083) | [record](https://pubmed.ncbi.nlm.nih.gov/22327083/) | ABS |
| Cuijpers 2021 | Low power of subgroup analyses | [record](https://consensus.app/papers/details/w:3c80d2c2-132d-41a6-a655-3fe562628c67/) | ABS |
| Czyz 2026 | Position differences in rugby fitness, systematic review | [record](https://consensus.app/papers/details/w:d93d4202-6e77-4e29-9923-ddca5ac84d3a/) | ABS |
| Dalmaijer 2022 | Statistical power for cluster analysis | [record](https://consensus.app/papers/details/w:02201b9b-cedc-4899-80c1-f6143ac70d58/) | ABS |
| Doherty 2025 | Composite health scores in wearables | [record](https://consensus.app/papers/details/w:13d274b1-3482-44d1-b2f2-d9de7d5db37c/) | ABS |
| Drayton 2025 | Post-match impairments in professional soccer | [record](https://consensus.app/papers/details/w:3812a7a3-de46-4167-977e-addbfe07e14b/) | ABS |
| Efron 1975 | Stein's estimator and its generalisations | [record](https://consensus.app/papers/details/w:376bc6db-0b4e-420b-90bb-2c11a109aff0/) | ABS |
| Evans 2021 | Monitoring post-match fatigue in elite youth soccer | [record](https://consensus.app/papers/details/w:e39387f9-26ec-4504-acd5-544f8038325b/) | ABS |
| Fernandes 2022 | Microcycle quantification, professional women | [doi](https://doi.org/10.3390/healthcare10040695) | FT-x |
| Fiander 2021 | Information coaches use for team selection | [record](https://consensus.app/papers/details/w:0fbf0aca-0220-4665-bb11-76ba6409be51/) | ABS |
| Field 2021 | Recovery strategies in professional soccer, survey | [doi](https://doi.org/10.1123/ijspp.2020-0799) | ABS |
| Freire 2021 | Position, match running and muscle damage | [record](https://consensus.app/papers/details/w:f425c897-c353-4ee7-b3b9-7f3b5a615cbc/) | ABS |
| Goulart 2022 | Recovery after female soccer matches, meta-analysis | [doi](https://doi.org/10.1186/s40798-022-00466-3) | ABS (full text searched, no table used) |
| Grainger 2023 | Fatigue testing in professional rugby union | [record](https://consensus.app/papers/details/w:7cab99d2-a2e8-4aea-a183-cfee7c8e13ef/) | ABS |
| Grgic 2021 | IMTP reliability, systematic review | [record](https://consensus.app/papers/details/w:41f990b1-77d7-4b55-b0db-750b40b0ee88/) | ABS |
| Hecksteden 2022 | Bayesian analysis with informative priors in elite sport | [record](https://consensus.app/papers/details/w:600f812a-2a38-480c-99ae-5b3c90d39f8a/) | ABS |
| Hills 2020a | Practitioner perceptions of soccer substitutes | [doi](https://doi.org/10.1371/journal.pone.0228790) | ABS |
| Hills 2020b | Post-match top-up conditioning | [doi](https://doi.org/10.1519/JSC.0000000000003721) | ABS |
| Impellizzeri 2020 | Acute:chronic workload ratio pitfalls | [doi](https://doi.org/10.1123/ijspp.2019-0864) | ABS |
| Ishida 2021 | Body composition, strength, power in college soccer | [doi](https://doi.org/10.3390/jfmk6010007) | FT-x |
| Ishida 2022 | Pre-match neuromuscular performance and running | [record](https://consensus.app/papers/details/w:52f65c63-301e-41b7-8b75-ac0f93f71298/) | ABS |
| Izquierdo 2020 | Competition effects in under-19 soccer by position | [record](https://consensus.app/papers/details/w:ad121343-e87b-45e9-8312-84e1fba72812/) | ABS |
| Janse van Rensburg 2021 | Travel fatigue and jet lag consensus | [doi](https://doi.org/10.1007/s40279-021-01502-0) | ABS |
| Jiang 2022 | Workload and injury risk in professional soccer | [doi](https://doi.org/10.3390/ijerph192013237) | ABS |
| Julian 2021 | Fixture congestion and performance, meta-analysis | [doi](https://doi.org/10.1007/s40279-020-01359-9) | ABS + FT-x |
| Kavanagh 2025 | Shuttle and sprint tests vs match distance (n=21) | [record](https://consensus.app/papers/details/w:0c56bb63-d46e-4fba-bae0-01a348ffcbc0/) | ABS |
| Kelly 2020 | Training and match load in top-division soccer | [record](https://consensus.app/papers/details/w:9b2db6d8-2923-4215-82f9-eeb743762c6e/) | ABS |
| Lohse 2020 | Review of magnitude-based inference | [record](https://consensus.app/papers/details/w:4d70bfe8-fb5b-4bf2-9d1d-197b5b66bb04/) | ABS |
| Los Arcos 2017 | In-season periodisation, professional soccer | [record](https://consensus.app/papers/details/w:bc3caa40-cdaf-4585-815b-05c14ff3fff1/) | ABS |
| Loturco 2023 | Practices of Olympic sprint and jump coaches | [record](https://consensus.app/papers/details/w:9bd99bdf-491c-4a0c-b46e-70acd3bd9d90/) | ABS |
| Malone 2015 | Seasonal training load in top-division soccer | [record](https://consensus.app/papers/details/w:b492bb5d-aef6-4b08-bd8d-8bbbaebf4eee/) | ABS |
| Mauricio 2022 | Weight loss up to 5% in Olympic combat sports | [doi](https://doi.org/10.3389/fphys.2022.830229) | ABS |
| McMahon 2022 | Position-specific CMJ in rugby league | [doi](https://doi.org/10.1371/journal.pone.0265999) | ABS + WEB |
| National team 2025 | Anthropometric profile, CMJ and match load, men's national team | [PMC12300504](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12300504/) | FT-x |
| Montenegro 2026 | Allometric analysis of elite powerlifting | [record](https://consensus.app/papers/details/w:9d8b9b26-c631-47ac-a682-44221c33021f/) | ABS |
| Naughton 2021 | Collisions and fatigue in rugby codes | [record](https://consensus.app/papers/details/w:2f3c5c5c-4c1c-4b47-9bd7-fabb8886df69/) | ABS |
| Nedelec 2014 | Playing actions and recovery kinetics | [record](https://consensus.app/papers/details/w:0aec206a-1e12-464a-8d48-d18c668b3838/) | ABS |
| Nummela 2020 | Variability of haemoglobin response to altitude | [record](https://consensus.app/papers/details/w:fca7c2be-9012-4bef-b994-058397f5a7a4/) | ABS |
| Oba 2014 | Allometric scaling in college American football | [doi](https://doi.org/10.1519/JSC.0000000000000548) | ABS |
| Oliveira 2019 | Load in one-, two- and three-game weeks | [doi](https://doi.org/10.1016/j.physbeh.2018.11.036) | ABS |
| Oliveira 2021 | Workload variation, starters vs non-starters | [doi](https://doi.org/10.3390/medicina57070645) | FT-x |
| Oliveira 2022 | Reference values for training intensity, review | [record](https://consensus.app/papers/details/w:d2b865cd-925f-4708-acd7-79a05a0e2bcb/) | ABS |
| Oliveira 2023 | Are non-starters accumulating enough load? | [doi](https://doi.org/10.1186/s13102-023-00743-y) | FT-x |
| Page 2023 | Fixture congestion and injury, systematic review | [doi](https://doi.org/10.1007/s40279-022-01799-5) | ABS |
| Perna 2026 | Hamstring return-to-play criteria, elite football survey (n=25) | [doi](https://doi.org/10.1080/15438627.2026.2673038) | ABS |
| Player survey 2022 | Congested match calendar: views of 1,055 professionals | [PMC9706944](https://pmc.ncbi.nlm.nih.gov/articles/PMC9706944) | FT-x |
| Rago 2024 | IMTP in young professional soccer players | [record](https://consensus.app/papers/details/w:e443806e-41b9-40e2-99aa-44ce751cd0d2/) | ABS |
| Rakovic 2018 | Individualised vs generic sprint training | [record](https://consensus.app/papers/details/w:6f1fae75-6224-49f8-80c0-3d2fd91cce6f/) | ABS |
| Rampinini 2007 | Field tests vs match running, professionals | [record](https://consensus.app/papers/details/w:87282d44-e2ce-4712-9862-7bb4c9b16680/) | ABS |
| Ribeiro 2025 | Top-up sessions vs matches | [doi](https://doi.org/10.5114/biolsport.2025.151650) | ABS |
| Sebastia-Rico 2023 | Body composition by position, meta-analysis | [page](https://www.mdpi.com/2076-3417/13/8/4782) | ABS + WEB |
| Shaw 2026 | CMJ test-retest in academy rugby league | [record](https://consensus.app/papers/details/w:456177f4-7d98-4838-b2b3-2126ee06d6b7/) | ABS |
| Silva 2018 | Acute and residual match fatigue, meta-analysis | [record](https://consensus.app/papers/details/w:43af9a73-9e32-45a5-9d4f-418da1d42203/) | ABS |
| Skattebo 2022 | Repeated altitude sojourns | [record](https://consensus.app/papers/details/w:97fed6b9-c5eb-4e92-914e-e48436893980/) | ABS |
| Suchomel 2020 | Scaling IMTP: are we meeting the assumptions? | [doi](https://doi.org/10.1080/14763141.2018.1498910) | ABS |
| Trinquart 2016 | Uncertainty in treatment rankings | [record](https://consensus.app/papers/details/w:7b19aaf0-f1f2-460c-a133-8a671224f419/) | ABS |
| Vachon 2020 | Tapering in team sports, meta-analysis | [record](https://consensus.app/papers/details/w:700fc020-7b9d-4110-a0bb-6fc7277df766/) | ABS |
| Wang 2023 | Tapering in endurance athletes, meta-analysis | [record](https://consensus.app/papers/details/w:a0776b8e-3f8f-4e07-8810-4f54223d59be/) | ABS |
| Washif 2025 | Periodisation, testing and monitoring practices, survey | [doi](https://doi.org/10.1123/ijspp.2025-0051) | ABS |
| Winwood 2026 | Tapering in weight-lifting sports, systematic review | [doi](https://doi.org/10.1007/s40279-026-02500-w) | ABS |
| Xiao 2025 | Heterogeneity in aerobic training adaptation | [record](https://consensus.app/papers/details/w:31372957-8946-4a0a-aeb2-0aaa51f89702/) | ABS |
