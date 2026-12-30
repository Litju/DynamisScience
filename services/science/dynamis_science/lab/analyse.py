"""Statistics on a sheet: describe, count, relate, compare, regress, mixed models, reliability, components, trends.

Every method returns the same shape: a plain reading, tables, what was left out, the checks made, and cautions.
The person (subject) is the unit of independence. Methods that assume one row per person refuse repeated rows.
"""
from __future__ import annotations

import warnings
from types import SimpleNamespace
from typing import Annotated, Literal

import numpy as np
import polars as pl
from dynamis_stats.contracts import REQUEST_SCHEMA, evaluate
from dynamis_stats.registry import REGISTRY, REVISION, SCHEMA_VERSION
from dynamis_stats.descriptive import MAX_VALUES as STATS_SAMPLE_LIMIT
from pydantic import Field
from scipy import stats

from . import advanced, domains, extensions, methods
from .response import Refusal
from .sheets import QUANTITY, UNITS, Ref, one_protocol, role
from .squad import Request

NOT_CAUSAL = "This is an association. It shows a cause only if the groups or conditions were assigned at random."


class Describe(Request):
    """Centre, spread and missing values of number columns, for everybody or per group. Intervals are for the mean of persons."""
    method: Literal["describe"] = "describe"
    columns: Annotated[list[Ref], Field(min_length=1, max_length=50)]
    by: Ref | None = None


class Count(Request):
    """How often each category occurs, and whether two categories go together."""
    method: Literal["count"] = "count"
    column: Ref
    by: Ref | None = None


class Relate(Request):
    """Correlations. With several rows per person it relates changes within persons, not differences between them."""
    method: Literal["relate"] = "relate"
    columns: Annotated[list[Ref], Field(min_length=2, max_length=20)]
    ranks: bool = False


class Compare(Request):
    """Difference between groups of persons, or between conditions measured in the same persons."""
    method: Literal["compare"] = "compare"
    outcome: Ref
    by: Ref
    smallest: Annotated[float, Field(gt=0)] | None = None     # smallest difference that matters, in the outcome's unit


class Adjust(Request):
    """Groups of persons who also differ in body size, age or something else: the difference as measured, and the difference with those held equal."""
    method: Literal["adjust"] = "adjust"
    outcome: Ref
    by: Ref
    equal: Annotated[list[Ref], Field(min_length=1, max_length=10)]
    smallest: Annotated[float, Field(gt=0)] | None = None


class Place(Request):
    """One person against others like them: the same group, and the same size, age or other measure held equal. The person is not part of the comparison group."""
    method: Literal["place"] = "place"
    outcome: Ref
    subject: str
    within: Ref | None = None      # compare only with persons who have the same value here
    equal: Annotated[list[Ref], Field(max_length=10)] = []


class Regress(Request):
    """Linear regression with robust intervals, one row per person. ``log`` fits a power relation, so that a body-size exponent is estimated, never assumed."""
    method: Literal["regress"] = "regress"
    outcome: Ref
    terms: Annotated[list[Ref], Field(min_length=1, max_length=20)]
    log: bool = False


class Mixed(Request):
    """Mixed model for repeated measurements: common effects, with each person's own level and, if wanted, own slope for the first number term."""
    method: Literal["mixed"] = "mixed"
    outcome: Ref
    terms: Annotated[list[Ref], Field(min_length=1, max_length=20)]
    own_slopes: bool = True
    serial: bool = False       # tests close in time resemble each other


class Reliability(Request):
    """Test-retest reliability: typical error, smallest detectable change and intraclass correlation."""
    method: Literal["reliability"] = "reliability"
    outcome: Ref
    trials: Ref
    log: bool = False          # error as a percentage


class Reduce(Request):
    """Principal components of several measurements, one row per person."""
    method: Literal["reduce"] = "reduce"
    columns: Annotated[list[Ref], Field(min_length=3, max_length=40)]


class Trend(Request):
    """A drifting level for one person, from tests at uneven times, with a forecast."""
    method: Literal["trend"] = "trend"
    outcome: Ref
    subject: str
    ahead: Annotated[list[Annotated[float, Field(ge=0, le=3650)]], Field(max_length=60)] = []     # time after the last test, in days or in the unit of the time column


class Capacity(Request):
    """Critical power or critical speed: the intensity that maximal efforts settle towards, and the fixed amount of work or distance above it. Needs at least three maximal efforts of 2 to 15 minutes per person."""
    method: Literal["capacity"] = "capacity"
    intensity: Ref
    duration: Ref
    at: Annotated[list[Annotated[float, Field(gt=0)]], Field(max_length=6)] = []       # durations to predict the best intensity for, in the unit of the duration column


class Respond(Request):
    """Whether a role, a cohort or a measure of the person changes the response to an exposure, for one to three outcomes in one model. Tests and daily amounts must be in one sheet: open the daily amounts and use “Add columns of another sheet” to bring in the tests, matched by person and day. A test on a day without a row of amounts is lost. A group is only reported with at least 8 persons."""
    method: Literal["respond"] = "respond"
    outcomes: Annotated[list[Ref], Field(min_length=1, max_length=3)]
    exposures: Annotated[list[Ref], Field(min_length=1, max_length=2)]
    moderators: Annotated[list[Ref], Field(max_length=2)] = []
    shared: Annotated[list[Ref], Field(max_length=4)] = []
    fades_from: Annotated[float, Field(gt=0, le=1000)] = 3
    fades_to: Annotated[float, Field(gt=0, le=1000)] = 60
    drift: bool = True
    hold_out: Annotated[float, Field(ge=.1, le=.5)] = .3
    seed: Annotated[int, Field(ge=0, le=2**31)] = 1


class Analyse(Request):
    """Run one statistical method on a sheet and keep the result with the sheet revision it came from."""
    sheet: str
    run: Annotated[extensions.REQUESTS | advanced.Augmented | advanced.PairedCurve | advanced.CheckedExposure | advanced.MeasurementValue | advanced.RandomSlopes | advanced.Growth | advanced.DriftAlignment | advanced.Decimate | advanced.Alignment | advanced.NewParticipant | advanced.CohortForecast | advanced.ExposureTwin | advanced.TraceProjection | advanced.Functional | advanced.Sequential | advanced.Standardize | advanced.Agreement | advanced.Synthesis | Describe | Count | Relate | Compare | Adjust | Place | Regress | Mixed | Reliability | Reduce | Trend | Capacity | Respond | domains.Visits | domains.Trace, Field(discriminator="method")]


# shared ----------------------------------------------------------------------------------------------

class Sheet:
    def __init__(self, frame: pl.DataFrame, columns: dict[str, dict]):
        self.frame, self.columns, self.subject, self.time = frame, columns, role(columns, "subject"), role(columns, "time")

        self.providers = []

    def statistic(self, method, units, rows=None, *, policy="default/v1", optional_interval=False, **inputs):
        reference = dict(schema_version=SCHEMA_VERSION, method=method, method_version="1.0.0",
                         policy=policy, units=units)
        if method.startswith("research."):
            # Opt-in methods are not stable result-3 contracts. Keep their own registry and evidence.
            from dynamis_stats.canonical import digest
            from dynamis_stats.research import RESEARCH
            try:
                value = RESEARCH.bind(reference)(rows, **inputs)
                evidence = dict(provider="dynamis-stats", version=REVISION, reference=reference,
                                kernel=RESEARCH.resolve(reference).kernel, inputs=len(rows),
                                catalogue_sha256=RESEARCH.catalogue()["catalogue_sha256"],
                                status="experimental", empirical="not_established",
                                request_sha256=digest(dict(reference=reference, rows=rows, options=inputs)),
                                result_sha256=digest(value))
            except (TypeError, ValueError, ImportError, OverflowError) as error:
                raise Refusal(f"{method}: {error}") from error
            self.providers.append(evidence)
            return value
        if rows is not None:
            raise Refusal("Stable methods require named contract inputs.")
        request = dict(schema_version=REQUEST_SCHEMA, reference=reference, inputs=inputs)
        envelope = evaluate(request)
        self.providers.append(dict(provider="dynamis-stats", version=REVISION, reference=reference,
                                   kernel=REGISTRY.resolve(reference).kernel,
                                   inputs=inputs["n"] if "n" in inputs else len(next(iter(inputs.values()))),
                                   envelope=envelope))
        if envelope["status"] != "ok":
            reason = envelope["refusal"]
            if optional_interval and reason["code"] in {
                "INSUFFICIENT_DATA", "DEGENERATE_DATA", "RUNTIME_UNAVAILABLE", "LIMIT_EXCEEDED", "INTERVAL_UNDEFINED"
            }:
                return None
            raise Refusal(f"{method} [{reason['code']}]: {reason['message']}")
        return envelope["value"]

    def number(self, name: str) -> str:
        if name not in self.columns:
            raise Refusal(f"There is no column {name!r}.")
        if self.columns[name]["type"] not in ("number", "integer"):
            raise Refusal(f"{name} is not a number.")
        return name

    def category(self, name: str, most: int = 50) -> str:
        if name not in self.columns:
            raise Refusal(f"There is no column {name!r}.")
        if self.columns[name]["type"] not in ("category", "boolean", "integer"):
            raise Refusal(f"{name} is not a category.")
        if self.frame[name].drop_nulls().n_unique() > most:
            raise Refusal(f"{name} has more than {most} different values.")
        return name

    def person(self) -> str:
        if not self.subject:
            raise Refusal("Say which column holds the subject first. Rows of one person are not independent, so the method must know them.")
        return self.subject

    def complete(self, *names: str) -> tuple[pl.DataFrame, int]:
        used = self.frame.select(*dict.fromkeys(names)).drop_nulls()
        if not len(used):
            raise Refusal("No row has a value in every column that is needed.")
        return used, len(self.frame) - len(used)

    def label(self, name: str) -> str:
        unit = self.columns[name]["unit"]
        return f"{name} ({unit})" if unit else name


