mktempdir() do folder
    arrays(; pairs...) = join(map(collect(pairs)) do (name, value)
        write(joinpath(folder, "$name.f64"), collect(Float64, value))
        join(["array", name, size(value)...], '\t') * "\n"
    end)
    job(method, text) = (write(joinpath(folder, "job.txt"), "method\t$method\nseed\t1\n" * text); main(folder))
    t = collect(1.0:3:60)
    job("state_space", arrays(time=t, outcome=sin.(t), ahead=[61.0, 70.0]))
    job("state_space", arrays(time=t, outcome=sin.(t), ahead=[61.0, 70.0], covariates=reshape(cos.(t), :, 1), covariates_ahead=zeros(2, 1)))
end
