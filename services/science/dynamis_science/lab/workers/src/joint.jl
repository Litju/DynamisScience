# Several outcomes in many persons:  y = x'b + (own level + own response, linked over outcomes) + drift + e, with e linked between outcomes of one day.
# A shared effect of an exposure may depend on what a person is (role, cohort, weight). Those deviations are pulled together by a spread that is estimated.
# Given the covariances, fading times, drift and spreads (one block per outcome, adaptive Metropolis) all effects are jointly normal and integrate out.
# Own effects are then drawn exactly, and the two covariances from their conjugate distribution (Huang and Wand 2013: half-t spreads, even correlations).

struct Joint
    y::Vector{Float64}; t::Vector{Float64}; o::Vector{Int}; day::Vector{Int}; X::Matrix{Float64}; M::Matrix{Float64}; pool::Vector{Int}
    rows::Vector{UnitRange{Int}}
    et::Vector{Float64}; ex::Vector{Float64}; erows::Matrix{UnitRange{Int}}
    usual::Matrix{Float64}; begins::Matrix{Float64}; lo::Vector{Float64}; hi::Vector{Float64}; scale::Vector{Float64}
    O::Int; K::Int; drift::Bool; span::Float64; priorX::Vector{Float64}; days::Int
end
mutable struct State
    tau::Matrix{Float64}; walk::Vector{Float64}; pull::Array{Float64,3}; G::Matrix{Float64}; R::Matrix{Float64}; F::Matrix{Float64}      # G: own effects, R: one day
end
Base.copy(s::State) = State(copy(s.tau), copy(s.walk), copy(s.pull), copy(s.G), copy(s.R), copy(s.F))
wide(d::Joint) = size(d.X, 2) + d.K * size(d.M, 2)

"Fading averages of the rows of one outcome."
function fade!(s::State, d::Joint, o)
    for k in 1:d.K, i in eachindex(d.rows)
        tau, ev = s.tau[o, k], d.erows[i, k]
        S, now, last, g, b = 0.0, d.begins[i, k], first(ev) - 1, expm1(1 / tau), d.begins[i, k]
        for r in d.rows[i]
            d.o[r] == o || continue
            t = d.t[r]
            while last < Base.last(ev) && d.et[last+1] < t
                last += 1
                S = S * exp(-(d.et[last] - now) / tau) + d.ex[last]
                now = d.et[last]
            end
            s.F[r, k] = t <= b ? 0.0 : (g * S * exp(-(t - now) / tau) + d.usual[i, k] * expm1(-(t - b) / tau)) / d.scale[k]
        end
    end
end
# Rows of one person are sorted by outcome, then time. Column c of the design of outcome o sits at (o - 1) * wide + c.
"Covariance of the tests of one person; only the lower half is filled, which is all a Cholesky factor needs."
function covariance(d::Joint, s::State, r)
    n, w, K, G, F = length(r), 1 + d.K, d.K, s.G, s.F
    V = Matrix{Float64}(undef, n, n)
    start = fill(Inf, d.O)
    @inbounds for j in r
        start[d.o[j]] = min(start[d.o[j]], d.t[j])
    end
    @inbounds for b in 1:n
        j = r[b]
        oj, tj, dj, B = d.o[j], d.t[j], d.day[j], (d.o[j] - 1) * w
        for a in b:n
            i = r[a]
            oi, A = d.o[i], (d.o[i] - 1) * w
            v = 0.0
            for q in 0:K
                part = G[A+1, B+q+1]
                for p in 1:K
                    part += F[i, p] * G[A+p+1, B+q+1]
                end
                v += q == 0 ? part : part * F[j, q]
            end
            oi == oj && d.drift && (v += s.walk[oi]^2 / d.span * (min(d.t[i], tj) - start[oi]))
            d.day[i] == dj && (v += s.R[oi, oj])
            V[a, b] = v
        end
    end
    V
end
function regressors(d::Joint, s::State, r)
    p, p0, m = wide(d), size(d.X, 2), size(d.M, 2)
    W = zeros(length(r), d.O * p)
    @inbounds for (a, i) in enumerate(r)
        at = (d.o[i] - 1) * p
        for c in 1:p0
            W[a, at+c] = d.X[i, c]
        end
        for k in 1:d.K, c in 1:m
            W[a, at+p0+(k-1)*m+c] = s.F[i, k] * d.M[i, c]
        end
    end
    W