def table(title: str, head: list[str], rows: list[list]) -> dict:
    return dict(title=title, head=head, rows=rows)


def holm(s: Sheet, p: list[float]) -> list[float]:
    return s.statistic("multiplicity.holm", ["1"], p_values=list(map(float, p)),
                       family=[f"comparison-{i + 1}" for i in range(len(p))])


def _mean_ci(s: Sheet, x: np.ndarray, unit: str) -> tuple[float | None, float | None]:
    # Optional uncertainty. Keep descriptive estimates and the provider's reason for missing bounds.
    fit = s.statistic("descriptive.mean_interval", [unit], policy="student-t/v1",
                      values=x.tolist(), optional_interval=True)
    return tuple(fit["interval"]) if fit else (None, None)


def _fmt(x: float) -> str:
    return f"{x:.3g}" if abs(x) < 1000 else f"{x:,.0f}"


def _effect(s: "Sheet", outcome: str, row: list, log: bool = False) -> str:
    """The first effect of a model as a sentence. The wording is association: the design decides whether more may be said."""
    name, est, low, high = row[:4]
    unit, sure = s.columns[outcome]["unit"] or "", low > 0 or high < 0
    size, span = f"{_fmt(abs(est))}{' ' + unit if unit else ''}", f"95% interval {_fmt(low)} to {_fmt(high)}"
    if log:
        return f"{name.replace(', exponent', '')} and {outcome}: the {'exponent' if 'exponent' in name else 'difference'} is {_fmt(est)}{'%' if '%' in name else ''}, {span}."
    if ": " in name:
        level, base = name.split(": ", 1)[1].rsplit(" against ", 1)
        lead = f"In {level}, {outcome} is {size} {'higher' if est > 0 else 'lower'} than in {base}"
    else:
        term, per = name.rsplit(", per ", 1)
        lead = f"With each extra {'unit' if per == 'unit' else '1 ' + per} of {term}, {outcome} is {size} {'higher' if est > 0 else 'lower'}"
    return f"{lead}, {span}." if sure else f"No clear link. {lead}, but the {span} includes zero."


def _line(s: "Sheet", used: pl.DataFrame, term: str, level: float, slope: float, log: bool = False) -> list[list[float]] | None:
    """The model along its first number term: other numbers at their average, categories at their first value."""
    if s.columns[term]["type"] not in ("number", "integer"):
        return None
    x = used[term].to_numpy().astype(float)
    at = np.linspace(x.min(), x.max(), 25)
    y = level * (at / np.exp(np.log(x).mean())) ** slope if log else level + slope * (at - x.mean())
    return np.column_stack([at, y]).tolist()


def _normal_p(x: np.ndarray) -> float | None:
    return float(stats.shapiro(x).pvalue) if 3 <= len(x) <= 5000 and np.ptp(x) > 0 else None


def _done(reading: str, tables: list[dict], left_out: int, cautions: list[str], checks: list[dict] = (), figure: dict | None = None, **more) -> dict:
    return dict(reading=reading, tables=tables, left_out=left_out, checks=list(checks), cautions=cautions, figure=figure, **more)


# methods ---------------------------------------------------------------------------------------------

def describe(s: Sheet, r: Describe, **_) -> dict:
    by, rows, cautions = r.by and s.category(r.by), [], []
    repeated_people = missing_subject = False
    levels = s.frame[by].drop_nulls().unique().sort().to_list() if by else [None]
    for c in r.columns:
        s.number(c)
        for level in levels:
            part = s.frame if level is None else s.frame.filter(pl.col(by) == level)
            x = part[c].drop_nulls().cast(pl.Float64)
            persons, low, high = None, None, None
            if s.subject:
                identified = part.select(pl.col(s.subject).alias("subject"), pl.col(c).alias("value")).drop_nulls()
                persons = identified.group_by("subject").agg(pl.col("value").mean()).sort("subject")["value"].to_numpy()
                missing_subject |= len(identified) < len(x)
                repeated_people |= len(persons) < len(identified)
            stats_row = [None] * 7
            if len(x):
                unit = s.columns[c]["unit"] or "unspecified"
                if len(x) <= STATS_SAMPLE_LIMIT:
                    summary = s.statistic("descriptive.sample", [unit], values=x.to_list())
                    stats_row = [summary["mean"], summary["sd"], summary["median"], *summary["quartiles"],
                                 summary["minimum"], summary["maximum"]]
                else:
                    s.providers.append(dict(provider="polars", version=pl.__version__, inputs=len(x),
                                            reference=dict(method="describe.large", policy="linear-type7/sample-sd/v1", units=[unit])))
                    stats_row = [x.mean(), x.std(), x.median(), x.quantile(.25, "linear"), x.quantile(.75, "linear"), x.min(), x.max()]
                s.providers[-1].update(column=c, group=str(level) if by else None)
                if persons is not None:
                    low, high = _mean_ci(s, persons, unit)
                    s.providers[-1].update(column=c, group=str(level) if by else None)
                    if low is None:
                        reason = s.providers[-1]["envelope"]["refusal"]
                        cautions.append(f"{c}: {reason['message']}")
            rows.append([s.label(c), *([str(level)] if by else []), len(x), part[c].null_count(),
                         len(persons) if persons is not None else None, *stats_row, low, high])
    if repeated_people:
        cautions.append("Some persons have several rows. Mean and SD use every row; the interval uses one mean per person.")
    if missing_subject:
        cautions.append("Rows with an unknown subject contribute to the row summaries. The interval uses only identified persons.")
    if not s.subject:
        cautions.append("No subject column is set, so no interval is given: it is unknown which rows are independent.")
    head = ["Measurement", *([by] if by else []), "Rows", "Missing", "Persons", "Mean", "SD", "Median", "Quarter 1", "Quarter 3", "Lowest", "Highest", "Mean of persons, low 95%", "high 95%"]
    return _done(f"{len(r.columns)} measurement{'s' if len(r.columns) > 1 else ''} described" + (f" for {len(levels)} groups of {by}." if by else "."), [table("Description", head, rows)], 0, cautions)


