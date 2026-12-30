"""Experiments that are written down before the data exist: who gets what and when is drawn at random, the analysis is fixed, and the chance of seeing an effect is known.

Because chance decides who gets which condition, the result may be read as an effect of the condition on these persons. That holds only while the
sheet follows the registration, so every departure is counted and, when there are too many, the causal wording is withdrawn.
"""
from __future__ import annotations

import itertools
from datetime import date, datetime
from typing import Annotated, Literal

import numpy as np
import polars as pl
from pydantic import Field, model_validator
from scipy import stats

from .analyse import Sheet, _done, _fmt, _mean_ci, _normal_p, _serial, table
from .response import Refusal
from .sheets import Name, Ref, one_protocol, role
from .squad import Request

VERSION = "experiment@1.3.0"
EXACT = 14       # up to this many pairs every possible draw is counted; above it 20,000 are drawn


class RegisterExperiment(Request):
    """Write an experiment down before it starts: two conditions, who gets which and when (drawn at random), what is measured, and how it will be judged."""
    name: Name
    question: Annotated[str, Field(min_length=5, max_length=500)]
    design: Literal["one person", "crossover", "groups"]
    conditions: Annotated[list[Name], Field(min_length=2, max_length=2)]        # the first is the comparison
    persons: Annotated[list[Name], Field(min_length=1, max_length=500)]
    blocks: Annotated[list[Name], Field(max_length=500)] = []        # groups only: the block of each person, in the same order; conditions are balanced within blocks
    second: Annotated[list[Name], Field(max_length=2)] = []        # groups only: two levels of a second condition, crossed with the first
    pairs: Annotated[int, Field(ge=1, le=60)] = 1        # how often each person gets both conditions; groups use 1
    outcome: Name
    unit: Annotated[str, Field(max_length=30)] | None = None
    smallest: Annotated[float, Field(gt=0)]        # the smallest difference that matters
    noise: Annotated[float, Field(gt=0)]        # SD of one test of the same person on another day (typical error)
    between: Annotated[float, Field(gt=0)] | None = None        # SD between persons, for groups; or SD of persons' own responses, for a crossover
    carryover_bound: float | None = Field(default=None, gt=1e-9, le=1e12)
    population_prior_sd: float | None = Field(default=None, gt=1e-9, le=1e12)
    measurement_dates: Annotated[list[date], Field(max_length=120)] = Field(default_factory=list)
    masking: Literal["unspecified", "open", "assessor", "double"] = "unspecified"
    washout_days: Annotated[int, Field(ge=0, le=365)] | None = None
    rest: Annotated[str, Field(max_length=300)] = ""        # what separates the sessions, so that one condition does not run into the next
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1

    @model_validator(mode="after")
    def _fits(self):
        if len(set(self.persons)) < len(self.persons) or self.conditions[0] == self.conditions[1]:
            raise ValueError("name every person and condition once")
        if self.design == "one person" and (len(self.persons) > 1 or self.pairs < 6):
            raise ValueError("one person needs at least 6 pairs of sessions: with fewer, even a perfect result can be chance")
        if self.design == "crossover" and len(self.persons) < 6:
            raise ValueError("a crossover needs at least 6 persons")
        if self.design == "groups" and (len(self.persons) < 8 or self.pairs != 1 or self.between is None):
            raise ValueError("groups need at least 8 persons, one session each, and the SD between persons")
        if self.design == "groups" and self.washout_days is not None:
            raise ValueError("a parallel group has no crossover washout")
        if (self.blocks or self.second) and self.design != "groups":
            raise ValueError("blocks and a second condition belong to groups")
        if self.second and (len(set(self.second)) != 2 or len(self.persons) < 16):
            raise ValueError("a second condition needs two different levels and at least 16 persons")
        if self.blocks:
            size = min(self.blocks.count(b) for b in set(self.blocks))
            if len(self.blocks) != len(self.persons) or len(set(self.blocks)) < 2 or size < (4 if self.second else 2):
                raise ValueError("name the block of every person: at least two blocks, each with room for every combination of conditions")
        if self.carryover_bound is not None and self.population_prior_sd is None:
            raise ValueError("Register a balanced hierarchical crossover before bounding residual carryover.")
        if self.population_prior_sd is not None and (
                self.design != "crossover" or self.pairs != 1 or len(self.persons) % 2 or
                not self.unit or not self.between or self.washout_days is None or self.washout_days < 1
                or not self.rest.strip() or not self.measurement_dates or self.masking == "unspecified"):
            raise ValueError("Hierarchical estimation requires a balanced two-period crossover, unit, "
                             "between-person response SD, masking plan, dated sessions and washout.")
        if self.measurement_dates:
            expected = 1 if self.design == "groups" else 2 * self.pairs
            if len(self.measurement_dates) != expected:
                raise ValueError("supply one measurement date per session in order")
            if any((b - a).days < max(1, self.washout_days or 0)
                   for a, b in zip(self.measurement_dates, self.measurement_dates[1:])):
                raise ValueError("measurement dates must increase and respect washout")
        return self


