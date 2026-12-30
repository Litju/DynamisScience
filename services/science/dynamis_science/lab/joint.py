"""Who responds more, and what moves together: several outcomes, and responses that may depend on role, cohort or a measure of the person.

One model holds all outcomes. Own levels, own responses and the scatter of one day are linked between outcomes, and a person who misses
an outcome still counts for the others. Differences between groups are pulled together by a spread that is itself estimated. The numbers
come from ``workers/src/joint.jl``; this file decides which groups may be spoken about, and judges the model against simpler ones.
"""
from __future__ import annotations

from itertools import combinations

import numpy as np
import polars as pl
from scipy import stats

from . import methods, models
from .analyse import NOT_CAUSAL, Respond, Sheet, _done, _fmt, table
from .models import Exposure, FitModel, Fitted, Panel, _interval, crps, later
from .response import Refusal

VERSION = "joint@1.1.0"
MIN_PERSONS, MIN_GROUP, MIN_NUMBER = 12, 8, 20       # persons in all, in a group that is reported, and for a number that may change the response
DRAWS, WARM, THIN = 1000, 1500, (12, 36)


class Moderators:
    """What each person is, as columns: 1, then every level of a group (pulled together), then numbers in SD from the mean."""

    def __init__(self, frame: pl.DataFrame, s: Sheet, r: Respond):
        self.names = list(r.moderators)
        rows = frame.filter(pl.any_horizontal(pl.col(r.outcomes).is_not_null())).with_columns(pl.col(s.person()).cast(pl.String).alias("_who"))
        for m in self.names:
            if m not in s.columns or m in (*r.outcomes, *r.exposures, s.subject, s.time):
                raise Refusal(f"{m} cannot change the response here.")
            changes = rows.select("_who", m).drop_nulls().group_by("_who").agg(pl.col(m).n_unique().alias("n")).filter(pl.col("n") > 1).sort("_who")
            if len(changes) and not self.number(s, m):
                raise Refusal(f"{m} changes within a person, such as {changes['_who'][0]}. What changes the response must stay the same for each person.")
        self.is_number = [self.number(s, m) for m in self.names]
        self.of = rows.group_by("_who").agg([(pl.col(m).cast(pl.Float64).mean() if n else pl.col(m).drop_nulls().first().cast(pl.String)).alias(m) for m, n in zip(self.names, self.is_number)]).sort("_who")
        self.unknown = self.of.filter(pl.any_horizontal([pl.col(m).is_null() for m in self.names]))["_who"].to_list() if self.names else []
        self.of = self.of.filter(~pl.col("_who").is_in(self.unknown))

    @staticmethod
    def number(s: Sheet, m: str) -> bool:
        return s.columns[m]["type"] in ("number", "integer")

    def code(self, persons: list[str]) -> None:
        """Columns for these persons, and which groups have enough of them."""
        of = pl.DataFrame({"_who": persons}).join(self.of, on="_who", how="left", maintain_order="left")
        columns, self.pool, self.at, self.groups, self.sd = [np.ones(len(persons))], [0], {}, {}, {}
        for g, (m, number) in enumerate(zip(self.names, self.is_number), 1):
            v = of[m].to_numpy()
            if number:
                if v.std() == 0:
                    raise Refusal(f"{m} is the same for everybody.")
                if len(persons) < MIN_NUMBER:
                    raise Refusal(f"Whether {m} changes the response needs at least {MIN_NUMBER} persons; there are {len(persons)}.")
                self.at[m], self.sd[m] = len(columns), (float(v.mean()), float(v.std()))
                columns.append((v - v.mean()) / v.std()), self.pool.append(g)
            else:
                levels = sorted(set(v))
                self.groups[m] = {k: int((v == k).sum()) for k in levels}
                if len(levels) > 12 or sum(n >= MIN_GROUP for n in self.groups[m].values()) < 2:
                    raise Refusal(f"Comparing groups by {m} needs at least two groups of {MIN_GROUP} persons or more, and at most 12 groups. Here: {', '.join(f'{k} {n}' for k, n in self.groups[m].items())}.")
                for k in levels:
                    self.at[m, k] = len(columns)
                    columns.append((v == k).astype(float)), self.pool.append(g)
        self.M = np.column_stack(columns)
        base = np.delete(self.M, [self.at[m, next(iter(q))] for m, q in self.groups.items()], 1)       # one level of each group is known from the others
        if np.linalg.matrix_rank(base) < base.shape[1]:
            raise Refusal(f"{' and '.join(self.names)} divide the persons in the same way, so their parts cannot be told apart. Use one of them.")