def count(s: Sheet, r: Count, **_) -> dict:
    a = s.category(r.column)
    if not r.by:
        used, lost = s.complete(a)
        c = used[a].value_counts(sort=True)
        return _done(f"{len(c)} different values of {a}.", [table(a, [a, "Rows", "Share %"], [[str(v), n, 100 * n / len(used)] for v, n in c.iter_rows()])], lost, [])
    b = s.category(r.by, 20)
    used, lost = s.complete(a, b, *([s.subject] if s.subject else []))
    A, B = used[a].unique().sort().to_list(), used[b].unique().sort().to_list()
    seen = np.array([[used.filter((pl.col(a) == x) & (pl.col(b) == y)).height for y in B] for x in A])
    rows = [[str(x), *map(int, seen[i])] for i, x in enumerate(A)]
    if s.subject and used[s.subject].n_unique() < len(used):
        return _done(f"{len(used)} rows counted.", [table(f"{a} by {b}", [a, *map(str, B)], rows)], lost, ["Persons appear more than once, so the usual test of independence would be wrong and is not given."])
    if min(seen.shape) < 2:
        raise Refusal(f"{a} and {b} both need at least two values.")
    chi, p, df, expected = stats.chi2_contingency(seen, correction=False)
    how, cautions = "Pearson chi-square", [NOT_CAUSAL]
    if expected.min() < 5:
        if seen.shape == (2, 2):
            p, how = stats.fisher_exact(seen).pvalue, "Fisher exact"
        else:
            cautions.insert(0, f"Some expected counts are below 5 (lowest {expected.min():.1f}), so the p value is rough.")
    v = float(np.sqrt(chi / (seen.sum() * (min(seen.shape) - 1))))
    return _done(f"{a} and {b} {'go together' if p < .05 else 'show no clear link'} (Cramér V {v:.2f}, p {p:.3g}).",
                 [table(f"{a} by {b}", [a, *map(str, B)], rows), table("Test", ["Method", "Chi-square", "df", "p", "Cramér V"], [[how, float(chi), int(df), float(p), v]])], lost, cautions)


def relate(s: Sheet, r: Relate, **_) -> dict:
    names = [s.number(c) for c in dict.fromkeys(r.columns)]
    if len(names) < 2:
        raise Refusal("Choose two different columns.")
    repeated = bool(s.subject) and s.frame[s.subject].drop_nulls().is_duplicated().any()
    if repeated and r.ranks:
        raise Refusal("Rank correlation needs one row per person. Summarise the rows first, or use the usual correlation, which works within persons.")
    rows, cautions, lost = [], [], 0
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            used, missing = s.complete(a, b, *([s.subject] if s.subject else []))
            lost = max(lost, missing)
            if repeated:        # correlation left after removing each person's own mean (Bakdash and Marusich 2017)
                used = used.filter(pl.len().over(s.subject) > 1)
                m = used[s.subject].n_unique() if len(used) else 0
                x, y = (used.select(pl.col(c).cast(pl.Float64) - pl.col(c).mean().over(s.subject)).to_series().to_numpy() if len(used) else np.zeros(0) for c in (a, b))
                df = len(x) - m - 1
            else:
                x, y = used[a].to_numpy().astype(float), used[b].to_numpy().astype(float)
                df = len(x) - 2
            if df < 3 or not (x @ x > 0 and y @ y > 0 and np.ptp(x) > 0 and np.ptp(y) > 0):
                raise Refusal(f"There is too little to relate {a} and {b}: {len(x)} usable rows.")
            if repeated:
                # The independent-pairs Fisher contract does not cover subject-centred residuals.
                c = float(np.clip(np.corrcoef(x, y)[0, 1], -1, 1))
                half = stats.norm.ppf(.975) / np.sqrt(df - 1)
                z = np.arctanh(c) if abs(c) < 1 else None
                bounds = (float(np.tanh(z - half)), float(np.tanh(z + half))) if z is not None else None
            else:
                units = [s.columns[name]["unit"] or "unspecified" for name in (a, b)]
                fit = s.statistic("association.pearson_spearman", units, first=x.tolist(), second=y.tolist())
                s.providers[-1].update(columns=[a, b])
                kind = "spearman" if r.ranks else "pearson"
                c = fit[kind]
                bounds = None
                if s.subject:
                    bounds = s.statistic(f"association.{kind}_interval", ["1"], coefficient=c, n=len(x),
                                         policy="spearman-workoutpal/v1" if r.ranks else "pearson-fisher/v1",
                                         optional_interval=True)
                    s.providers[-1].update(columns=[a, b])
                    if bounds is None:
                        cautions.append(f"{a} and {b}: " + s.providers[-1]["envelope"]["refusal"]["message"])
            p = float(2 * stats.t.sf(abs(c) * np.sqrt(df / max(1e-300, 1 - c * c)), df)) if s.subject else None
            rows.append([a, b, len(x), c, *(bounds or (None, None)), p])
    adjusted = holm(s, [row[-1] for row in rows]) if s.subject else [None] * len(rows)
    rows = [row + [q] for row, q in zip(rows, adjusted)]
    best = max(rows, key=lambda x: abs(x[3]))
    if s.subject and len(rows) > 1:
        cautions.append(f"{len(rows)} pairs were tested. Read the adjusted p values (Holm).")
    if not s.subject:
        cautions.append("No subject column is set. Independence is unknown, so intervals and p values are withheld.")
    kind = "within persons" if repeated else "rank" if r.ranks else "Pearson"
    span = f", {best[4]:.2f} to {best[5]:.2f}" if best[4] is not None else ""
    return _done(f"The strongest link is between {best[0]} and {best[1]}: r {best[3]:.2f}{span}.", [table(f"Correlations, {kind}", ["A", "B", "Rows", "r", "Low 95%", "High 95%", "p", "p, adjusted"], rows)], lost, [*cautions, NOT_CAUSAL],
                 figure=dict(kind="points", x=names[0], y=names[1], subject=s.subject))


def _matters(low: float, high: float, smallest: float | None) -> str | None:
    if not smallest:
        return None
    return "larger than matters" if low > smallest or high < -smallest else "too small to matter" if low > -smallest and high < smallest else "cannot tell"


