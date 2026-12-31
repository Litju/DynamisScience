"""Independent decimal reference for the registered synthetic random-slopes fixture only."""
from decimal import Decimal as D, localcontext
from math import factorial


def inverse(matrix):
    n = len(matrix)
    rows = [row + [D(int(i == j)) for j in range(n)] for i, row in enumerate(matrix)]
    for i in range(n):
        pivot = max(range(i, n), key=lambda j: abs(rows[j][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        scale = rows[i][i]
        rows[i] = [v/scale for v in rows[i]]
        for j in range(n):
            if i != j:
                factor = rows[j][i]
                rows[j] = [v-factor*w for v, w in zip(rows[j], rows[i], strict=True)]
    return [row[n:] for row in rows]


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def mv(matrix, vector):
    return [dot(row, vector) for row in matrix]


def survival(half_df, statistic):
    x = statistic/2
    return (-x).exp()*sum(x**j/factorial(j) for j in range(half_df))


def reference(readings):
    with localcontext() as ctx:
        ctx.prec = 60
        return _calculate(readings)


def _calculate(readings):
    z = D("1.95996398454005423552459443052055152795555007786954839847695")
    pi = D("3.14159265358979323846264338327950288419716939937510582097494")
    train = [(i, D(t)) for i in range(8) for t in (0, 2, 5, 9)]
    values = {(person, day): D(y) for person, day, y, known, noise in readings if day == known and noise == .5}
    if len(values) != 34 or len(readings) != 34:
        raise AssertionError("Expected the registered 34-row synthetic fixture.")
    residual = [values[f"P{i}", t]-100 for i, t in train]
    holdouts = [(i, D(12), values[f"P{i}", 12]) for i in (1, 8)]
    scores = [["returning" if i == 1 else "unseen", f"P{i}", t, y] for i, t, y in holdouts]
    estimates = []
    for individual in (True, False):
        def cov(a, b):
            i, t = a
            j, u = b
            value = 25+t*u/4
            if i == j:
                value += D("2.25")*(-abs(t-u)/3).exp() + (D(".25") if t == u else 0)
                if individual:
                    value += 9-D(".27")*(t+u)+D(".09")*t*u
            return value

        V = [[cov(a, b) for b in train] for a in train]
        precision = inverse(V)
        weights = mv(precision, residual)
        for row, (i, t, y) in zip(scores, holdouts, strict=True):
            cross = [cov((i, t), b) for b in train]
            mean = 100+dot(cross, weights)
            var = cov((i, t), (i, t))-dot(cross, mv(precision, cross))
            width = z*var.sqrt()
            row.extend([mean, mean-width, mean+width, -((2*pi*var).ln()+(y-mean)**2/var)/2])
        if not individual:
            continue
        for person in (None, *range(8)):
            level = [D(25)+(9-D(".27")*t if i == person else 0) for i, t in train]
            slope = [t/4+(D(".09")*t-D(".27") if i == person else 0) for i, t in train]
            prior = D(".25") if person is None else D(".34")
            var = prior-dot(slope, mv(precision, slope))
            beta = dot(slope, weights)
            estimates.append(["Population" if person is None else "Person", "" if person is None else f"P{person}",
                              100+dot(level, weights), beta, var.sqrt(), beta-z*var.sqrt(), beta+z*var.sqrt(), 1-var/prior])
        # The GLS residual projection annihilates covariance terms in the span of the design.
        X = [[D(1)]*32, [t for i, t in train]]
        rhs = mv(X, weights)
        normal = [[dot(x, mv(precision, y)) for x in X] for y in X]
        total = dot(residual, weights)
        tails = [[survival(16, total), survival(15, total-dot(rhs, mv(inverse(normal), rhs)))]]
    return estimates, scores, tails


def assess(tables, readings):
    fields = []
    for t, (expected, table) in enumerate(zip(reference(readings), tables, strict=True)):
        for i, (row, observed) in enumerate(zip(expected, table["rows"], strict=True)):
            for j, (target, actual) in enumerate(zip(row, observed, strict=True)):
                if isinstance(target, str):
                    if actual != target:
                        raise AssertionError((t, i, j, target, actual))
                    continue
                tolerance = D("1e-10") if t == 2 or (t == 0 and j >= 3) else D("1e-9")
                if t == 1 and j in (2, 3):
                    tolerance = D(0)
                delta = abs(D(actual)-target)
                fields.append(dict(position=[t, i, j], target=str(target), absolute=str(delta),
                                   limit=str(tolerance), within=delta <= tolerance))
    return fields
