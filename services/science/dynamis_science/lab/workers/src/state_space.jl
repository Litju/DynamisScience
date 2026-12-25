# Local level observed at irregular times, with optional covariates:  y = level(t) + x'b + e,  level a Brownian walk.
# Exact Kalman filter and smoother. Level and b start diffuse (large prior variance, scaled to the data).
# The one free ratio q = drift variance per time unit / test variance is integrated on a fixed grid, not plugged in,
# so intervals include not knowing it. Test variance integrates out (inverse gamma, weak).

function kalman(t, y, X, q, P0)
    p, n = 1 + size(X, 2), length(y)
    m, P = zeros(p), Matrix(P0 * I, p, p)
    ms, Ps, F, v = zeros(p, n), zeros(p, p, n), zeros(n), zeros(n)
    for i in 1:n
        i > 1 && (P[1, 1] += q * (t[i] - t[i-1]))
        h = vcat(1.0, X[i, :])
        Ph = P * h
        F[i] = dot(h, Ph) + 1
        v[i] = y[i] - dot(h, m)
        K = Ph / F[i]
        m = m + K * v[i]
        A = I - K * h'                          # Joseph form keeps P symmetric and positive
        P = A * P * A' + K * K'
        ms[:, i], Ps[:, :, i] = m, P
    end
    ms, Ps, F, v
end

METHODS["state_space"] = function (given)
    t, y, ahead = given["time"], given["outcome"], given["ahead"]
    X, Xa = get(given, "covariates", zeros(length(y), 0)), get(given, "covariates_ahead", zeros(length(ahead), 0))
    n, k = length(y), size(X, 2)
    n >= 8 + 2k || refuse("A drifting-level model needs at least ", 8 + 2k, " observations here; ", n, " given.")
    all(diff(t) .> 0) || refuse("Observation times must rise, with one value at each time.")
    (isempty(ahead) || ahead[1] >= t[end]) && all(diff(ahead) .> 0) || refuse("Forecast times must rise and not come before the last observation.")
    s = std(y)
    s > 0 || refuse("The outcome never changes, so there is nothing to model.")
    centre, scale = mean(y), vec(max.(std(X; dims=1), 0))
    all(scale .> 0) || refuse("A covariate never changes, so its effect cannot be estimated.")
    middle = vec(mean(X; dims=1))
    Z, Za, u = (X .- middle') ./ scale', (Xa .- middle') ./ scale', (y .- centre) ./ s
    rank(hcat(ones(n), Z)) == k + 1 || refuse("Two covariates carry the same information, so their effects cannot be told apart.")
    P0, a0, b0 = 1e4, 1.0, 0.1
    gap = (t[end] - t[1]) / (n - 1)
    grid = vcat(0.0, exp.(range(log(1e-4), log(30.0); length=60))) ./ gap        # from no drift to almost only drift between tests
    logp, rates, stats = zeros(length(grid)), zeros(length(grid)), Any[]
    shape = a0 + n / 2
    for (g, q) in enumerate(grid)
        ms, Ps, F, v = kalman(t, u, Z, q, P0)
        rates[g] = b0 + 0.5 * sum(v .^ 2 ./ F)
        logp[g] = -0.5 * sum(log, F) - shape * log(rates[g]) + (g == 1 ? log(0.25) : log(0.75 / 60))
        push!(stats, (ms, Ps, F, v))
        progress(0.8 * g / length(grid))
    end
    weight = exp.(logp .- maximum(logp)); weight ./= sum(weight)
    level, level2, beta, beta2 = zeros(n), zeros(n), zeros(k), zeros(k)
    fore, fore2, seen2 = zeros(length(ahead)), zeros(length(ahead)), zeros(length(ahead))
    nodes = [Float64[] for _ in ahead]; spread = [Float64[] for _ in ahead]; spread_seen = [Float64[] for _ in ahead]
    inno = zeros(n)
    for (g, q) in enumerate(grid)
        ms, Ps, F, v = stats[g]
        w, var = weight[g], rates[g] / (shape - 1)
        sm, SP = copy(ms), copy(Ps)                      # Rauch-Tung-Striebel; only the level moves
        for i in n-1:-1:1
            Pp = copy(Ps[:, :, i]); Pp[1, 1] += q * (t[i+1] - t[i])
            C = Ps[:, :, i] / Symmetric(Pp)
            sm[:, i] = ms[:, i] + C * (sm[:, i+1] - ms[:, i])
            SP[:, :, i] = Ps[:, :, i] + C * (SP[:, :, i+1] - Pp) * C'
        end
        level .+= w .* sm[1, :]; level2 .+= w .* (var .* SP[1, 1, :] .+ sm[1, :] .^ 2)
        for j in 1:k
            beta[j] += w * ms[1+j, n]; beta2[j] += w * (var * Ps[1+j, 1+j, n] + ms[1+j, n]^2)
        end
        for (a, when) in enumerate(ahead)
            h = vcat(1.0, Za[a, :]); P = copy(Ps[:, :, n]); P[1, 1] += q * (when - t[end])
            c, V = dot(h, ms[:, n]), dot(h, P * h)
            fore[a] += w * c; fore2[a] += w * (var * V + c^2); seen2[a] += w * (var * (V + 1) + c^2)
            push!(nodes[a], c); push!(spread[a], sqrt(rates[g] / shape * V)); push!(spread_seen[a], sqrt(rates[g] / shape * (V + 1)))
        end
        inno .+= w .* v ./ sqrt.(F .* var)
    end
    # exact mixture quantiles would need a t distribution function; draws use a fixed seed and are plentiful
    rng, count = Xoshiro(Int(given["seed"])), 40_000
    pick = searchsortedfirst.(Ref(cumsum(weight)), rand(rng, count) .* (1 - 1e-12))
    pick = min.(pick, length(grid))
    chi = [sum(abs2, randn(rng, 2 * round(Int, shape))) / (2 * round(Int, shape)) for _ in 1:count]
    z = randn(rng, count)
    probs, latent, seen = [0.025, 0.1, 0.5, 0.9, 0.975], zeros(length(ahead), 5), zeros(length(ahead), 5)
    for a in eachindex(ahead)
        latent[a, :] = quantile(nodes[a][pick] .+ spread[a][pick] .* z ./ sqrt.(chi), probs)
        seen[a, :] = quantile(nodes[a][pick] .+ spread_seen[a][pick] .* z ./ sqrt.(chi), probs)
    end
    later = inno[(2+k):end]
    lag1 = length(later) > 2 ? sum(later[1:end-1] .* later[2:end]) / sum(abs2, later) : 0.0
    progress(0.99)
    (level_mean=centre .+ s .* level, level_sd=s .* sqrt.(max.(level2 .- level .^ 2, 0)), effect_mean=vcat(0.0, s .* beta ./ scale), effect_sd=vcat(0.0, s .* sqrt.(max.(beta2 .- beta .^ 2, 0)) ./ scale),
     forecast_mean=centre .+ s .* fore, forecast_latent=centre .+ s .* latent, forecast_test=centre .+ s .* seen,
     test_sd=s * sqrt(sum(weight .* rates ./ (shape - 1))), drift_ratio=sum(weight .* grid), no_drift=weight[1], grid=grid, log_posterior=logp, residual=inno, residual_lag1=lag1)
end