def compare(s: Sheet, r: Compare, **_) -> dict:
    y, by, who = s.number(r.outcome), s.category(r.by, 12), s.person()
    if by == who:
        raise Refusal("Compare groups or conditions, not persons.")
    used, lost = s.complete(y, by, who)
    cells = used.group_by(who, by).agg(pl.col(y).cast(pl.Float64).mean()).sort(who, by)
    units = [s.columns[y]["unit"] or "unspecified"]
    levels, persons = cells[by].unique().sort().to_list(), cells[who].n_unique()
    if len(levels) < 2:
        raise Refusal(f"{by} has only one value with data.")
    per = cells.group_by(who).len()["len"]
    cautions = [f"{len(used) - len(cells)} extra rows were averaged, so that each person counts once in each {by}."] if len(cells) < len(used) else []
    outcome, d = s.label(y), "difference"
    if per.max() == 1:
        groups = [cells.filter(pl.col(by) == v)[y].to_numpy() for v in levels]
        if min(map(len, groups)) < 3:
            raise Refusal(f"Every {by} needs at least 3 persons; {str(levels[int(np.argmin([len(g) for g in groups]))])!r} has {min(map(len, groups))}.")
        if min(g.var() for g in groups) <= 0:
            raise Refusal("One group has no spread at all, so the comparison cannot be made.")
        # Fixed-width labels preserve the sheet's numeric order under the provider's lexical sort.
        labels = {v: f"group-{i:02d}" for i, v in enumerate(levels)}
        fit = s.statistic("contrast.independent", units, values=cells[y].to_list(),
                          groups=[labels[v] for v in cells[by]], subjects=list(map(str, cells[who])))
        s.providers[-1].update(levels=list(map(str, levels)))
        games = len(levels) > 2
        whole, rows = [], []
        if games:
            welch, rank = fit["omnibus"]["welch"], fit["omnibus"]["kruskal"]
            whole = [["Welch analysis of variance", welch["statistic"], *welch["df"], welch["p"]],
                     ["Ranks (Kruskal-Wallis)", rank["statistic"], rank["df"], None, rank["p"]]]
            cautions.append("Rank-test p values are adjusted across pairs with Holm's method.")
        display = {label: str(v) for v, label in labels.items()}
        for pair, rank_p in zip(fit["pairs"], fit["rank_holm"], strict=True):
            first, second = map(display.get, pair["groups"])
            low, high = pair["games_howell_ci" if games else "ci"]
            p = pair["games_howell_p" if games else "p"]
            rows.append([f"{second} minus {first}", *pair["n"], pair["difference"], low, high, p,
                         pair["g_pooled"], *pair["g_pooled_ci"], rank_p, _matters(low, high, r.smallest)])
        how = "Different persons in each group. Welch t test" if not games else "Different persons in each group. Games-Howell, adjusted for all pairs"
        spread = [[str(v), _normal_p(g), float(np.std(g, ddof=1))] for v, g in zip(levels, groups)]
        size, repeated = "Hedges g", False
        cautions.append(NOT_CAUSAL)
    else:
        wide = cells.pivot(by, index=who, values=y).drop_nulls().sort(who)
        if len(wide) < 3:
            raise Refusal(f"Only {len(wide)} persons were measured in every {by}. Use a mixed model, which can use incomplete persons.")
        if len(wide) < persons:
            cautions.append(f"{persons - len(wide)} of {persons} persons lack a {by} and are left out here. A mixed model would use them.")
        M = np.column_stack([wide[str(v).lower() if isinstance(v, bool) else str(v)].to_numpy() for v in levels])
        subjects = list(map(str, wide[who]))
        names = list(map(str, levels))
        for i in range(len(levels)):
            for j in range(i + 1, len(levels)):
                if np.ptp(M[:, j] - M[:, i]) == 0:
                    raise Refusal(f"Every person changed by exactly the same amount from {levels[i]} to {levels[j]}, so no test can be made.")
        whole, rows = [], []
        if len(levels) == 2:
            pair = s.statistic("contrast.paired", units, before=M[:, 0].tolist(), after=M[:, 1].tolist(),
                               subjects=subjects)
            s.providers[-1].update(levels=names)
            comparisons = [(names, pair, pair["p"], pair["signed_rank_p"])]
        else:
            fit = s.statistic("contrast.repeated", units, values=M.tolist(), subjects=subjects, conditions=names)
            gg, rank = fit["omnibus"]["gg"], fit["omnibus"]["friedman"]
            whole = [[f"Repeated-measures analysis of variance, corrected (epsilon {gg['epsilon']:.2f})",
                      gg["statistic"], *gg["df"], gg["p"]],
                     ["Ranks (Friedman)", rank["statistic"], rank["df"], None, rank["p"]]]
            comparisons = [(pair["conditions"], pair, p, rank_p) for pair, p, rank_p in
                           zip(fit["pairs"], fit["p_holm"], fit["rank_holm"], strict=True)]
            cautions.append("Both sets of pairwise p values use Holm adjustment. Intervals are pointwise.")
        for (first, second), pair, p, rank_p in comparisons:
            low, high = pair["ci"]
            rows.append([f"{second} minus {first}", pair["n"], pair["n"], pair["difference"], low, high, p,
                         pair["g_difference"], *(pair["g_difference_ci"] or [None, None]), rank_p,
                         _matters(low, high, r.smallest)])
        how = "The same persons in every condition. Paired t test"
        spread = [[f"{row[0]}", _normal_p(M[:, j] - M[:, i]), float(np.std(M[:, j] - M[:, i], ddof=1))] for row, (i, j) in zip(rows, [(i, j) for i in range(len(levels)) for j in range(i + 1, len(levels))])]
        size, repeated = "Standardised change", True
        cautions.append("Time, learning and order can also cause a change between conditions. " + NOT_CAUSAL)
    top = min(rows, key=lambda x: x[6])
    high, base = top[0].rsplit(" minus ", 1)
    reading = ("" if top[4] > 0 or top[5] < 0 else "No clear difference. ") + f"{y} is {_fmt(abs(top[3]))}{' ' + unit if (unit := s.columns[y]['unit']) else ''} {'higher' if top[3] > 0 else 'lower'} in {high} than in {base}, 95% interval {_fmt(top[4])} to {_fmt(top[5])}" + (f"; {top[11]}." if r.smallest else ".")
    if any((x[6] < .05) != (x[10] < .05) for x in rows):
        cautions.insert(0, "The rank test and the main test disagree for some pairs. Look at the points before you decide.")
    tables = [table(how, ["Pair", "Persons, first", "Persons, second", f"{outcome}, {d}", "Low 95%", "High 95%", "p", size, "low 95%", "high 95%", "p, rank test", "Against the smallest that matters"], rows)]
    if whole:
        tables.insert(0, table("Any difference at all", ["Method", "Statistic", "df 1", "df 2", "p"], whole))
    return _done(reading, tables, lost, cautions, [dict(name="Normal spread (Shapiro-Wilk p) and SD", rows=spread)], dict(kind="groups", x=by, y=y, subject=who, paired=repeated), design="same persons" if repeated else "different persons")


def design(s: Sheet, used: pl.DataFrame, terms: list[str], log: bool) -> tuple[np.ndarray, list[str], dict[str, list[int]]]:
    """Intercept, number columns centred, and one column for each level of a category after the first."""
    X, names, places = [np.ones(len(used))], ["Level at the average of all numbers"], {}
    for t in terms:
        places[t] = []
        if s.columns[t]["type"] in ("number", "integer"):
            x = used[t].to_numpy().astype(float)
            if log:
                if (x <= 0).any():
                    raise Refusal(f"{t} has values of zero or less, so its logarithm does not exist.")
                x = np.log(x)
            if np.ptp(x) == 0:
                raise Refusal(f"{t} never changes, so its effect cannot be estimated.")
            X.append(x - x.mean())
            names.append(f"{t}, exponent" if log else f"{t}, per {s.columns[t]['unit'] or 'unit'}")
            places[t].append(len(X) - 1)
        elif s.columns[t]["type"] in ("category", "boolean"):
            levels = used[s.category(t, 20)].unique().sort().to_list()
            if len(levels) < 2:
                raise Refusal(f"{t} has only one value here.")
            for v in levels[1:]:
                X.append((used[t] == v).to_numpy().astype(float))
                names.append(f"{t}: {v} against {levels[0]}")
                places[t].append(len(X) - 1)
        else:
            raise Refusal(f"{t} is a date. Derive a number such as days first.")
    return np.column_stack(X), names, places


def _terms(s: Sheet, r) -> tuple[pl.DataFrame, int]:
    s.number(r.outcome), s.person()
    if len(set(r.terms)) < len(r.terms) or r.outcome in r.terms or s.subject in r.terms:
        raise Refusal("Use each term once, and not the outcome or the subject.")
    for t in r.terms:
        if t not in s.columns:
            raise Refusal(f"There is no column {t!r}.")
    return s.complete(r.outcome, s.subject, *r.terms, *([s.time] if getattr(r, "serial", False) and s.time else []))


def _fair(s: Sheet, used: pl.DataFrame, terms: list[str]) -> list[str]:
    """Adjusting outside the range that groups share is extrapolation: refused without overlap, said when it is small."""
    said = []
    for t in [t for t in terms if s.columns[t]["type"] in ("category", "boolean")]:
        if (few := used[t].value_counts().sort("count").row(0))[1] < 3:
            raise Refusal(f"Every {t} needs at least 3 persons; {few[0]!r} has {few[1]}.")
        for c in [c for c in terms if s.columns[c]["type"] in ("number", "integer")]:
            spans = used.group_by(t).agg(pl.col(c).min().alias("a"), pl.col(c).max().alias("b"))
            shared, whole = spans["b"].min() - spans["a"].max(), spans["b"].max() - spans["a"].min()
            if shared <= 0:
                raise Refusal(f"The groups of {t} do not overlap in {c}. An adjusted comparison would rest on persons who do not exist in the data.")
            if shared < .5 * whole:
                said.append(f"The groups of {t} share only {100 * shared / whole:.0f}% of the range of {c}. The adjusted difference leans on that part.")
    return said


def _ready(s: Sheet, r, log: bool) -> tuple:
    """Rows, outcome and design of a model with one row per person, after every reason to refuse it."""
    used, lost = _terms(s, r)
    if used[s.subject].is_duplicated().any():
        raise Refusal("Some persons have several rows, so ordinary regression would be too certain. Use a mixed model, or summarise to one row per person.")
    y = used[r.outcome].to_numpy().astype(float)
    if log:
        if (y <= 0).any():
            raise Refusal(f"{r.outcome} has values of zero or less, so its logarithm does not exist.")
        y = np.log(y)
    X, names, places = design(s, used, r.terms, log)
    n, p = X.shape
    if n < 10 * (p - 1) or n < p + 8:
        raise Refusal(f"{p - 1} effects need at least {max(10 * (p - 1), p + 8)} persons; there are {n}.")
    if np.linalg.matrix_rank(X) < p:
        raise Refusal("Some terms carry the same information, so their effects cannot be told apart.")
    if np.ptp(y) == 0:
        raise Refusal("The outcome never changes.")
    return used, lost, y, X, names, places, _fair(s, used, r.terms)


