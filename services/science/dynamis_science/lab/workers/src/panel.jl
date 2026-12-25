# Many persons, tests at any times:  y = x'b + own level + own trend + own response + drift + e.
# Exposures fade: each term is a fading average of a person's daily exposure, measured from that person's usual exposure.
# Given the variance ratios and fading times (theta) everything is jointly normal, so shared effects, own effects and the
# test variance integrate out exactly. Only theta is sampled (adaptive Metropolis; it stops adapting before draws are kept).

struct Panel
    y::Vector{Float64}; t::Vector{Float64}; X::Matrix{Float64}; z::Vector{Float64}
    rows::Vector{UnitRange{Int}}
    et::Vector{Float64}; ex::Vector{Float64}; erows::Matrix{UnitRange{Int}}      # events of person i, term k
    usual::Matrix{Float64}; begins::Matrix{Float64}; lo::Vector{Float64}; hi::Vector{Float64}; scale::Vector{Float64}
    prior::Vector{Float64}; trend::Bool; own::Vector{Bool}; drift::Bool; span::Float64
end
const A0, B0 = 1.0, 0.1

"Fading average of daily exposure before each test, minus the usual, per unit of scale."
function fading!(f, d::Panel, i, k, tau)
    S, now, ev, last, g = 0.0, d.begins[i, k], d.erows[i, k], first(d.erows[i, k]) - 1, expm1(1 / tau)
    for (j, r) in enumerate(d.rows[i])
        t = d.t[r]
        while last < Base.last(ev) && d.et[last+1] < t
            last += 1
            S = S * exp(-(d.et[last] - now) / tau) + d.ex[last]
            now = d.et[last]
        end
        f[j] = t <= d.begins[i, k] ? 0.0 : (g * S * exp(-(t - now) / tau) + d.usual[i, k] * expm1(-(t - d.begins[i, k]) / tau)) / d.scale[k]
    end
    f
end

# A ratio may be zero, where its logarithm would wander without end. So the chain walks on u with ratio = exp(|u|) - 1.
ratio(u) = expm1(abs(u))
"Read theta: sd ratios to the test noise, then log fading times."
function unpack(d::Panel, th)
    K, j = length(d.lo), 1
    level = ratio(th[1])
    slope = d.trend ? ratio(th[j+=1]) : 0.0
    resp = Float64[d.own[k] ? ratio(th[j+=1]) : 0.0 for k in 1:K]
    walk = d.drift ? ratio(th[j+=1]) : 0.0
    level, slope, resp, walk^2 / d.span, exp.(th[j+1:j+K])
end
ratio_prior(x, s) = log1p(x) - log1p((x / s)^2)      # half-Cauchy for the ratio, on the scale of u