def _fit(panels: list[Panel], cuts: list[dict], who: Moderators, r: Respond, seed: int, tick=lambda f: None) -> tuple[list[Fitted], dict, dict, list[str]]:
    """One joint fit, given back as one ``Fitted`` per outcome, in which a person's own response already holds the part of the group."""
    persons, K, O = sorted({p for c in cuts for p in c["persons"]}), len(r.exposures), len(cuts)
    if len(persons) < MIN_PERSONS:
        raise Refusal(f"This model needs at least {MIN_PERSONS} persons with repeated tests and recorded exposure; there are {len(persons)}.")
    who.code(persons)
    index = {p: i for i, p in enumerate(persons)}
    if len({tuple(n.split(", per ")[0] for n in c["names"]) for c in cuts}) > 1:
        raise Refusal("Some group has no tests of one of the outcomes. Leave that outcome or that group out.")
    t, o = np.concatenate([c["tests"]["_t"].to_numpy() for c in cuts]), np.concatenate([np.full(len(c["y"]), j) for j, c in enumerate(cuts)])
    p = np.array([index[w] for c in cuts for w in c["tests"]["_who"]])
    order = np.lexsort((t, o, p))
    day = np.unique(np.column_stack([p, t]), axis=0, return_inverse=True)[1].reshape(-1)
    usual, begins, events = np.zeros((len(persons), K)), np.zeros((len(persons), K)), []
    for c in cuts:
        at = [index[w] for w in c["persons"]]
        usual[at], begins[at] = c["usual"], c["begins"]
    for k, e in enumerate(panels[0].events):
        e = e.filter(pl.col("_who").is_in(persons) & (pl.col("_t") <= cuts[0]["until"]))
        events.append((np.array([index[w] + 1. for w in e["_who"]]), np.full(len(e), k + 1.), e["_t"].to_numpy(), e["x"].to_numpy()))
    ev = [np.concatenate(c) for c in zip(*events)]
    ev = [c[np.lexsort((ev[2], ev[1], ev[0]))] for c in ev]
    scale, n, span = usual.mean(0), cuts[0]["X"].shape[1], max(np.ptp(t), 1e-9)
    X, m = np.concatenate([c["X"] for c in cuts]), who.M.shape[1]
    arrays = dict(outcome=np.concatenate([(c["y"] - c["mean"]) / c["within"] for c in cuts])[order], time=t[order], person=p[order] + 1., which=o[order] + 1., day=day[order] + 1., shared=X[order], moderators=who.M[p[order]],
                  pool=np.array(who.pool, float), event_person=ev[0], event_term=ev[1], event_time=ev[2], event_amount=ev[3], usual=usual, begins=begins, fade_low=np.full(K, r.fades_from), fade_high=np.full(K, r.fades_to),
                  scale=scale, prior=np.r_[1000., np.full(n - 1, 5.)])
    for thin in THIN:      # most fits settle in the short run; the others get one longer run before they are refused
        out, proof = methods.call("joint", dict(draws=DRAWS, warm=WARM, thin=thin, span=span, drift=r.drift, outcomes=O), arrays, seed=seed, tick=tick)
        rhat, effective = float(out["rhat"].max()), float(out["effective"].min())
        if settled := rhat <= 1.05 and effective >= 100:
            break
    if not settled:
        raise Refusal(f"The calculation did not settle (R-hat {rhat:.2f}, {effective:.0f} independent draws). Use fewer outcomes or groups, or a narrower range of fading times.")
    D, w = len(out["log_posterior"]), O * (1 + K)
    out["effects"] = out["beta"].reshape(D, O, n + K * m)[:, :, n:].reshape(D, O, K, m)      # draws × outcomes × exposures × columns of the person
    own, fits = out["own"].reshape(D, w + O, len(persons)).transpose(0, 2, 1), []
    for j, c in enumerate(cuts):
        sigma, at = np.sqrt(out["scatter_cov"].reshape(D, O, O)[:, j, j]), [index[q] for q in c["persons"]]
        group = np.einsum("dkm,im->dik", out["effects"][:, j, :, 1:], who.M[at][:, 1:])
        mine = own[:, at]
        c = c | dict(span=span, usual=usual[at], begins=begins[at])
        tau = np.log(out["tau"].reshape(D, K, O)[:, :, j])
        f = Fitted(c, [Exposure(column=e, fades_from=r.fades_from, fades_to=r.fades_to) for e in r.exposures], False, r.drift,
                   dict(theta=np.column_stack([np.log(np.maximum(out["walk"][:, j] / sigma, 1e-12)), tau]), sigma=sigma, beta=np.column_stack([out["beta"].reshape(D, O, n + K * m)[:, j, :n], out["effects"][:, j, :, 0]]),
                        own=np.concatenate([mine[:, :, j * (1 + K)][:, :, None], np.zeros((D, len(at), 1)), mine[:, :, j * (1 + K) + 1:(j + 1) * (1 + K)] + group, mine[:, :, w + j][:, :, None]], 2)))
        f.scale = scale
        fits.append(f)
    return fits, out, proof, persons