def adjust(s: Sheet, r: Adjust, **_) -> dict:
    import statsmodels.api as sm
    s.category(r.by, 12)
    if s.columns[r.by]["type"] == "integer":      # groups with number names are still groups
        s.columns = s.columns | {r.by: s.columns[r.by] | dict(type="category")}
    used, lost, y, X, names, places, cautions = _ready(s, SimpleNamespace(outcome=r.outcome, terms=[r.by, *r.equal]), False)
    fit, own = sm.OLS(y, X).fit(cov_type="HC3", use_t=True), places[r.by]
    levels, (n, p) = used[r.by].unique().sort().to_list(), X.shape
    groups, t = [y[(used[r.by] == v).to_numpy()] for v in levels], stats.t.ppf(.975, n - p)
    at = np.tile(X.mean(0), (len(levels), 1))      # everybody's covariates, with each group in turn
    at[:, own] = np.vstack([np.zeros(len(own)), np.eye(len(own))])
    means, cov = at @ fit.params, at @ fit.cov_params() @ at.T
    rows = []
    for i in range(len(levels)):
        for j in range(i + 1, len(levels)):
            raw = stats.ttest_ind(groups[j], groups[i], equal_var=False)
            gap, se = float(means[j] - means[i]), float(np.sqrt(cov[i, i] + cov[j, j] - 2 * cov[i, j]))
            rows.append([f"{levels[j]} minus {levels[i]}", float(groups[j].mean() - groups[i].mean()), *map(float, raw.confidence_interval(.95)), gap, gap - t * se, gap + t * se, float(2 * stats.t.sf(abs(gap / se), n - p)), _matters(gap - t * se, gap + t * se, r.smallest)])
    if len(rows) > 1:
        for row, q in zip(rows, holm(s, [row[7] for row in rows])):
            row[7] = q
        cautions.append("p values of the pairs are adjusted (Holm); their intervals are not.")
    bends = []
    for c in [c for c in r.equal if s.columns[c]["type"] in ("number", "integer")]:
        more = np.column_stack([X, X[:, own] * X[:, places[c]]])
        if np.linalg.matrix_rank(more) == more.shape[1] < n:
            both = sm.OLS(y, more).fit(cov_type="HC3", use_t=True)
            bends.append([c, float(both.f_test(np.eye(more.shape[1])[p:]).pvalue)])
    if any(q < .05 for _, q in bends):
        cautions.insert(0, f"The difference between groups is not the same at every {min(bends, key=lambda b: b[1])[0]}, so one adjusted difference does not fit everybody.")
    top, unit = min(rows, key=lambda q: q[7]), s.columns[r.outcome]["unit"]
    high, base = top[0].rsplit(" minus ", 1)
    side = lambda v: f"{_fmt(abs(v))}{' ' + unit if unit else ''} {'higher' if v > 0 else 'lower'}"
    reading = ("" if top[5] > 0 or top[6] < 0 else "No clear difference. ") + f"With {', '.join(r.equal)} held equal, {r.outcome} is {side(top[4])} in {high} than in {base}, 95% interval {_fmt(top[5])} to {_fmt(top[6])}" + (f"; {top[8]}." if r.smallest else ".") + f" As measured it is {side(top[1])}."
    outcome = s.label(r.outcome)
    return _done(reading, [table("Differences between groups", ["Pair", f"{outcome}, as measured", "Low 95%", "High 95%", "Held equal", "low 95%", "high 95%", "p, held equal", "Against the smallest that matters"], rows),
                           table(f"Average {outcome} per group", [r.by, "Persons", "As measured", "Held equal", "Low 95%", "High 95%"], [[str(v), len(g), float(g.mean()), float(m), float(m - t * e), float(m + t * e)] for v, g, m, e in zip(levels, groups, means, np.sqrt(np.diag(cov)))])], lost,
                 [*cautions, "Only what was held equal is accounted for. The groups may differ in other ways. " + NOT_CAUSAL], [dict(name="Difference changes along (p)", rows=bends), dict(name="Normal residuals (Shapiro-Wilk p)", rows=[[_normal_p(fit.resid)]])],
                 dict(kind="groups", x=r.by, y=r.outcome, subject=s.subject, paired=False, equal={str(v): float(m) for v, m in zip(levels, means)}), persons=n, intervals="HC3, robust to uneven spread")


def place(s: Sheet, r: Place, **_) -> dict:
    s.number(r.outcome), s.person()
    if missing := [c for c in r.equal if c not in s.columns]:
        raise Refusal(f"There is no column {missing[0]!r}.")
    if not (r.within or r.equal):
        raise Refusal("Say who to compare with: persons of the same group, or persons alike in a measure such as age or body mass.")
    if r.within:
        s.category(r.within)
    whole, lost = s.complete(r.outcome, s.subject, *r.equal, *([r.within] if r.within else []))
    me = whole[s.subject].cast(pl.String) == r.subject
    if not me.any():
        raise Refusal(f"There is no complete row for {r.subject!r}.")
    where = whole.filter(me)[r.within][0] if r.within else None
    alike = Sheet(whole.filter(pl.col(r.within) == where) if r.within else whole, s.columns)
    terms = [t for t in r.equal if t != r.within]
    used = alike.frame
    if used[s.subject].is_duplicated().any():
        raise Refusal("Some persons have several rows. Summarise to one row per person first, so that everybody counts once.")
    if len(set(terms)) < len(terms) or {r.outcome, s.subject} & set(terms):
        raise Refusal("Use each measure once, and not the outcome or the subject.")
    me = used[s.subject].cast(pl.String) == r.subject
    others, mine = used.filter(~me), used.filter(me)
    for c in terms:
        if s.columns[c]["type"] in ("number", "integer"):
            if len(others) and not others[c].min() <= mine[c][0] <= others[c].max():
                raise Refusal(f"Nobody in the comparison group has a {c} like {r.subject} ({_fmt(mine[c][0])}; the others run from {_fmt(others[c].min())} to {_fmt(others[c].max())}).")
        elif mine[c][0] not in others[c]:
            raise Refusal(f"Nobody in the comparison group has {c} {mine[c][0]!r}.")
    X, _, _ = design(alike, used, terms, False)
    y, keep = used[r.outcome].to_numpy().astype(float), ~me.to_numpy()
    n, p = int(keep.sum()), X.shape[1]
    if n < max(10 * (p - 1), p + 8):
        raise Refusal(f"This comparison needs at least {max(10 * (p - 1), p + 8)} other persons; there are {n}.")
    if np.linalg.matrix_rank(X[keep]) < p:
        raise Refusal("Some measures carry the same information, or never change among the others.")
    b = np.linalg.lstsq(X[keep], y[keep], rcond=None)[0]
    e, x0 = y[keep] - X[keep] @ b, X[~keep][0]
    sd = np.sqrt(e @ e / (n - p) * (1 + x0 @ np.linalg.solve(X[keep].T @ X[keep], x0)))
    if sd <= 1e-12 * max(1., np.abs(y).max()):
        raise Refusal("The others do not differ at all once these measures are held equal.")
    expected, own, t = float(x0 @ b), float(y[~keep][0]), stats.t.ppf(.975, n - p)
    low, high, rank = expected - t * sd, expected + t * sd, float(100 * stats.t.cdf((own - expected) / sd, n - p))
    normal, unit = _normal_p(e), f" {u}" if (u := s.columns[r.outcome]["unit"]) else ""
    group = " and ".join([*([f"the same {r.within} ({where})"] if r.within else []), *([f"{', '.join(terms)} held equal"] if terms else [])])
    cautions = [f"The comparison group is the {n} other persons in this sheet. It is not a published norm.", "One measurement also scatters by chance. Compare it with the typical error of the test before you act on it. It is a description, not a verdict on the person."]
    if normal is not None and normal < .05:
        cautions.insert(0, "The others are not spread evenly around their middle, so the range and the place are rough.")
    reading = f"{r.subject} is {_fmt(abs(own - expected))}{unit} {'above' if own > expected else 'below'} what is expected with {group}. " + (f"That is {'outside' if not low <= own <= high else 'inside'} the range of 95 in 100 such persons, {_fmt(low)} to {_fmt(high)}{unit}.")
    return _done(reading, [table("Against others alike", ["Person", s.label(r.outcome), "Expected", "Low 95%", "High 95%", "Difference", "Place of 100, lowest first", "Persons compared with"], [[r.subject, own, expected, float(low), float(high), own - expected, rank, n]])], lost, cautions,
                 [dict(name="Normal spread of the others (Shapiro-Wilk p)", rows=[[normal]])], dict(kind="points" if (numeric := [c for c in terms if s.columns[c]["type"] in ("number", "integer")]) else "groups", x=(numeric or [r.within or terms[0]])[0], y=r.outcome, subject=s.subject, paired=False, person=r.subject, only=[r.within, where] if r.within else None), persons=n)