function block(d::Panel, i, theta)
    level, slope, resp, q, tau = theta
    r, K = d.rows[i], length(tau)
    F = Matrix{Float64}(undef, length(r), K)
    for k in 1:K
        fading!(view(F, :, k), d, i, k, tau[k])
    end
    t, z = view(d.t, r), view(d.z, r)
    V = [level^2 + slope^2 * z[a] * z[b] + q * (min(t[a], t[b]) - t[1]) + (a == b) for a in eachindex(r), b in eachindex(r)]
    for k in 1:K
        resp[k] > 0 && (V .+= resp[k]^2 .* view(F, :, k) .* view(F, :, k)')
    end
    hcat(view(d.X, r, :), F), cholesky!(Symmetric(V))
end

"Log posterior of theta and what is needed to draw the rest."
function weigh(d::Panel, th)
    theta, K = unpack(d, th), length(d.lo)
    all(d.lo .<= theta[5] .<= d.hi) && all(abs.(th[1:end-K]) .< 12) || return -Inf, nothing
    p = size(d.X, 2) + K
    A, b, Q, half = diagm(1 ./ d.prior .^ 2), zeros(p), 0.0, 0.0
    for i in eachindex(d.rows)
        X, C = block(d, i, theta)
        W, u = C.L \ X, C.L \ view(d.y, d.rows[i])
        mul!(A, W', W, 1.0, 1.0)
        mul!(b, W', u, 1.0, 1.0)
        Q += dot(u, u)
        half += sum(log, diag(C.L))
    end
    S = cholesky(Symmetric(A))
    m = S \ b
    rate, n = B0 + (Q - dot(b, m)) / 2, length(d.y)
    lp = -half - logdet(S) / 2 - (A0 + n / 2) * log(rate) + ratio_prior(theta[1], 5.0)
    d.trend && (lp += ratio_prior(theta[2], 1.0))
    for k in 1:K
        d.own[k] && (lp += ratio_prior(theta[3][k], 1.0))
    end
    d.drift && (lp += ratio_prior(sqrt(theta[4] * d.span), 1.0))
    lp, (S, m, rate)
end

"Own level, trend, responses and drift at the last test, given everything else. Also the expected test noise."
function states!(out, noise, d::Panel, theta, beta, sigma, rng)
    level, slope, resp, q, tau = theta
    K, at = length(tau), 0
    for i in eachindex(d.rows)
        r = d.rows[i]
        X, C = block(d, i, theta)
        t, z, F = view(d.t, r), view(d.z, r), view(X, :, size(d.X, 2)+1:size(X, 2))
        G = diagm(vcat(level^2, slope^2, resp .^ 2, q * (t[end] - t[1])))
        cross = vcat(fill(level^2, 1, length(r)), slope^2 .* z', resp .^ 2 .* F', q .* (t' .- t[1]))
        e = C \ (view(d.y, r) .- X * beta)
        noise[r] .+= e
        P = Symmetric(G - cross * (C \ cross'))
        vals, vecs = eigen(P)
        out[at+1:at+K+3] = cross * e + sigma * vecs * (sqrt.(max.(vals, 0)) .* randn(rng, K + 3))
        at += K + 3
    end
end

function chain(d::Panel, start, warm, keep, thin, rng, tell)
    D, th = length(start), copy(start)
    lp, parts = weigh(d, th)
    L, scale, sofar, mu, cov = Matrix(0.3I, D, D), 2.4 / sqrt(D), 0, copy(th), Matrix(0.09I, D, D)
    kept, lps, all_parts = zeros(keep, D), zeros(keep), Vector{Any}(undef, keep)
    for s in 1:warm+keep*thin
        next = th + scale * (L * randn(rng, D))
        lq, more = weigh(d, next)
        ok = log(rand(rng)) < lq - lp
        ok && ((th, lp, parts) = (next, lq, more))
        if s <= warm
            sofar += 1
            w = 1 / (sofar + 10)
            step = th - mu
            mu += w * step
            cov += w * (step * step' - cov)
            scale *= exp((ok - 0.25) / sqrt(sofar))
            s % 50 == 0 && (L = cholesky(Symmetric(cov + 1e-6I)).L)
        elseif (s - warm) % thin == 0
            j = (s - warm) ÷ thin
            kept[j, :], lps[j], all_parts[j] = th, lp, parts
        end
        s % 100 == 0 && tell(s / (warm + keep * thin))
    end
    kept, lps, all_parts
end

"Split R-hat and effective size over chains (draws × chains)."
function mixing(x)
    h = size(x, 1) ÷ 2
    y = hcat(x[1:h, :], x[h+1:2h, :])
    W, B = mean(var(y; dims=1)), h * var(vec(mean(y; dims=1)))
    W > 0 || return 1.0, Float64(length(x))
    v = (h - 1) / h * W + B / h
    rho(l) = 1 - (W - mean(mean((y[1:h-l, c] .- mean(y[:, c])) .* (y[l+1:h, c] .- mean(y[:, c]))) for c in axes(y, 2))) / v
    total, l = 1.0, 1
    while l + 1 < h
        pair = rho(l) + rho(l + 1)
        pair > 0 || break
        total += 2pair
        l += 2
    end
    sqrt(v / W), min(length(y) / total, Float64(length(y)))
end

METHODS["panel"] = function (g)
    n, person = length(g["outcome"]), Int.(g["person"])
    P, K = maximum(person), length(g["fade_low"])
    rows = [findfirst(==(i), person):findlast(==(i), person) for i in 1:P]
    ep, ek = Int.(g["event_person"]), Int.(g["event_term"])
    erows = Matrix{UnitRange{Int}}(undef, P, K)
    for i in 1:P, k in 1:K
        here(j) = ep[j] == i && ek[j] == k
        a = findfirst(here, eachindex(ep))
        erows[i, k] = a === nothing ? (1:0) : a:findlast(here, eachindex(ep))
    end
    d = Panel(g["outcome"], g["time"], g["shared"], g["trend"], rows, g["event_time"], g["event_amount"], erows, g["usual"], g["begins"], g["fade_low"], g["fade_high"], g["scale"],
              g["prior"], g["own_trend"] > 0, Vector{Bool}(g["own_response"] .> 0), g["drift"] > 0, g["span"])
    sds = 1 + d.trend + sum(d.own) + d.drift
    D, chains, keep, warm, thin = sds + K, 4, Int(g["draws"]) ÷ 4, Int(g["warm"]), Int(g["thin"])
    theta, lps, parts = zeros(4keep, D), zeros(4keep), Vector{Any}(undef, 4keep)
    for c in 1:chains
        rng = Xoshiro(g["seed"] * 1000 + c)
        start = vcat(log.(1.2 .+ 1.5rand(rng, sds)), [log(d.lo[k]) + rand(rng) * log(d.hi[k] / d.lo[k]) for k in 1:K])
        at = (c-1)*keep+1:c*keep
        theta[at, :], lps[at], parts[at] = chain(d, start, warm, keep, thin, rng, s -> progress((c - 1 + s) / chains * 0.95))
    end
    p, rng = size(d.X, 2) + K, Xoshiro(g["seed"] * 1000 + 99)
    beta, sigma, own, noise = zeros(4keep, p), zeros(4keep), zeros(4keep, P * (K + 3)), zeros(n)
    for j in 1:4keep
        S, m, rate = parts[j]
        shape = A0 + n / 2
        # gamma draw for a large shape (Marsaglia and Tsang)
        a, x = shape - 1 / 3, 0.0
        while true
            u = randn(rng)
            v = (1 + u / sqrt(9a))^3
            v > 0 && log(rand(rng)) < u^2 / 2 + a - a * v + a * log(v) && (x = a * v; break)
        end
        sigma[j] = sqrt(rate / x)
        beta[j, :] = m + sigma[j] * (S.U \ randn(rng, p))
        states!(view(own, j, :), noise, d, unpack(d, theta[j, :]), beta[j, :], sigma[j], rng)
    end
    theta[:, 1:sds] = abs.(theta[:, 1:sds])
    checks = [mixing(reshape(theta[:, j], keep, chains)) for j in 1:D]
    theta[:, 1:sds] = log.(max.(expm1.(theta[:, 1:sds]), 1e-12))      # given back as log ratios
    (theta=theta, log_posterior=lps, beta=beta, sigma=sigma, own=own, noise=noise ./ 4keep, rhat=first.(checks), effective=last.(checks))
end