end
function precision(d::Joint, s::State)
    p, p0, m = wide(d), size(d.X, 2), size(d.M, 2)
    v = zeros(d.O * p)
    for o in 1:d.O
        v[(o-1)*p+1:(o-1)*p+p0] = 1 ./ d.priorX .^ 2
        for k in 1:d.K, c in 1:m
            v[(o-1)*p+p0+(k-1)*m+c] = d.pool[c] == 0 ? 1 / 25 : 1 / max(s.pull[o, k, d.pool[c]], 1e-6)^2
        end
    end
    v
end
"Log density of a covariance with half-t spreads of scale A and 2 degrees of freedom, spreads measured on the log scale."
function spreads(S, A)
    p, C = size(S, 1), cholesky(Symmetric(S); check=false)
    issuccess(C) || return -Inf
    I = inv(C)
    -(2 + 2p) / 2 * logdet(C) - (2 + p) / 2 * sum(log(2 * I[k, k] + 1 / A[k]^2) for k in 1:p) + (p + 1) / 2 * sum(log(S[k, k]) for k in 1:p)
end
own_scale(d::Joint) = repeat(vcat(5.0, ones(d.K)), d.O)

function judge(d::Joint, s::State)
    prior = spreads(s.G, own_scale(d)) + spreads(s.R, ones(d.O))
    isfinite(prior) || return -Inf, nothing
    all(d.lo' .<= s.tau .<= d.hi') || return -Inf, nothing
    v = precision(d, s)
    A, b, half, Q = diagm(v), zeros(length(v)), -sum(log, v) / 2, 0.0
    for r in d.rows
        V, ok = LAPACK.potrf!('L', covariance(d, s, r))
        ok == 0 || return -Inf, nothing
        W, u = regressors(d, s, r), d.y[r]
        BLAS.trsm!('L', 'L', 'N', 'N', 1.0, V, W)
        BLAS.trsv!('L', 'N', 'N', V, u)
        BLAS.syrk!('U', 'T', 1.0, W, 1.0, A)
        BLAS.gemv!('T', 1.0, W, u, 1.0, b)
        half += sum(log(V[i, i]) for i in eachindex(u))
        Q += dot(u, u)
    end
    C = cholesky(Symmetric(A); check=false)
    issuccess(C) || return -Inf, nothing
    m = C \ b
    prior += d.drift ? sum(ratio_prior(x, 1.0) for x in s.walk) : 0.0
    prior += sum(log1p(x) - x^2 / 8 for x in s.pull; init=0.0)      # half-normal, SD 2: two or three groups alone cannot hold a heavy tail back
    prior - half - logdet(C) / 2 - (Q - dot(b, m)) / 2, (C, m)
end

"The coordinates one outcome moves in: fading times, drift, spreads of the deviations, spreads of own effects, scatter."
place(d::Joint, s::State, o) = vcat(log.(s.tau[o, :]), d.drift ? [log1p(s.walk[o])] : Float64[], [log1p(s.pull[o, k, g]) for k in 1:d.K for g in axes(s.pull, 3)],
                                    [log(s.G[(o-1)*(1+d.K)+c, (o-1)*(1+d.K)+c]) / 2 for c in 1:1+d.K], log(s.R[o, o]) / 2)
function moved(d::Joint, s::State, o, x)
    s, j, w = copy(s), 0, 1 + d.K
    for k in 1:d.K
        s.tau[o, k] *= exp(x[j+=1])
    end
    lift(v, e) = ratio(log1p(v) + e)      # may cross zero and come back
    d.drift && (s.walk[o] = lift(s.walk[o], x[j+=1]))
    for k in 1:d.K, g in axes(s.pull, 3)
        s.pull[o, k, g] = lift(s.pull[o, k, g], x[j+=1])
    end
    for c in 1:w
        e, at = exp(x[j+=1]), (o - 1) * w + c
        s.G[at, :] .*= e
        s.G[:, at] .*= e
    end
    e = exp(x[j+=1])
    s.R[o, :] .*= e
    s.R[:, o] .*= e
    d.K > 0 && all(d.lo .<= s.tau[o, :] .<= d.hi) && fade!(s, d, o)
    s
end
function wishart(rng, df, S)      # S: scale matrix
    p, L = size(S, 1), cholesky(Symmetric(S)).L
    A = zeros(p, p)
    for i in 1:p
        A[i, i] = sqrt(2 * gammadraw(rng, (df - i + 1) / 2))
        for j in 1:i-1
            A[i, j] = randn(rng)
        end
    end
    B = L * A
    B * B'