def regress(s: Sheet, r: Regress, **_) -> dict:
    import statsmodels.api as sm
    from statsmodels.stats.diagnostic import het_breuschpagan
    used, lost, y, X, names, places, fair = _ready(s, r, r.log)
    n, p = X.shape
    fit, plain = sm.OLS(y, X).fit(cov_type="HC3", use_t=True), sm.OLS(y, X).fit()
    ci, cautions = fit.conf_int(), []
    # a category in a log model is a ratio
    show = [(lambda v: 100 * (np.exp(v) - 1)) if r.log and ": " in name else (np.exp if r.log and i == 0 else float) for i, name in enumerate(names)]
    names = [f"{x}, % difference" if r.log and ": " in x else x for x in names]
    rows = [[names[i], float(show[i](fit.params[i])), *map(lambda v: float(show[i](v)), ci[i]), float(fit.pvalues[i])] for i in range(p)]
    influence = plain.get_influence()
    vif = {t: float(np.linalg.det(np.corrcoef(X[:, c].T).reshape(len(c), len(c))) * np.linalg.det(np.corrcoef(X[:, o].T).reshape(len(o), len(o))) / np.linalg.det(np.corrcoef(X[:, 1:].T).reshape(p - 1, p - 1))) if (o := [i for i in range(1, p) if i not in c]) else 1.0 for t, c in places.items()}
    cook, uneven, normal = float(influence.cooks_distance[0].max()), float(het_breuschpagan(plain.resid, X)[1]), _normal_p(plain.resid)
    curve = [[t, float(sm.OLS(y, np.column_stack([X, X[:, c[0]] ** 2])).fit(cov_type="HC3", use_t=True).pvalues[-1])] for t, c in places.items() if s.columns[t]["type"] in ("number", "integer")]
    if max(vif.values()) > 5:
        cautions.append(f"{max(vif, key=vif.get)} overlaps strongly with the other terms, so its own effect is poorly separated.")
    if cook > 1:
        cautions.append("One person changes the result a lot. Look at that point.")
    if any(q < .01 for _, q in curve):
        cautions.append(f"{min(curve, key=lambda c: c[1])[0]} does not follow a straight line here.")
    cautions += fair
    tests = [[t, float((w := fit.f_test(np.eye(p)[c])).fvalue), len(c), n - p, float(w.pvalue)] for t, c in places.items()]
    first = rows[1]
    if r.log:
        cautions.append("Exponents describe these persons. They are not a universal rule for scaling to body size.")
    return _done(f"{_effect(s, r.outcome, first, r.log)} The terms explain {100 * plain.rsquared_adj:.0f}% of the variation, adjusted.",
                 [table(f"Effects on {s.label(r.outcome)}{', power relation' if r.log else ''}", ["Effect", "Estimate", "Low 95%", "High 95%", "p"], rows), table("Each term as a whole", ["Term", "F", "df 1", "df 2", "p"], tests)], lost, [*cautions, NOT_CAUSAL],
                 [dict(name="Overlap with other terms (variance inflation)", rows=[[k, v] for k, v in vif.items()]), dict(name="Largest influence of one person (Cook)", rows=[[cook]]), dict(name="Even spread (Breusch-Pagan p)", rows=[[uneven]]),
                  dict(name="Normal residuals (Shapiro-Wilk p)", rows=[[normal]]), dict(name="Curvature p", rows=curve)], dict(kind="points", x=r.terms[0], y=r.outcome, subject=s.subject, line=_line(s, used, r.terms[0], rows[0][1], rows[1][1], r.log)), persons=n, r2=float(plain.rsquared), intervals="HC3, robust to uneven spread")


def _days(used: pl.DataFrame, time: str, kind: str) -> np.ndarray:
    t = used[time]
    return t.cast(pl.Datetime("us")).dt.epoch("us").to_numpy() / 86_400e6 if kind in ("date", "datetime") else t.to_numpy().astype(float)


def mixed(s: Sheet, r: Mixed, tick=lambda f: None) -> dict:
    used, lost = _terms(s, r)
    order = sorted(r.terms, key=lambda t: s.columns[t]["type"] not in ("number", "integer")) if r.own_slopes else r.terms
    used = used.sort(s.subject, *([s.time] if s.time and s.time in used.columns else []), maintain_order=True)
    slopes = r.own_slopes and s.columns[order[0]]["type"] in ("number", "integer") and used.group_by(s.subject).agg((pl.col(order[0]).n_unique() > 2).alias("v"))["v"].sum() >= 5
    X, names, places = design(s, used, order, False)
    kinds = used[s.subject].unique().sort().to_list()
    if r.serial and not s.time:
        raise Refusal("Say which column holds the time first.")
    y, scale = used[r.outcome].to_numpy().astype(float), X.std(0)
    scale[scale == 0] = 1
    codes = used[s.subject].replace_strict(kinds, list(range(len(kinds))), return_dtype=pl.Int64).to_numpy()
    if np.ptp(y) == 0:
        raise Refusal("The outcome never changes.")
    # fitted in standard units, so the answer does not depend on the units of the columns
    centre, spread = y.mean(), y.std()
    out, proof = methods.mixed_model((y - centre) / spread, X / scale, codes, _days(used, s.time, s.columns[s.time]["type"]) if r.serial else None, slopes, r.serial, tick=tick)
    size, shift = spread / scale, np.r_[centre, np.zeros(X.shape[1] - 1)]
    rows = [[names[i], *(float(out[k][i] * size[i] + shift[i]) for k in ("estimate", "low", "high")), float(out["df"][i]), float(out["p"][i])] for i in range(len(names))]
    cov, res, cautions = np.atleast_2d(out["group_cov"]) * spread ** 2, float(out["residual_sd"]) * spread, []
    if slopes:
        cov = cov / np.outer([1, scale[1]], [1, scale[1]])
    between, r1 = float(np.sqrt(cov[0, 0])), _serial(out["residual"], codes)
    if out["singular"]:
        cautions.append("A difference between persons was estimated as almost zero. The model may be more complex than these data can carry.")
    if r.own_slopes and not slopes:
        cautions.append("Persons have too few different values of the first number term, so own slopes were left out.")
    if not r.own_slopes and any(s.columns[t]["type"] in ("number", "integer") for t in r.terms):
        cautions.append("Own slopes are off. If persons respond differently, the intervals are too narrow: in our check with known answers only 74% of the 95% intervals were right.")
    if not r.serial and r1 is not None and r1 > .2:
        cautions.append(f"What is left over is still related from one test to the next ({r1:.2f}), so the intervals are too narrow. Turn on “tests close in time resemble each other”.")
    if len(kinds) < 10:
        cautions.append(f"Only {len(kinds)} persons. The spread between persons is uncertain.")
    normal = _normal_p(out["residual"])
    if normal is None:
        cautions.append("The normality check needs 3 to 5,000 nonconstant residuals and was not available here.")
    first = next(i for i in range(1, len(names)))
    parts = [["Spread between persons, SD", between], *([[f"Spread of own slopes for {order[0]}, SD", float(np.sqrt(cov[1, 1]))]] if slopes else []), ["Left over, SD", res], *([["Relation per day of the left over", float(out["serial_phi"])]] if r.serial else [])]
    return _done(f"{_effect(s, r.outcome, rows[first])} From {len(used)} rows of {len(kinds)} persons.",
                 [table(f"Common effects on {s.label(r.outcome)}", ["Effect", "Estimate", "Low 95%", "High 95%", "df", "p"], rows), table("Spread", ["Part", "Value"], parts)], lost, [*cautions, NOT_CAUSAL],
                 [dict(name="Normal left over (Shapiro-Wilk p)", rows=[[normal]]), dict(name="Left over, relation from one test to the next", rows=[[r1]])],
                 dict(kind="persons", x=order[0], y=r.outcome, subject=s.subject, line=_line(s, used, order[0], rows[0][1], rows[1][1])), persons=len(kinds), own_slopes=bool(slopes), worker=proof)


def _serial(e: np.ndarray, who: np.ndarray) -> float | None:
    """Correlation of neighbouring residuals, corrected for the bias from each person's own mean (about -1/tests per person)."""
    same = who[1:] == who[:-1]
    if same.sum() < 20:
        return None
    tests = len(who) / len(set(who.tolist()))
    return float((e[1:] * e[:-1])[same].mean() / (e ** 2).mean() + 1 / tests)