class AnalyseExperiment(Request):
    """Analyse a registered experiment exactly as it was registered, and count every departure from it."""
    experiment: str
    sheet: str
    outcome: Ref
    session: Ref | None = None        # the column with the session number of the registration; not needed for groups
    masking_confirmed: bool = False
    received: Ref | None = None        # the condition that was really given, if it was recorded
    received_second: Ref | None = None        # the same for a second condition


def spread(r: RegisterExperiment) -> tuple[float, float, int]:
    """(SD of one independent difference, factor that turns it into the error of the mean, degrees of freedom)."""
    n = len(r.persons)
    if r.design == "one person":
        return np.sqrt(2) * r.noise, 1 / np.sqrt(r.pairs), r.pairs - 1
    if r.design == "crossover":
        return float(np.hypot(r.noise * np.sqrt(2 / r.pairs), r.between or 0)), 1 / np.sqrt(n), n - 1
    return float(np.hypot(r.noise, r.between)), np.sqrt(1 / (n // 2) + 1 / (n - n // 2)), n - 2 - max(0, len(set(r.blocks)) - 1) - 2 * bool(r.second)


def power(effect: float, error: float, df: float) -> float:
    crit = stats.t.ppf(.975, df)
    delta = effect / error
    if not np.isfinite(delta) or abs(delta) > 1e6:
        raise Refusal("Planning effect exceeds the supported numerical range relative to the error.")
    value = float(stats.nct.sf(crit, df, delta) + stats.nct.cdf(-crit, df, delta))
    if not 0 <= value <= 1:
        # For large positive shifts the lower noncentral t tail can return NaN.
        # T squared has a noncentral F distribution with one numerator degree of freedom.
        value = float(stats.ncf.sf(crit*crit, 1, df, delta*delta))
    if not 0 <= value <= 1:
        raise Refusal("The two-sided planning power could not be resolved.")
    return value


def register(r: RegisterExperiment) -> dict:
    rng, a, rows = np.random.default_rng(r.seed), r.conditions, []
    if r.blocks or r.second:
        cells, given = [(c, *more) for more in ([(v,) for v in r.second] or [()]) for c in a], {}
        blocks = r.blocks or [""] * len(r.persons)
        for block in dict.fromkeys(blocks):
            inside = [p for p, b in zip(r.persons, blocks) if b == block]
            order = [cells[i] for i in rng.permutation(len(cells))]
            for j, i in enumerate(rng.permutation(len(inside))):
                given[inside[i]] = order[j % len(cells)]
        rows = [[p, 1, *given[p]] for p in r.persons]
    elif r.design == "groups":
        n = len(r.persons)
        mixed = [r.persons[i] for i in rng.permutation(n)]
        given = {p: a[j % 2] for j, p in enumerate(mixed)}
        rows = [[p, 1, given[p]] for p in r.persons]
    else:
        # in each pair chance decides the order; in a crossover both orders are equally common in every pair, as far as the number allows
        for k in range(r.pairs):
            first = rng.permutation([j % 2 for j in range(len(r.persons))]) if r.design == "crossover" else rng.integers(0, 2, 1)
            for i, p in enumerate(r.persons):
                rows += [[p, 2 * k + 1, a[first[i]]], [p, 2 * k + 2, a[1 - first[i]]]]
        rows.sort(key=lambda q: (r.persons.index(q[0]), q[1]))
    sd, factor, df = spread(r)
    chance, half, unit = power(r.smallest, sd * factor, df), float(stats.t.ppf(.975, df) * sd * factor), f" {r.unit}" if r.unit else ""
    sizes = [("one person", "pairs", range(6, 61)), ("crossover", "persons", range(6, 501)), ("groups", "persons", range(8, 501, 2))]
    word, options = next((w, o) for d, w, o in sizes if d == r.design)
    need = next((m for m in options if power(r.smallest, *(lambda s, f, v: (s * f, v))(*_with(r, m))) >= .8), None)
    curve = [[float(e), 100 * power(e, sd * factor, df)] for e in r.smallest * np.linspace(.25, 3, 12)]
    reading = f"Under the planning t approximation, if the true difference is {_fmt(r.smallest)}{unit}, this experiment will see it in {100 * chance:.0f} of 100 tries."
    cautions = []
    if chance < .8:
        reading += f" That is too few. {need} {word} would give 80." if need else f" That is too few, and even {options[-1]} {word} would not give 80."
    cautions.append("Keep the list of who gets what away from those who take part and those who measure, if you can.")
    if r.design != "groups":
        cautions.append(f"One condition must not run into the next. {r.rest or 'Nothing is written about rest between sessions.'}")
    if r.design == "one person":
        cautions.append("The answer will be about this person only.")
    if r.design != "groups" and (r.washout_days is None or not r.rest.strip()):
        cautions.append("Register a minimum gap in days and explain carry-over control before interpreting an effect.")
    if not r.measurement_dates:
        cautions.append("Only session order was specified. Calendar adherence cannot be checked.")
    if r.design == "one person":
        cautions.append("Planning power uses a paired t approximation. The randomization test can have different power, especially with few pairs.")
    if r.masking == "unspecified":
        cautions.append("Masking was not specified. The analysis will be exploratory.")
    analysis = ANALYSIS[r.design]
    if r.blocks or r.second:
        cautions.append("The planning SD between persons is the spread within one block." if r.blocks else "The chance shown is for the first condition, averaged over the second.")
        analysis = ("Linear model of the outcome on the drawn condition" + (", the second condition and their interaction" if r.second else "") + (", with one level per block" if r.blocks else "")
                    + ". HC3 standard errors and a t interval. Two-sided, 5%." + (" The first condition is the main question. The other two are secondary, with Holm correction." if r.second else ""))
    if r.population_prior_sd is not None:
        analysis += (f" Secondary normal hierarchy with zero-centred population prior SD {r.population_prior_sd}, "
                     f"known response SD {r.between} and independent single-test noise SD {r.noise}. "
                     "Requires complete adherence and no carryover or period effect.")
    if r.carryover_bound is not None:
        analysis += (f" Sensitivity subtracts period-two shifts after each condition independently "
                     f"within +/-{r.carryover_bound:g} {r.unit} and refits the population posterior at all four corners.")
        cautions.append("The sensitivity bound is an assumption. Power and primary inference assume no carryover.")
    if r.design == "one person" and r.pairs > EXACT:
        analysis = analysis.replace("exact test of all orders that chance could have drawn", "Monte Carlo test of 20,000 orders with a plus-one correction")
    return dict(reading=reading, tables=[table("Who gets what", ["Person", "Session", "Condition", *(["Second condition"] if r.second else [])], rows), table("Chance of seeing a true difference", [f"True difference{f' ({r.unit})' if r.unit else ''}", "Chance, %"], curve)],
                analysis=analysis, power=100 * chance, needed=need, half_width=half, cautions=cautions, checks=[], left_out=0, figure=None)


ANALYSIS = {"one person": "Mean of the differences within pairs, with a t interval over pairs, and the exact test of all orders that chance could have drawn. Two-sided, 5%.",
            "crossover": "Mean over persons of each person's difference between the conditions, with a t interval over persons. Two-sided, 5%.", "groups": "Difference between the two groups as they were drawn, with a Welch interval. Two-sided, 5%."}


def _with(r: RegisterExperiment, m: int) -> tuple[float, float, int]:
    c = r.model_copy(update=dict(pairs=m) if r.design == "one person" else dict(persons=[str(i) for i in range(m)]))
    return spread(c)


def flip_p(d: np.ndarray, rng) -> float:
    """Share of all equally likely orders that give a mean difference at least as far from zero."""
    # Binary floats have power-of-two denominators. Compare the exact signed
    # totals of the submitted differences, without a tolerance in outcome units.
    ratios = [float(x).as_integer_ratio() for x in d]
    denominator = max(q for _, q in ratios)
    values = [p * (denominator // q) for p, q in ratios]
    seen, n = abs(sum(values)), len(values)
    exact = n <= EXACT
    signs = (itertools.product((1, -1), repeat=n) if exact
             else rng.choice((1, -1), (20000, n)).tolist())
    far = sum(abs(sum(x * sign for x, sign in zip(values, row))) >= seen for row in signs)
    return far / (1 << n) if exact else (far + 1) / (len(signs) + 1)


def _adjusted(q: RegisterExperiment, both: pl.DataFrame, sheet: Sheet):
    """First condition (and second, and their interaction) with one level per block, half-half coded, so each effect is averaged over the other."""
    a, b = q.conditions
    if q.blocks:
        both = both.join(pl.DataFrame(dict(_who=q.persons, _block=q.blocks)), on="_who", how="left")
    used = both.drop_nulls("_y").sort("_who")
    y, first = used["_y"].to_numpy(), (used["_given"] == b).to_numpy() - .5
    X, names = [np.ones(len(y)), first], [f"{b} minus {a}"]
    if q.second:
        other = (used["_second"] == q.second[1]).to_numpy() - .5
        X += [other, first * other]
        names += [f"{q.second[1]} minus {q.second[0]}", "Interaction: difference between the differences"]
    if q.blocks:
        X += [(used["_block"] == v).to_numpy().astype(float) for v in sorted(used["_block"].unique())[1:]]
    X = np.column_stack(X)
    cells = used.group_by("_given", *(["_second"] if q.second else [])).agg(pl.col("_y").mean().alias("m"), pl.len().alias("n")).sort(pl.all().exclude("m", "n"))
    if len(cells) < (4 if q.second else 2) or cells["n"].min() < 3:
        raise Refusal("Every combination of conditions needs at least 3 persons with a value.")
    n, p = X.shape
    if n < p + 6 or np.linalg.matrix_rank(X) < p:
        raise Refusal("Too few values are left to separate the conditions from the blocks.")
    pinv = np.linalg.pinv(X)
    beta, hat = pinv @ y, np.einsum("ij,ji->i", X, pinv)
    left = y - X @ beta
    if (1 - hat).min() < 1e-8 or np.abs(left).max() <= 1e-12 * max(1., np.abs(y).max()):
        raise Refusal("One value decides a whole combination, or nothing varies, so there is no error to judge against.")
    se = np.sqrt(((pinv * (left / (1 - hat))) ** 2).sum(1))
    t = stats.t.ppf(.975, n - p)
    found = [[label, float(beta[i]), float(beta[i] - t * se[i]), float(beta[i] + t * se[i]), float(2 * stats.t.sf(abs(beta[i]) / se[i], n - p))] for i, label in enumerate(names, 1)]
    extras = []
    if q.second:
        from .analyse import holm
        extras.append(table("Second condition and interaction (secondary)", ["Comparison", "Difference", "Low 95%", "High 95%", "p", "p, adjusted"],
                            [[*row, v] for row, v in zip(found[1:], holm(sheet, [row[4] for row in found[1:]]))]))
    detail = table("Each combination", ["Condition", *(["Second condition"] if q.second else []), f"Mean {q.outcome}", "Persons"], cells.rows())
    return *found[0][1:], n, detail, extras, _normal_p(left)


def shifted_posterior(rows, fit, after_a, after_b):
    """Re-evaluate the frozen hierarchy for a specified second-period contamination."""
    adjusted = []
    for person, order, received, first, second, noise in rows:
        shift = after_a if order == "AB" else after_b
        if shift and second-shift == second:
            raise Refusal("The carryover bound is below the resolution of the second measurement.")
        adjusted.append([person, order, received, first, second-shift, noise])
    try:
        result = fit(adjusted)
    except (ValueError, ImportError) as error:
        raise Refusal(str(error)) from error
    mean = result["posterior_mean"]
    half = float(stats.norm.ppf(.975))*result["posterior_sd"]
    if not np.isfinite([mean, half, mean-half, mean+half]).all() or not mean-half < mean < mean+half:
        raise Refusal("The conditional population interval cannot be resolved.")
    return [after_a, after_b, mean, mean-half, mean+half]


def analyse(plan: dict, frame: pl.DataFrame, columns: dict, r: AnalyseExperiment, registered: str) -> dict:
    q = RegisterExperiment(**plan["request"])
    who, when = role(columns, "subject"), role(columns, "time")
    if not who:
        raise Refusal("Say which column holds the subject first.")
    if columns.get(r.outcome, {}).get("type") not in ("number", "integer"):
        raise Refusal(f"{r.outcome} is not a number column.")
    if q.unit and columns[r.outcome]["unit"] != q.unit:
        raise Refusal(f"The registration is in {q.unit}; {r.outcome} is in {columns[r.outcome]['unit'] or 'no stated unit'}. Set or convert the unit.")
    if q.design != "groups" and not r.session:
        raise Refusal("Say which column holds the session number.")
    if r.session and columns.get(r.session, {}).get("type") != "integer":
        raise Refusal(f"{r.session} must hold the session numbers as whole numbers.")
    if r.received and r.received not in columns:
        raise Refusal(f"There is no column {r.received!r}.")
    if q.second and r.received and not r.received_second:
        raise Refusal("Say which column holds the second condition that was given.")
    if r.received_second and (not q.second or r.received_second not in columns):
        raise Refusal("The second condition given needs a registered second condition and a column of the sheet.")
    one_protocol(frame, columns, {r.received, r.received_second})
    ask = {"_who": pl.col(who).cast(pl.String), "_n": pl.col(r.session).cast(pl.Int64) if r.session else pl.lit(1, pl.Int64), "_y": pl.col(r.outcome).cast(pl.Float64)}
    if r.received:
        ask["_got"] = pl.col(r.received).cast(pl.String)
    if r.received_second:
        ask["_also"] = pl.col(r.received_second).cast(pl.String)
    if when and columns[when]["type"] in ("date", "datetime"):
        ask["_day"] = pl.col(when).cast(pl.Date)
    data = frame.select(**ask).filter(pl.col("_who").is_not_null() & pl.col("_n").is_not_null())
    if data.select("_who", "_n").is_duplicated().any():
        raise Refusal("Some sessions have several rows. An experiment has one value for each person and session.")
    drawn = pl.DataFrame(plan["tables"][0]["rows"], schema={"_who": pl.String, "_n": pl.Int64, "_given": pl.String} | ({"_second": pl.String} if q.second else {}), orient="row")
    both = drawn.join(data, on=["_who", "_n"], how="left")
    extra = frame.height - data.height + len(data.join(drawn, on=["_who", "_n"], how="anti"))
    if not both["_y"].drop_nulls().is_finite().all():
        raise Refusal("Experiment outcomes must be finite.")
    lost = int(both["_y"].is_null().sum())
    wrong = pl.col("_got") != pl.col("_given") if r.received else pl.lit(False)
    if r.received_second:
        wrong = wrong.fill_null(False) | (pl.col("_also") != pl.col("_second")).fill_null(False)
    swapped = both.filter(pl.col("_y").is_not_null() & wrong).height
    early = int((both["_day"].drop_nulls() < datetime.fromisoformat(registered).date()).sum()) if "_day" in both.columns else 0
    a, b = q.conditions
    checks, rng, extras = [], np.random.default_rng(q.seed), []
    if q.blocks or q.second:
        mean, low, high, p, units, detail, extras, normal = _adjusted(q, both, Sheet(frame, columns))
        checks.append(dict(name="Normal spread around the model (Shapiro-Wilk p)", rows=[[normal]]))
    elif q.design == "groups":
        x, y = (both.filter(pl.col("_given") == c)["_y"].drop_nulls().to_numpy() for c in (a, b))
        if min(len(x), len(y)) < 3:
            raise Refusal("At least 3 persons in each group need a value.")
        sheet = Sheet(frame, columns)
        scale = columns[r.outcome]["unit"] or "unspecified"
        observed = both.drop_nulls("_y").sort("_who")
        # Provider order is lexical. Encode the registered order to retain B minus A.
        fit = sheet.statistic("contrast.independent", [scale], values=observed["_y"].to_list(),
                              groups=["0" if c == a else "1" for c in observed["_given"]],
                              subjects=observed["_who"].to_list())
        sheet.providers[-1].update(levels=[a, b])
        pair = fit["pairs"][0]
        mean, p, units = pair["difference"], pair["p"], len(observed)
        low, high = pair["ci"]
        rows = []
        for label, values in ((a, x), (b, y)):
            limits = _mean_ci(sheet, values, scale)
            sheet.providers[-1].update(group=label)
            rows.append([label, float(values.mean()), *limits, len(values)])
        detail = table("Each group", ["Condition", f"Mean {q.outcome}", "Low 95%", "High 95%", "Persons"], rows)
        checks.append(dict(name="Normal spread in each group (Shapiro-Wilk p)", rows=[[_normal_p(x), _normal_p(y)]]))

    else:
        pair = both.with_columns(k=(pl.col("_n") - 1) // 2, s=pl.when(pl.col("_given") == b).then(1.).otherwise(-1.)).drop_nulls("_y")
        d = pair.group_by("_who", "k").agg(d=(pl.col("_y") * pl.col("s")).sum(), n=pl.len(), first=(pl.col("s").sort_by("_n").first())).filter(pl.col("n") == 2).sort("_who", "k")
        if q.design == "one person":
            v = d["d"].to_numpy()
            if len(v) < 6:
                raise Refusal(f"Only {len(v)} pairs are complete; 6 are needed.")
            detail = table("Each pair", ["Pair", f"{b} minus {a}"], [[int(k) + 1, float(x)] for k, x in zip(d["k"], v)])
            serial = _serial(v - v.mean(), np.zeros(len(v), int)) if len(v) > 7 else None
            checks.append(dict(name="Left-over link between neighbouring pairs", rows=[[serial]]))
        else:
            each = d.group_by("_who").agg(pl.col("d").mean(), pl.len().alias("n")).sort("_who")
            v = each["d"].to_numpy()
            if len(v) < 6:
                raise Refusal(f"Only {len(v)} persons have a complete pair; 6 are needed.")
            detail = table("Each person", ["Person", f"{b} minus {a}", "Pairs"], each.rows())
        if v.std() <= 1e-12 * np.abs(v).max():
            raise Refusal("The differences are all the same, so there is no error to judge against.")
        late, soon = d.filter(pl.col("first") < 0)["d"].to_numpy(), d.filter(pl.col("first") > 0)["d"].to_numpy()       # order drawn at random, so it should not matter
        checks.append(dict(name=f"Does the order matter? Difference when {a} came first and when {b} came first", rows=[[float(late.mean()) if len(late) else None, float(soon.mean()) if len(soon) else None]]))
        checks.append(dict(name="Normal spread of the differences (Shapiro-Wilk p)", rows=[[_normal_p(v)]]))
        mean, se = float(v.mean()), v.std(ddof=1) / np.sqrt(len(v))
        half, units = float(stats.t.ppf(.975, len(v) - 1) * se), len(v)
        p = flip_p(v, rng) if q.design == "one person" else float(2 * stats.t.sf(abs(mean) / se, len(v) - 1))
    if q.design != "groups":
        low, high = mean - half, mean + half
    unit, planned = f" {q.unit}" if q.unit else "", len(drawn)
    departures = []
    if q.measurement_dates and "_day" in both.columns:
        missed = sum(day != q.measurement_dates[n - 1] for n, day in both.select("_n", "_day").iter_rows())
        if missed:
            departures.append(f"{missed} sessions lack the registered measurement date or took place on another day.")
    if "_day" not in both.columns or both["_day"].null_count():
        departures.append("Session dates are incomplete.")
    else:
        if (both["_day"] == datetime.fromisoformat(registered).date()).any():
            departures.append("Dates alone cannot establish order on the registration day.")
        if q.design != "groups":
            gaps = both.sort("_who", "_n").select(pl.col("_day").diff().over("_who").dt.total_days()).to_series().drop_nulls()
            if (gaps < max(1, q.washout_days or 0)).any():
                departures.append("Sessions are out of order or violate the minimum gap.")
    if q.design != "groups" and (q.washout_days is None or not q.rest.strip()):
        departures.append("Carry-over control was not registered.")
    if q.masking == "unspecified" or (q.masking != "open" and not r.masking_confirmed):
        departures.append("Masking was unspecified or not confirmed.")
    if not r.received or both["_got"].null_count() or (q.second and both["_also"].null_count()):
        departures.append("Actual allocation is incomplete.")
    if q.outcome != r.outcome:
        departures.append("The outcome column differs from the registration.")
    broken = bool(early or lost or swapped or extra or departures)
    sure = p < .05 and (low > 0 or high < 0)
    size = f"{_fmt(abs(mean))}{unit} {'more' if mean > 0 else 'less'}"
    span = f"95% range {_fmt(low)} to {_fmt(high)}"
    place = f" in {q.persons[0]}" if q.design == "one person" else " in these persons"
    if not sure and not broken:
        reading = f"No clear difference: {b} against {a} is {_fmt(mean)}{unit}, {span}. " + ("Differences that matter are ruled out." if -q.smallest < low and high < q.smallest else "A difference that matters is still possible.")
    elif broken:
        reading = f"With {b}, {q.outcome} was {size} than with {a}{place}, {span}. It may not be read as an effect, because the experiment was not carried out as registered."
    else:
        reading = f"{b} gives {size} {q.outcome} than {a}{place}, {span}. " + ("All of that range is larger than what matters." if min(abs(low), abs(high)) >= q.smallest else "All of that range is smaller than what matters." if max(abs(low), abs(high)) < q.smallest else "Part of that range is smaller than what matters.")
    cautions = []
    if early:
        cautions.append(f"{early} tests are dated before the registration. This is an exploration, not a registered experiment.")
    cautions.extend(departures)
    if q.blocks and len(drawn) < 50:        # registered miss, docs/lab/inference-protocol.md
        cautions.append("With few persons per block the interval is a little wider than it needs to be: it held the true difference 97 to 98% of the time in the registered check, not 95%.")
    if q.masking == "open":
        cautions.append("An open design cannot rule out expectation or assessor bias.")
    if lost:
        cautions.append(f"{lost} of {planned} planned sessions have no value. If they are missing for a reason linked to the condition, the result is off.")
    if swapped:
        cautions.append(f"In {swapped} sessions another condition was given than drawn. The analysis keeps to what was drawn.")
    if extra:
        cautions.append(f"{extra} rows of the sheet are not in the registration and were not used.")
    if not r.received:
        cautions.append("Which condition was really given is not recorded in the sheet, so nobody can check that the draw was followed.")
    cautions.append("The answer is about this person only." if q.design == "one person" else "It is about persons like these, under these conditions.")
    found = [[f"{b} minus {a}", mean, low, high, p, q.smallest, units]]
    out = _done(reading, [table(f"{q.outcome}{f' ({q.unit})' if q.unit else ''}", ["Comparison", "Difference", "Low 95%", "High 95%", "p", "Smallest that matters", "Pairs" if q.design == "one person" else "Persons"], found), detail, *extras,
                          table("Kept to the registration?", ["Planned sessions", "Without a value", "Another condition given", "Dated before registration", "Not registered"], [[planned, lost, swapped, early, extra]])], lost, cautions, checks)
    if q.population_prior_sd is not None:
        if broken:
            cautions.append("Hierarchical response estimates withheld because conduct departed from the protocol.")
        else:
            from dynamis_stats.registry import REVISION, SCHEMA_VERSION
            from dynamis_stats.research import RESEARCH
            ref = dict(schema_version=SCHEMA_VERSION, method="research.crossover", method_version="1.0.0",
                       policy="normal-hierarchy/v1", units=[q.unit])
            rows = []
            for subject, group in both.sort("_who", "_n").group_by("_who", maintain_order=True):
                def sequence(key):
                    return "".join("A" if value == a else "B" for value in group[key])
                rows.append([subject[0], sequence("_given"), sequence("_got"), *group["_y"].to_list(),
                             float(np.sqrt(2)*q.noise)])
            try:
                fit = RESEARCH.bind(ref)(rows, tau=q.between, prior_sd=q.population_prior_sd)
            except (ValueError, ImportError) as exc:
                raise Refusal(str(exc)) from exc
            out["providers"] = [dict(provider="dynamis-stats", version=REVISION, reference=ref,
                                     kernel=RESEARCH.resolve(ref).kernel, inputs=len(rows))]
            posterior = fit["posterior_mean"]
            sd = fit["posterior_sd"]
            width = float(stats.norm.ppf(.975))*sd
            out["tables"].extend([
                table(f"Population contrast ({q.unit})", ["Posterior mean", "SD", "Low 95%", "High 95%"],
                      [[posterior, sd, posterior-width, posterior+width]]),
                table("Partially pooled contrasts", ["Person", "Observed", "Posterior mean", "Posterior SD"],
                      [[person, values["observed"], values["mean"], values["sd"]]
                       for person, values in fit["people"].items()])])
            out["cautions"].append("Conditional on prespecified variances and absence of period and carryover effects. "
                                   "Individual posterior contrasts do not establish individual causal response.")
            if q.carryover_bound is not None:
                bound = q.carryover_bound
                kernel = RESEARCH.bind(ref)

                def refit(data):
                    return kernel(data, tau=q.between, prior_sd=q.population_prior_sd)

                corners = [shifted_posterior(rows, refit, x, y)
                           for x, y in itertools.product((-bound, bound), repeat=2)]
                out["tables"].append(table(f"Period-two sensitivity ({q.unit})",
                    [f"Shift after {a}", f"Shift after {b}", "Posterior mean", "Low 95%", "High 95%"], corners))
                mn, mx = min(row[3] for row in corners), max(row[4] for row in corners)
                out["reading"] = (f"Assuming no carryover, the primary paired difference "
                                   f"({b} minus {a}) is {_fmt(mean)}{unit}, {span}. "
                                   f"Across registered shifts the outer population limits are "
                                   f"{_fmt(mn)} to {_fmt(mx)} {q.unit}.")
                out["providers"][0]["sensitivity"] = dict(policy="period-two-shifts/1", bound=bound, refits=4)
                out["cautions"].append("Each interval conditions on its shifts. The envelope has no posterior "
                                       "probability of its own. A common period shift cannot be distinguished "
                                       "from common residual carryover. Primary results remain unadjusted.")
    analysis = plan["analysis"]
    if q.design == "one person" and q.pairs > EXACT and units <= EXACT:
        analysis = ANALYSIS[q.design]
    if q.design == "groups" and not (q.blocks or q.second):
        out["providers"] = sheet.providers
    return out | dict(kept=not broken, analysis=analysis, registered=registered, question=q.question, persons=units)