end
function gammadraw(rng, shape)
    shape < 1 && return gammadraw(rng, shape + 1) * rand(rng)^(1 / shape)
    a = shape - 1 / 3
    while true
        u = randn(rng)
        v = (1 + u / sqrt(9a))^3
        v > 0 && log(rand(rng)) < u^2 / 2 + a - a * v + a * log(v) && return a * v
    end
end
"A covariance given normal rows (their cross products and number)."
function redraw(rng, S, cross, n, A)
    p, I = size(S, 1), inv(cholesky(Symmetric(S)))
    a = [((2 * I[k, k] + 1 / A[k]^2)) / gammadraw(rng, (2 + p) / 2) for k in 1:p]
    W = wishart(rng, 2 + p - 1 + n, inv(cholesky(Symmetric(cross + diagm(4 ./ a)))) |> Matrix)
    N = Matrix(inv(cholesky(Symmetric(W))))
    (N + N') / 2
end
"Own effects, drift at the last test and the scatter of every day, drawn together: draw all from the prior, then correct by what was measured."
function draw(rng, d::Joint, s::State, beta)
    w, P = d.O * (1 + d.K), length(d.rows)
    own, scatter = zeros(P, w + d.O), zeros(d.days, d.O)
    LG, LR = cholesky(Symmetric(s.G)).L, cholesky(Symmetric(s.R)).L
    e, seen = zeros(d.O, d.days), falses(d.days)
    @inbounds for (i, r) in enumerate(d.rows)
        b, g, last = LG * randn(rng, w), zeros(length(r)), zeros(d.O)
        Z = zeros(length(r), w)
        for (a, j) in enumerate(r)
            o, q = d.o[j], d.day[j]
            if !seen[q]
                seen[q] = true
                e[:, q] = LR * randn(rng, d.O)
            end
            if d.drift
                g[a] = a > 1 && d.o[r[a-1]] == o ? g[a-1] + s.walk[o] * sqrt((d.t[j] - d.t[r[a-1]]) / d.span) * randn(rng) : 0.0
                last[o] = g[a]
            end
            Z[a, (o-1)*(1+d.K)+1] = 1.0
            for k in 1:d.K
                Z[a, (o-1)*(1+d.K)+1+k] = s.F[j, k]
            end
        end
        u = d.y[r] - regressors(d, s, r) * beta - Z * b - g
        for (a, j) in enumerate(r)
            u[a] -= e[d.o[j], d.day[j]]
        end
        ldiv!(cholesky!(Symmetric(covariance(d, s, r), :L)), u)
        own[i, 1:w] = b + s.G * (Z' * u)
        own[i, w+1:end] = last
        for (a, j) in enumerate(r)
            o = d.o[j]
            d.drift && (own[i, w+o] += s.walk[o]^2 / d.span * (d.t[j] - d.t[r[findfirst(c -> d.o[c] == o, r)]]) * u[a])
        end
        for (a, j) in enumerate(r), o in 1:d.O
            scatter[d.day[j], o] += s.R[o, d.o[j]] * u[a]
        end
    end
    scatter .+= e'
    own, scatter
end

METHODS["joint"] = function (g)
    n, person, O, K = length(g["outcome"]), Int.(g["person"]), Int(g["outcomes"]), length(g["fade_low"])
    P = maximum(person)
    ep, ek = Int.(g["event_person"]), Int.(g["event_term"])
    erows = Matrix{UnitRange{Int}}(undef, P, K)
    for i in 1:P, k in 1:K
        a = searchsortedfirst(ep * (K + 1) + ek, i * (K + 1) + k)
        erows[i, k] = a:searchsortedlast(ep * (K + 1) + ek, i * (K + 1) + k)
    end
    pool = Int.(g["pool"])
    d = Joint(g["outcome"], g["time"], Int.(g["which"]), Int.(g["day"]), g["shared"], g["moderators"], pool, [searchsorted(person, i) for i in 1:P], g["event_time"], g["event_amount"], erows,
              g["usual"], g["begins"], g["fade_low"], g["fade_high"], g["scale"], O, K, g["drift"] > 0, g["span"], g["prior"], Int(maximum(g["day"])))
    if haskey(g, "check_tau")      # only the density at one point, for comparison with an independent calculation
        s = State(g["check_tau"], g["check_walk"], reshape(g["check_pull"], O, K, :), g["check_own"], g["check_scatter"], zeros(n, K))
        foreach(o -> fade!(s, d, o), 1:O)
        lp, (C, m) = judge(d, s)
        rng = Xoshiro(1)
        many = [draw(rng, d, s, m)[1] for _ in 1:4000]
        return (log_posterior=[lp], beta=reshape(m, 1, :), own=hcat([vec(x) for x in (mean(many), std(many))]...))
    end
    chains, keep, warm, thin = 4, Int(g["draws"]) ÷ 4, Int(g["warm"]), Int(g["thin"])
    w, p, pools = O * (1 + K), O * wide(d), maximum(pool; init=0)
    tau, walk, pull, G, R = zeros(4keep, O * K), zeros(4keep, O), zeros(4keep, O * K * pools), zeros(4keep, w * w), zeros(4keep, O * O)
    beta, own, lps = zeros(4keep, p), zeros(4keep, P * (w + O)), zeros(4keep)
    for c in 1:chains
        rng = Xoshiro(g["seed"] * 1000 + c)
        spread() = 0.3 + 0.7rand(rng)
        s = State([d.lo[k] * (d.hi[k] / d.lo[k])^rand(rng) for _ in 1:O, k in 1:K], d.drift ? [spread() for _ in 1:O] : zeros(O), [spread() for _ in 1:O, _ in 1:K, _ in 1:pools],
                  diagm(repeat(vcat(2.0, fill(0.5, K)), O) .* [spread() for _ in 1:w]) .^ 2, diagm([spread() for _ in 1:O]) .^ 2, zeros(n, K))
        foreach(o -> fade!(s, d, o), 1:O)
        lp, parts = judge(d, s)
        D = length(place(d, s, 1))
        L, step, cov, mu = [Matrix(0.3I, D, D) for _ in 1:O], fill(2.4 / sqrt(D), O), [Matrix(0.09I, D, D) for _ in 1:O], [place(d, s, o) for o in 1:O]
        for q in 1:warm+keep*thin
            for o in 1:O
                x = step[o] * (L[o] * randn(rng, D))
                next = moved(d, s, o, x)
                lq, more = judge(d, next)
                ok = log(rand(rng)) < lq - lp
                ok && ((s, lp, parts) = (next, lq, more))
                if q <= warm
                    a = 1 / (q + 10)
                    e = place(d, s, o) - mu[o]
                    mu[o] += a * e
                    cov[o] += a * (e * e' - cov[o])
                    step[o] *= exp((ok - 0.25) / sqrt(q))
                    q % 50 == 0 && (L[o] = cholesky(Symmetric(cov[o] + 1e-5I)).L)
                end
            end
            # the spread of own responses may be almost nothing; on the log scale that is a long way, so it also gets long steps of its own
            for o in 1:O, k in 1:K
                x = zeros(D)
                x[D-1-K+k] = 1.5randn(rng)
                next = moved(d, s, o, x)
                lq, more = judge(d, next)
                log(rand(rng)) < lq - lp && ((s, lp, parts) = (next, lq, more))
            end
            C, m = parts
            b = m + C.U \ randn(rng, p)
            e, scatter = draw(rng, d, s, b)
            if q > warm && (q - warm) % thin == 0
                j = (c - 1) * keep + (q - warm) ÷ thin
                tau[j, :], walk[j, :], pull[j, :], G[j, :], R[j, :] = vec(s.tau), s.walk, vec(s.pull), vec(s.G), vec(s.R)
                beta[j, :], own[j, :], lps[j] = b, vec(e), lp
            end
            s.G = redraw(rng, s.G, e[:, 1:w]' * e[:, 1:w], P, own_scale(d))
            s.R = redraw(rng, s.R, scatter' * scatter, d.days, ones(O))
            lp, parts = judge(d, s)
            q % 20 == 0 && progress((c - 1 + q / (warm + keep * thin)) / chains * 0.98)
        end
    end
    logs(x) = log.(max.(x, 1e-3))
    diagonal(x, k) = x[:, [(j - 1) * k + j for j in 1:k]]
    watched = hcat(logs(tau), beta, logs(diagonal(G, w)) ./ 2, logs(diagonal(R, O)) ./ 2)
    checks = [mixing(reshape(watched[:, j], keep, chains)) for j in axes(watched, 2)]
    (tau=tau, walk=walk, pull=pull, own_cov=G, scatter_cov=R, beta=beta, own=own, log_posterior=lps, rhat=first.(checks), effective=last.(checks))
end