def reliability(s: Sheet, r: Reliability, **_) -> dict:
    y, by, who = s.number(r.outcome), s.category(r.trials, 20), s.person()
    used, lost = s.complete(y, by, who)
    if used.select(who, by).is_duplicated().any():
        raise Refusal(f"Some persons have several rows for one {by}. Reliability needs one value per person and {by}.")
    names = used[by].unique().sort().to_list()
    wide = used.with_columns(pl.col(y).cast(pl.Float64), pl.col(by).cast(pl.String)).pivot(by, index=who, values=y)
    whole = wide.drop_nulls().sort(who)
    k, n = len(names), len(whole)
    if k < 2 or n < 8:
        raise Refusal(f"Reliability needs at least 2 trials and 8 persons with every trial; there are {k} and {n}.")
    M = whole.select(pl.col([str(v).lower() if isinstance(v, bool) else str(v) for v in names])).to_numpy()
    if r.log:
        if (M <= 0).any():
            raise Refusal(f"{y} has values of zero or less, so error as a percentage does not exist.")
        M = np.log(M)
    row, col, grand = M.mean(1, keepdims=True), M.mean(0), M.mean()
    E = M - row - col + grand
    units = ["ln ratio" if r.log else s.columns[y]["unit"] or "unspecified"]
    consistency = s.statistic("reliability.icc.consistency", units, values=M.tolist(), policy="consistency")
    agreement = s.statistic("reliability.icc.agreement", units, values=M.tolist(), policy="agreement", interval=False)
    icc, agree = consistency["icc"], agreement["icc"]
    msc, mse = consistency["ms_occasion"], consistency["ms_error"]
    df, te = (n - 1) * (k - 1), consistency["sem"]
    low, high = consistency["error_interval"]
    back = (lambda v: 100 * (np.exp(v) - 1)) if r.log else float
    unit = "%" if r.log else s.columns[y]["unit"] or "same unit"
    shift = float(stats.f.sf(msc / mse, k - 1, df))
    pairs = []
    for j in range(1, k):
        x = M[:, j] - M[:, j - 1]
        a, b = _mean_ci(s, x, units[0])
        pairs.append([f"{names[j]} minus {names[j - 1]}", *map(lambda v: None if v is None else float(back(v)), (x.mean(), a, b, x.mean() - 1.96 * x.std(ddof=1), x.mean() + 1.96 * x.std(ddof=1)))])
    grows = stats.spearmanr(np.abs(E).mean(1), row[:, 0])
    cautions = [f"{len(wide) - n} persons lack a trial and are left out."] if len(wide) > n else []
    if shift < .05:
        cautions.append("The mean changes between trials (learning, fatigue or another cause). The typical error leaves that change out.")
    if not r.log and grows.pvalue < .05 and grows.statistic > 0:
        cautions.append("Error is larger in persons with higher values. Error as a percentage fits better.")
    cautions.append("The correlation depends on how different these persons are. The typical error travels better to another group.")
    mdc = float(back(1.96 * np.sqrt(2) * te))
    return _done(f"Typical error {_fmt(back(te))} {unit}. A single change of less than {_fmt(mdc)} {unit} may be noise alone.",
                 [table("Reliability", ["Measure", "Value", "Low 95%", "High 95%"], [[f"Typical error, {unit}", float(back(te)), float(back(low)), float(back(high))], [f"Smallest detectable change, 95%, {unit}", mdc, float(back(1.96 * np.sqrt(2) * low)), float(back(1.96 * np.sqrt(2) * high))],
                                                                                 ["Intraclass correlation (3,1), consistency", float(icc), *consistency["interval"]], ["Intraclass correlation (2,1), agreement", float(agree), None, None]]),
                  table(f"Change between trials, {unit}", ["Trials", "Mean change", "Low 95%", "High 95%", "Limits of agreement, low", "high"], pairs)], lost, cautions,
                 [dict(name="Trials differ in their mean, p", rows=[[shift]]), dict(name="Error grows with the value, rank correlation and p", rows=[[float(grows.statistic), float(grows.pvalue)]])], dict(kind="groups", x=by, y=y, subject=who, paired=True), persons=n)


def reduce(s: Sheet, r: Reduce, **_) -> dict:
    names, who = [s.number(c) for c in dict.fromkeys(r.columns)], s.person()
    used, lost = s.complete(who, *names)
    if used[who].is_duplicated().any():
        raise Refusal("Components need one row per person. Summarise the rows first.")
    n, p = len(used), len(names)
    if p < 3 or n < max(20, 3 * p):
        raise Refusal(f"{p} measurements need at least {max(20, 3 * p)} persons with every value; there are {n}.")
    X = used.select(names).to_numpy().astype(float)
    if (X.std(0) == 0).any():
        raise Refusal(f"{names[int(np.argmin(X.std(0)))]} never changes.")
    Z = (X - X.mean(0)) / X.std(0, ddof=1)
    u, d, v = np.linalg.svd(Z, full_matrices=False)
    size = d ** 2 / (n - 1)
    rng = np.random.default_rng(1)
    chance = np.quantile([np.linalg.svd(rng.permuted(Z, axis=0), compute_uv=False) ** 2 / (n - 1) for _ in range(300)], .95, axis=0)
    keep = int(np.argmin(size > chance)) if (size <= chance).any() else p
    v = v * np.where(np.abs(v).max(1) == v.max(1), 1, -1)[:, None]
    m = max(1, min(keep, 6))
    load = v[:m].T * np.sqrt(size[:m])
    scores = Z @ v[:2].T
    cautions = ["No component is stronger than chance. These measurements do not share a common part here."] if keep == 0 else []
    cautions += ["Components are summaries of these measurements in these persons. Their names are an interpretation."]
    return _done(f"{keep} component{'s' if keep != 1 else ''} stronger than chance; together {100 * size[:keep].sum() / p:.0f}% of the variation.",
                 [table("Components", ["Component", "Size", "Share %", "Size expected by chance, 95%", "Kept"], [[i + 1, float(size[i]), float(100 * size[i] / p), float(chance[i]), i < keep] for i in range(len(size))]),
                  table("How strongly each measurement belongs", ["Measurement", *[f"Component {i + 1}" for i in range(m)], "Explained %"], [[names[j], *map(float, load[j]), float(100 * (load[j] ** 2).sum())] for j in range(p)])], lost, cautions,
                 figure=dict(kind="map", persons=used[who].to_list()[:5000], x=scores[:5000, 0].tolist(), y=scores[:5000, 1].tolist()), persons=n, seed=1)


def trend(s: Sheet, r: Trend, tick=lambda f: None) -> dict:
    y, who = s.number(r.outcome), s.person()
    if not s.time:
        raise Refusal("Say which column holds the time first.")
    mine = s.frame.filter(pl.col(who).cast(pl.String) == r.subject)
    if not len(mine):
        raise Refusal(f"There is no subject {r.subject!r}.")
    used = mine.select(pl.col(s.time), pl.col(y).cast(pl.Float64).alias(y)).drop_nulls().group_by(s.time).agg(pl.col(y).mean()).sort(s.time)
    if not len(used):
        raise Refusal(f"{r.subject} has no {y}.")
    t = _days(used, s.time, s.columns[s.time]["type"])
    unit = "days" if s.columns[s.time]["type"] in ("date", "datetime") else s.columns[s.time]["unit"] or "time units"
    ahead = np.array(sorted(set(r.ahead)))
    values = used[y].to_numpy()
    out, proof = methods.state_space(t - t[0], values, t[-1] - t[0] + ahead, tick=tick)
    # level, before-after change with the model's own SDs; correlation between first and last is unknown, so no test is claimed
    now, sd = float(out["level_mean"][-1]), float(out["level_sd"][-1])
    points = [[str(a), float(v), float(m), float(m - 1.96 * d), float(m + 1.96 * d)] for a, v, m, d in zip(used[s.time], values, out["level_mean"], out["level_sd"])]
    latent, seen = np.atleast_2d(out["forecast_latent"]), np.atleast_2d(out["forecast_test"])
    fore = [[float(a), float(out["forecast_mean"][i]), *map(float, latent[i][[0, -1]]), *map(float, seen[i][[0, -1]])] for i, a in enumerate(ahead)]
    cautions = [] if len(used) == len(mine) else [f"{len(mine) - len(used)} rows were missing or shared a time and were averaged or left out."]
    cautions += ["Exploratory model limits. Under slow drift and heavy-tailed errors fewer than 90% of nominal 95% level intervals covered the simulated truth. Predictive calibration for this person is unknown."]
    tables = [table("Level at each test", ["Time", s.label(y), "Level", "Low 95%", "High 95%"], points)]
    if fore:
        tables.insert(0, table("Forecast", [f"After the last test, {unit}", "Expected", "Level, low 95%", "high 95%", "One new test, low 95%", "high 95%"], fore))
        if ahead[-1] > .5 * (t[-1] - t[0]):
            cautions.insert(0, "The forecast looks further ahead than half of the record. It assumes that nothing changes in how this person drifts.")
    return _done(f"{r.subject}: the level of {s.label(y)} is estimated at {_fmt(now)}, nominal 95% model interval {_fmt(now - 1.96 * sd)} to {_fmt(now + 1.96 * sd)}. One test scatters by {_fmt(float(out['test_sd']))} (SD).", tables, len(mine) - len(used), cautions,
                 [dict(name="No drift, model weight", rows=[[float(out["no_drift"])]]), dict(name="Left over, relation from one test to the next", rows=[[float(out["residual_lag1"])]])], dict(kind="level", x=s.time, y=y, subject=who), worker=proof)