def _score_difference(candidate: np.ndarray, baseline: np.ndarray, who: np.ndarray) -> dict:
    persons = np.unique(who)
    groups = [who == person for person in persons]
    gap = np.array([(candidate[at] - baseline[at]).mean() for at in groups])
    centre = float(gap.mean())
    reference = float(np.mean([baseline[at].mean() for at in groups]))
    result = dict(difference=[centre, None, None], gain_percent=-100 * centre / reference if reference > 0 else None,
                  verdict="no clear difference")
    if len(persons) < 3:
        return result | dict(reason="At least three held-out people are needed for a comparison interval.")
    if np.ptp(gap) == 0:
        return result | dict(reason="Held-out score differences have no variation across people.")
    low, high = map(float, stats.t.interval(.95, len(gap) - 1, centre, gap.std(ddof=1) / np.sqrt(len(gap))))
    return result | dict(difference=[centre, low, high], verdict="better" if high < 0 else "worse" if low > 0 else "no clear difference")


def _judge(panels: list[Panel], who: Moderators, r: Respond, tick) -> dict:
    """Fit on the earlier dates only, then forecast the later tests: this model, the same without groups, and every outcome by itself."""
    when = np.concatenate([p.tests["_t"].to_numpy() for p in panels])
    until = float(np.quantile(when, 1 - r.hold_out, method="lower"))
    plain, found = r.model_copy(update=dict(moderators=[])), {}
    try:
        cuts = [p.cut(until, least=2) for p in panels]
        runs = {"This model": lambda t: _fit(panels, cuts, who, r, r.seed + 7, t)[0]}
        if r.moderators:
            runs["Same model, no groups"] = lambda t: _fit(panels, cuts, _nobody(who), plain, r.seed + 7, t)[0]
        runs["Each outcome by itself"] = lambda t: [models.fit(c, p.r.exposures, False, r.drift, r.seed + 7, lambda s, j=j: t((j + s) / len(cuts)))[0] for j, (c, p) in enumerate(zip(cuts, panels))]
        bare = [c | dict(X=np.ones((len(c["y"]), 1)), coding=[], names=c["names"][:1], usual=np.zeros((len(c["persons"]), 0)), begins=np.zeros((len(c["persons"]), 0)), events=[]) for c in cuts]
        runs["Own usual level"] = lambda t: [models.fit(c, [], False, False, r.seed + 7)[0] for c in bare]
        for j, (k, go) in enumerate(runs.items()):
            found[k] = [later(f, p, np.random.default_rng([r.seed, 71, j])) for f, p in zip(go(lambda s, j=j: tick((j + s) / len(runs))), panels)]
    except Refusal as why:
        return dict(done=False, why=str(why))
    wanted = [list(zip(g["who"], g["ahead"])) for g in found["This model"]]
    keep = [set(keys) for keys in wanted]
    rows, score = [], {}
    for k, each in found.items():
        c, w, in80, in95 = [], [], [], []
        for j, g in enumerate(each):
            keys = list(zip(g["who"], g["ahead"]))
            on = np.array([q in keep[j] for q in keys], dtype=bool)
            if [q for q in keys if q in keep[j]] != wanted[j]:
                return dict(done=False, why=f"{k} did not forecast the same held-out tests.")
            d, y = g["draws"][:, on], g["y"][on]
            l95, l80, h80, h95 = np.quantile(d, [.025, .1, .9, .975], axis=0)
            c.append(crps(d, y) / cuts[j]["within"]), w.append(g["who"][on]), in80.append((y >= l80) & (y <= h80)), in95.append((y >= l95) & (y <= h95))
        score[k] = np.concatenate(c), np.concatenate(w)
        rows.append([k, len(score[k][0]), float(score[k][0].mean()), 100 * float(np.concatenate(in80).mean()), 100 * float(np.concatenate(in95).mean())])
    scores, held_out = score["This model"]
    persons = np.unique(held_out)
    against = {k: _score_difference(scores, score[k][0], held_out) for k in list(score)[1:]}
    return dict(done=True, until=until, persons=len(persons), tests=rows[0][1], against=against,
                table=table("Forecasts of later tests that the fit had not seen", ["Forecast", "Tests", "Error score (CRPS, in own SD)", "Inside the 80% range, %", "Inside the 95% range, %"], rows))


