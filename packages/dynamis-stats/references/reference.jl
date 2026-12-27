# 256-bit reference values for extreme and ill-conditioned inputs. Run: julia reference.jl j.tsv
# Columns: case, method id, result path, value. The Python test rebuilds each case from its name.
setprecision(256)
mean(v) = sum(v) / length(v)
sxy(u, v) = sum((u .- mean(u)) .* (v .- mean(v)))
med(v) = (s = sort(v); n = length(s); isodd(n) ? s[(n + 1) ÷ 2] : (s[n ÷ 2] + s[n ÷ 2 + 1]) / 2)
a0 = [1.0, 2.5, 4.0, 5.5, 8.0, 9.5]
b0 = [1.5, 2.0, 5.0, 5.0, 9.5, 9.0]
open(ARGS[1], "w") do io
    emit(case, id, path, v) = println(io, join((case, id, path, repr(Float64(v))), '\t'))
    for (case, k, shift) in (("ordinary", 0, 0.0), ("large", 600, 0.0), ("small", -480, 0.0), ("offset", 0, 1e9))
        # Inputs are the exact binary64 values Python sees.
        a = BigFloat.(ldexp.(a0, k) .+ shift)
        b = BigFloat.(ldexp.(b0, k) .+ shift)
        d, n = b .- a, length(a)
        emit(case, "agreement.errors", "rmse", sqrt(mean(d .^ 2)))
        emit(case, "agreement.errors", "bias", mean(d))
        emit(case, "association.pearson_spearman", "pearson", sxy(a, b) / sqrt(sxy(a, a) * sxy(b, b)))
        emit(case, "association.pearson_spearman", "slope", sxy(a, b) / sxy(a, a))
        xx, yy, xy, l = sxy(a, a), sxy(b, b), sxy(a, b), big(1.5)
        emit(case, "agreement.deming", "slope", (yy - l * xx + sqrt((yy - l * xx)^2 + 4l * xy^2)) / 2xy)
        emit(case, "trend.sen_kendall", "sen_slope", med([(b[j] - b[i]) / (a[j] - a[i]) for i in 1:n for j in i+1:n]))
        emit(case, "agreement.limits.single", "difference_sd", sqrt(sxy(d, d) / (n - 1)))
        t = BigFloat.(0:n-1)
        s = sxy(t, b) / sxy(t, t)
        emit(case, "trend.ols", "residual_sd", sqrt(sum((b .- mean(b) .- s .* (t .- mean(t))) .^ 2) / (n - 2)))
        m = hcat(a, b)
        g, r, c = mean(m), [mean(m[i, :]) for i in 1:n], [mean(m[:, j]) for j in 1:2]
        msr = 2 * sum((r .- g) .^ 2) / (n - 1)
        mse = sum((m[i, j] - r[i] - c[j] + g)^2 for i in 1:n, j in 1:2) / (n - 1)
        # Mean squares exceed binary64 at 2^600, so that case must refuse.
        case == "large" || emit(case, "reliability.icc.consistency.point", "icc", (msr - mse) / (msr + mse))
    end
    # JCGM first-order covariance with a badly scaled Jacobian.
    J, S = big.([1e160 0.0; 0.0 1e-160]), big.([1e-300 0.0; 0.0 1e300])
    V = J * S * J'
    emit("scaled", "uncertainty.linear", "0.0", V[1, 1])
    emit("scaled", "uncertainty.linear", "1.1", V[2, 2])
end