EFFORT = (120, 900)       # seconds. Shorter and longer efforts bend away from the hyperbola.


def capacity(s: Sheet, r: Capacity, **_) -> dict:
    who = s.person()
    s.number(r.intensity), s.number(r.duration)
    pu, tu = s.columns[r.intensity]["unit"], s.columns[r.duration]["unit"]
    if QUANTITY.get(tu) != "time" or tu not in UNITS["time"]:
        raise Refusal(f"State the unit of {r.duration} first, such as s or min.")
    kinds = {"W": (1, "W′", "kJ", 1000, "power"), "W/kg": (1, "W′", "J/kg", 1, "power"), "m/s": (1, "D′", "m", 1, "speed"), "km/h": (1 / 3.6, "D′", "m", 1, "speed")}
    if pu not in kinds:
        raise Refusal(f"{r.intensity} must be a power in W or W/kg, or a speed in m/s or km/h. Set its unit in the sheet.")
    to_si, name, wu, size, what = kinds[pu]
    second = UNITS["time"][tu] / UNITS["time"]["s"]
    used, lost = s.complete(who, r.intensity, r.duration)
    if out := [v for v in r.at if not EFFORT[0] <= v * second <= EFFORT[1]]:
        raise Refusal(f"{_fmt(out[0])} {tu} is outside 2 to 15 minutes, where this relation does not hold.")
    inside = used.filter((pl.col(r.duration) * second).is_between(*EFFORT))
    fits, skipped = [], []
    for (p,), g in sorted(used.partition_by(who, as_dict=True).items(), key=lambda q: str(q[0])):
        g = inside.filter(pl.col(who) == p)
        t, y = g[r.duration].to_numpy().astype(float) * second, g[r.intensity].to_numpy().astype(float) * to_si
        if len(np.unique(t.round())) < 3:
            skipped.append([str(p), f"{len(np.unique(t.round()))} different efforts of 2 to 15 minutes; 3 are needed"])
        elif t.max() < 2 * t.min():
            skipped.append([str(p), "the longest effort is not twice as long as the shortest"])
        else:
            X = np.c_[1 / y, 1 / (t * y)]        # every effort scatters by the same percentage of its intensity
            b = np.linalg.lstsq(X, np.ones(len(t)), rcond=None)[0]
            line = np.polyfit(t, y * t, 1)         # the same relation as work against time
            if b[1] <= 0 or b[0] <= 0 or line[1] <= 0:
                skipped.append([str(p), "intensity does not fall with duration as it must in maximal efforts"])
            else:
                fits.append((str(p), b, np.linalg.inv(X.T @ X), 1 - X @ b, line, t))
    if not fits:
        raise Refusal(f"Nobody has usable efforts. {skipped[0][0]}: {skipped[0][1]}.")
    df = sum(len(f[3]) - 2 for f in fits)
    sd = np.sqrt(sum(f[3] @ f[3] for f in fits) / df)       # relative scatter, taken as the same for everybody: three efforts alone leave one degree of freedom
    q, rows, apart = stats.t.ppf(.975, df), [], []
    for p, b, V, _, line, t in fits:
        half = q * sd * np.sqrt(np.diag(V))
        cells = [p, len(t), *(float(v / to_si) for v in (b[0], b[0] - half[0], b[0] + half[0])), *(float(v / size) for v in (b[1], b[1] - half[1], b[1] + half[1]))]
        for v in r.at:
            x = np.array([1, 1 / (v * second)])
            m, h = x @ b, q * sd * np.sqrt(x @ V @ x)
            cells += [float(m / to_si), float((m - h) / to_si), float((m + h) / to_si)]
        rows.append(cells)
        apart.append([p, float(b[0] / to_si), float(line[0] / to_si), float(b[1] / size), float(line[1] / size)])
    head = ["Person", "Efforts", f"Critical {what} ({pu})", "Low 95%", "High 95%", f"{name} ({wu})", "low 95%", "high 95%"] + [h for v in r.at for h in (f"Best {what} for {_fmt(v)} {tu}", f"low 95%, {_fmt(v)} {tu}", f"high 95%, {_fmt(v)} {tu}")]
    tables = [table(f"Critical {what} of each person", head, rows)]
    cp, w = np.array([c[2] for c in rows]), np.array([c[5] for c in rows])
    if len(rows) > 1:
        tables.append(table("Mean of the persons", ["Measure", "Mean", "Low 95%", "High 95%", "SD between persons"], [[f"Critical {what} ({pu})", float(cp.mean()), *_mean_ci(s, cp, pu), float(cp.std(ddof=1))], [f"{name} ({wu})", float(w.mean()), *_mean_ci(s, w, wu), float(w.std(ddof=1))]]))
    tables.append(table("The same relation fitted in two ways", ["Person", f"Critical {what}, from intensity", "from work", f"{name}, from intensity", "from work "], apart))
    if skipped:
        tables.append(table("Persons left out", ["Person", "Why"], skipped))
    cautions = ["This only means something if every effort was maximal. The sheet cannot show that.", "Use it for efforts of 2 to 15 minutes. A sprint or an hour follows another curve."]
    if df < 5:
        cautions.insert(0, "Very few efforts, so the ranges are wide and rest on little.")
    if any(abs(a[2] / a[1] - 1) > .03 or abs(a[4] / a[3] - 1) > .2 for a in apart):
        cautions.insert(0, "Two ways to fit the same relation disagree for some persons (see the table). Ordinary test noise often does this in a group, so it does not show that an effort was not maximal. Repeat the efforts that stand out.")
    if any(c[6] <= 0 for c in rows):
        cautions.insert(0, f"For some persons the range of {name} includes zero, so it is not usable.")
    if dropped := len(used) - len(inside):
        cautions.append(f"{dropped} efforts shorter than 2 or longer than 15 minutes were not used.")
    if skipped:
        cautions.append(f"{len(skipped)} persons were left out; the reasons are in a table.")
    c = rows[0]
    reading = (f"{c[0]} can hold {_fmt(c[2])} {pu} as critical {what}, 95% range {_fmt(c[3])} to {_fmt(c[4])}, with {_fmt(c[5])} {wu} above it." if len(rows) == 1 else
               f"Critical {what} is {_fmt(cp.mean())} {pu} on average, from {_fmt(cp.min())} to {_fmt(cp.max())} in {len(rows)} persons. {name} is {_fmt(w.mean())} {wu} on average.")
    return _done(reading, tables, lost, cautions, [dict(name="Scatter of one effort around the relation, % of intensity", rows=[[float(100 * sd)]])], dict(kind="points", x=r.duration, y=r.intensity, subject=who), persons=len(rows))


def respond(s: Sheet, r: Respond, tick=lambda f: None) -> dict:
    from . import joint       # it builds on the Model Lab, which builds on this file
    return joint.run(s, r, tick)


RUN = dict(**extensions.METHODS, **advanced.METHODS, trace=domains.trace, visits=domains.visits, respond=respond, capacity=capacity, describe=describe, count=count, relate=relate, compare=compare, adjust=adjust, place=place, regress=regress, mixed=mixed, reliability=reliability, reduce=reduce, trend=trend)


def run(frame: pl.DataFrame, columns: dict[str, dict], request, tick=lambda f: None) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        asked = request.model_dump()
        one_protocol(frame, columns, {x for v in asked.values() for x in (v if isinstance(v, list) else [v]) if isinstance(x, str)})
        sheet = Sheet(frame, columns)
        result = RUN[request.method](sheet, request, tick=tick)
        return result | {"providers": sheet.providers} if sheet.providers else result