def _nobody(who: Moderators) -> Moderators:
    out = object.__new__(Moderators)
    out.names, out.is_number, out.of, out.unknown = [], [], who.of.select("_who"), []
    return out


def run(s: Sheet, r: Respond, tick=lambda f: None) -> dict:
    return _compute(s, r, tick)


def _eligibility(cuts, who):
    """Apply the fixed known-truth limits before a chain can start."""
    people = sorted({p for c in cuts for p in c["persons"]})
    if len(people) < MIN_PERSONS:
        raise Refusal(f"This model needs at least {MIN_PERSONS} persons with repeated tests and recorded exposure.")
    who.code(people)
    if len({tuple(n.split(", per ")[0] for n in c["names"]) for c in cuts}) > 1:
        raise Refusal("Some group has no tests of one of the outcomes. Leave that outcome or that group out.")
    if any(len(groups) > 2 for groups in who.groups.values()) or len(who.names) > 1:
        raise Refusal("Joint response withheld for more than two groups or multiple moderators. The family of comparisons lacks error control.")
    keys = [set(c["tests"].select("_who", "_t").iter_rows()) for c in cuts]
    if any(key != keys[0] for key in keys[1:]):
        raise Refusal("Joint response withheld for unmatched test dates. Selective missingness can invalidate the intervals. Analyse each outcome separately.")


