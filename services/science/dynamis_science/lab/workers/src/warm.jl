mktempdir() do folder
    arrays(; pairs...) = join(map(collect(pairs)) do (name, value)
        write(joinpath(folder, "$name.arrow"), collect(Float64, value))
        join(["array", name, 0, size(value)...], '\t') * "\n"
    end)
    function job(method, text)
        open(joinpath(folder, "job.jsonl"), "w") do io
            println(io, "[\"schema\",2]\n[\"method\",\"$method\"]\n[\"seed\",1]")
            for row in split(chomp(text), '\n')
                tag, name, values... = split(row, '\t')
                println(io, "[\"", tag, "\",\"", name, "\",", join(values, ","), "]")
            end
        end
        main(folder)
    end
    t = collect(1.0:3:60)
    job("state_space", arrays(time=t, outcome=sin.(t), ahead=[61.0, 70.0]))
    job("state_space", arrays(time=t, outcome=sin.(t), ahead=[61.0, 70.0], covariates=reshape(cos.(t), :, 1), covariates_ahead=zeros(2, 1)))
    who, u = repeat(1.0:3, inner=8), repeat(collect(1.0:7:56), 3)
    numbers = "number\tdraws\t40\nnumber\twarm\t100\nnumber\tthin\t1\nnumber\tspan\t50\nnumber\town_trend\t1\nnumber\tdrift\t1\n"
    job("panel", numbers * arrays(outcome=sin.(u .+ who), time=u, person=who, shared=hcat(ones(24), u ./ 50), trend=u ./ 50, event_person=who, event_term=ones(24), event_time=u .- 0.5,
        event_amount=abs.(cos.(u)), usual=ones(3, 1), begins=zeros(3, 1), fade_low=[5.0], fade_high=[40.0], scale=[1.0], own_response=[1.0], prior=[1000.0, 5.0, 5.0]))
    job("joint", replace(numbers, "own_trend" => "outcomes") * arrays(outcome=sin.(u .+ who), time=u, person=who, which=ones(24), day=1.0:24, shared=hcat(ones(24), u ./ 50), moderators=hcat(ones(24), who .< 2, who .>= 2), pool=[0.0, 1.0, 1.0],
        event_person=who, event_term=ones(24), event_time=u .- 0.5, event_amount=abs.(cos.(u)), usual=ones(3, 1), begins=zeros(3, 1), fade_low=[5.0], fade_high=[40.0], scale=[1.0], prior=[1000.0, 5.0]))
end