def _compute(s: Sheet, r: Respond, tick=lambda f: None, *, study_only=False, judge=True):
    s.person()
    if not s.time:
        raise Refusal("Say which column holds the time first.")
    if len(set(r.outcomes)) < len(r.outcomes) or len(set(r.exposures)) < len(r.exposures) or set(r.outcomes) & set(r.exposures):
        raise Refusal("Use every column once.")
    if len(r.outcomes) == 1 and not r.moderators:
        raise Refusal("Choose a second outcome, or something that may change the response. For one outcome alone, use Models.")
    if r.fades_to < 1.2 * r.fades_from:
        raise Refusal("Give a range of fading times, with the longest clearly above the shortest.")
    who = Moderators(s.frame, s, r)
    # the group itself may have another level, so everything that may change the response is also held equal
    held, sheet = list(dict.fromkeys([*r.moderators, *r.shared])), s.frame.filter(~pl.col(s.subject).cast(pl.String).is_in(who.unknown))
    exposures = [Exposure(column=e, fades_from=r.fades_from, fades_to=r.fades_to) for e in r.exposures]
    panels = [Panel((sheet, s.columns), (sheet, s.columns), FitModel(sheet="x", name="x", outcome=o, exposures=exposures, shared=held, drift=r.drift, hold_out=r.hold_out)) for o in r.outcomes]
    cuts = [p.cut() for p in panels]
    if not study_only:
        _eligibility(cuts, who)
    fits, out, proof, persons = _fit(panels, cuts, who, r, r.seed, lambda t: tick(.35 * t))
    checked = _judge(panels, who, r, lambda t: tick(.35 + .65 * t)) if judge else dict(done=False, why="not evaluated in this study")
    who.code(persons)       # back to everybody, after the shorter fits
    D, O, K = len(out["log_posterior"]), len(r.outcomes), len(r.exposures)
    responses, differences, links, spread, cautions, sure = [], [], [], [], [], []
    name = lambda j: f"{r.outcomes[j]}{f' ({panels[j].unit})' if panels[j].unit else ''}"       # noqa: E731
    for j in range(O):
        for k, e in enumerate(r.exposures):
            b = .1 * cuts[j]["within"] * out["effects"][:, j, k]       # in units of the outcome, for 10% above the usual of the average person
            if not who.groups:
                responses.append([name(j), e, "Everybody", len(cuts[j]["persons"]), *_interval(b[:, 0])])
            for m, sizes in who.groups.items():
                for g, n in sizes.items():
                    if n >= MIN_GROUP:
                        responses.append([name(j), e, f"{m}: {g}", sum(p in set(cuts[j]["persons"]) for p, x in zip(persons, who.M[:, who.at[m, g]]) if x), *_interval(b[:, 0] + b[:, who.at[m, g]])])
                for g, h in combinations([g for g, n in sizes.items() if n >= MIN_GROUP], 2):
                    differences.append([name(j), e, f"{m}: {h} against {g}", *_interval(b[:, who.at[m, h]] - b[:, who.at[m, g]])])
            for m, (_, sd) in who.sd.items():
                differences.append([name(j), e, f"{m}: per {_fmt(sd)} {s.columns[m]['unit'] or ''} more".replace("  ", " "), *_interval(b[:, who.at[m]])])
            at, G = j * (1 + K) + 1 + k, out["own_cov"].reshape(D, O * (1 + K), -1)
            spread.append([name(j), f"Response to 10% more {e}, SD between persons alike", *_interval(.1 * cuts[j]["within"] * np.sqrt(G[:, at, at]))])
            spread.append([name(j), f"{e} fades in, days", *_interval(fits[j].tau[:, k])])
            if np.log(fits[j].tau[:, k]).std() / (np.log(r.fades_to / r.fades_from) / np.sqrt(12)) > .8:
                cautions.append(f"The data say little about how long {e} lasts in {r.outcomes[j]}. The range you gave decides most of it.")
        spread.append([name(j), "Scatter of one test, SD", *_interval(fits[j].scatter())])
    G, S = out["own_cov"].reshape(D, O * (1 + K), -1), out["scatter_cov"].reshape(D, O, O)
    link = lambda C, a, b: _interval(C[:, a, b] / np.sqrt(C[:, a, a] * C[:, b, b]))       # noqa: E731
    both = {}
    for a, b in combinations(range(O), 2):
        pair = f"{r.outcomes[a]} and {r.outcomes[b]}"
        both[pair] = n = len(set(cuts[a]["persons"]) & set(cuts[b]["persons"]))
        same = len(cuts[a]["tests"].select("_who", "_t").join(cuts[b]["tests"].select("_who", "_t"), on=["_who", "_t"]))
        if n < MIN_PERSONS:
            cautions.append(f"Only {n} persons have both {pair}, so nothing is said about how they are linked.")
            continue
        links.append([pair, "Own levels: who is high in one is high in the other", n, *link(G, a * (1 + K), b * (1 + K))])
        links += [[pair, f"Own responses to {e}", n, *link(G, a * (1 + K) + 1 + k, b * (1 + K) + 1 + k)] for k, e in enumerate(r.exposures)]
        if same >= 30:
            links.append([pair, "Scatter of tests on the same day", n, *link(S, a, b)])
            cautions.append(f"If a few tests of {pair} are far off, the range for their link on the same day is too narrow.")
    # what else differs between the groups
    about, usual = [], np.array([[float(e.filter(pl.col("_who") == p)["x"].sum()) / (panels[0].end - float(e.filter(pl.col("_who") == p)["_t"].min()) + 1) for e in panels[0].events] for p in persons])
    for m, sizes in who.groups.items():
        for g, n in sizes.items():
            on = who.M[:, who.at[m, g]] > 0
            about.append([f"{m}: {g}", n, *(sum(len(c["tests"].filter(pl.col("_who") == p)) for p, x in zip(persons, on) if x) for c in cuts), *(float(v) for v in usual[on].mean(0)), "yes" if n >= MIN_GROUP else f"no, fewer than {MIN_GROUP} persons"])
        big = [who.M[:, who.at[m, g]] > 0 for g, n in sizes.items() if n >= MIN_GROUP]
        for k, e in enumerate(r.exposures):
            if stats.f_oneway(*(np.log(np.maximum(usual[on, k], 1e-9)) for on in big)).pvalue < .05:
                cautions.append(f"Groups by {m} also differ in their usual {e}. A difference in response may come from the amount and not from {m}.")
    if small := [f"{m}: {g} ({n})" for m, q in who.groups.items() for g, n in q.items() if n < MIN_GROUP]:
        cautions.append(f"Nothing is said about groups of fewer than {MIN_GROUP} persons: {', '.join(small)}. They still count for everybody together.")
    if who.unknown:
        cautions.append(f"{len(who.unknown)} persons were left out because {' or '.join(who.names)} is not known.")
    tested = pl.concat([c["tests"].select("_who", "_t") for c in cuts]).unique()
    for p, c, o in zip(panels, cuts, r.outcomes):
        if len(c["tests"]) < .95 * len(tested):
            cautions.append(f"{o} is missing on {len(tested) - len(c['tests'])} of {len(tested)} test days. If low or high values were the ones left out, its response is wrong and its range too narrow: in a study with known answers such ranges held the truth in about 6 of 10 cases.")
        if len(c["persons"]) < len(persons):
            cautions.append(f"{o} is known for {len(c['persons'])} of {len(persons)} persons. The others are assumed to be missing for reasons that do not depend on their value.")
        if p.gaps and sum(p.gaps) and o == r.outcomes[0]:
            cautions.append("Days without a recorded exposure count as zero exposure.")
    if who.names:
        cautions.append(f"These groups were not assigned at random. Whatever else differs between them, such as age, training history or the coach, may explain a difference. The result holds for persons like these {len(persons)} and is not carried over to others.")
    clear = [d for d in differences if d[4] > 0 or d[5] < 0]
    if len(differences) > 2 and clear:
        cautions.append(f"{len(differences)} differences were looked at together. With four groups, about 1 study in 8 with known answers showed a difference that was not there. Treat a single one as a lead.")
    if not checked["done"]:
        said = f"It could not be judged on later dates: {checked['why']}"
    else:
        a = checked["against"]
        words = {"better": "better than", "worse": "worse than", "no clear difference": "not clearly different from"}
        compared = {"Same model, no groups": "the same model without groups", "Each outcome by itself": "each outcome by itself", "Own usual level": "the own usual level"}
        verdicts = [f"{words[a[k]['verdict']]} {q}" for k, q in compared.items() if k in a and "reason" not in a[k]]
        said = (f"On {checked['tests']} later tests its forecasts are " + ", ".join(verdicts) + "."
                if verdicts else f"There are descriptive scores for {checked['tests']} later tests, with no supported comparison interval.")
        cautions.extend(dict.fromkeys(v["reason"] for v in a.values() if "reason" in v))
        if any(v["verdict"] == "worse" for v in a.values()):
            cautions.insert(0, "A simpler model forecasts later tests better. Use the simpler one.")
    if clear:
        d = max(clear, key=lambda d: abs(d[3]) / (d[5] - d[4]))
        lead = f"The response of {d[0]} to {d[1]} {'may differ' if len(differences) > 2 else 'differs'} by {d[2].split(':')[0]}. {d[2]}: {'+' if d[3] > 0 else ''}{_fmt(d[3])} for 10% more, 95% range {_fmt(d[4])} to {_fmt(d[5])}."
    elif differences:
        lead = f"No clear difference in response by {' or '.join(who.names)}. That is not proof that all respond alike."
    else:
        x = responses[0]
        lead = f"With 10% more {x[1]} for a long time, {x[0]} changes by {_fmt(x[4])}, 95% range {_fmt(x[5])} to {_fmt(x[6])}."
    ranges = ["Estimate", "Low 95%", "High 95%"]
    tables = [table("Response to 10% more for a long time", ["Outcome", "Exposure", "Persons who", "Persons", *ranges], responses)]
    if differences:
        tables.append(table("Differences in response", ["Outcome", "Exposure", "Difference", *ranges], differences))
    if links and study_only:
        tables.append(table("What moves together (correlation, −1 to 1)", ["Outcomes", "Link", "Persons with both", *ranges], links))
    if links and not study_only:
        cautions.append("Cross-outcome correlations withheld. Level and same-day scatter intervals missed coverage targets and response covariance can be weakly identified.")
    tables.append(table("Spread, fading and scatter", ["Outcome", "Part", *ranges], spread))
    if about:
        tables.append(table("What else differs between the groups", ["Group", "Persons", *(f"Tests of {o}" for o in r.outcomes), *(f"Usual {e} per day" for e in r.exposures), "Reported"], about))
    if checked["done"]:
        tables.append(checked.pop("table"))
    return _done(f"{lead} {said}", tables, sum(p.incomplete for p in panels), [*cautions, NOT_CAUSAL],
                 [dict(name="Chains agree (largest R-hat)", rows=[[float(out["rhat"].max())]]), dict(name="Fewest independent draws", rows=[[float(out["effective"].min())]])],
                 dict(kind="responses"), persons=len(persons), evaluation=checked, version=VERSION, worker=proof)
