# One job, one process. Reads numbers from the job folder, runs one named method, writes numbers back.
module DynamisWorkers
using LinearAlgebra, Random, Statistics
struct Refusal <: Exception
    message::String
end
refuse(words...) = throw(Refusal(string(words...)))
const JOB = Ref("")
const METHODS = Dict{String,Function}()
progress(share) = write(joinpath(JOB[], "progress.txt"), string(round(share; digits=4), "\n"))

function read_job()
    given = Dict{String,Any}()
    rows = readlines(joinpath(JOB[], "job.jsonl"))
    first(rows) == "[\"schema\",2]" || error("Unsupported job")
    for line in rows[2:end]
        x = split(replace(line[2:end-1], "\"" => ""), ',')
        if x[1] == "method"
            given["method"] = String(x[2])
        elseif x[1] == "seed"
            given["seed"] = parse(Int, x[2])
        elseif x[1] == "number"
            given[String(x[2])] = parse(Float64, x[3])
        else
            shape = parse.(Int, x[4:end])
            value = Vector{Float64}(undef, prod(shape))
            open(joinpath(JOB[], x[2] * ".arrow")) do io
                seek(io, parse(Int, x[3]))
                read!(io, value)
            end
            given[String(x[2])] = length(shape) == 2 ? reshape(value, shape...) : value
        end
    end
    given
end
function write_result(result)
    open(joinpath(JOB[], "done.jsonl"), "w") do done
        for (name, value) in pairs(result)
            array = value isa AbstractArray ? collect(Float64, value) : [Float64(value)]
            write(joinpath(JOB[], "$name.buffer"), array)
            println(done, "[\"", name, "\",", join(size(array), ","), "]")
        end
    end
end
include("state_space.jl")
include("panel.jl")
include("joint.jl")
function main(folder)
    JOB[] = folder
    given = read_job()
    haskey(METHODS, given["method"]) || error("unknown method ", given["method"])
    try
        write_result(METHODS[given["method"]](given))
    catch e
        e isa Refusal || rethrow()
        write(joinpath(folder, "refused.txt"), e.message)
    end
end

# Compile the methods once, when the package is first loaded, so that later jobs start in about a second.
if ccall(:jl_generating_output, Cint, ()) == 1
    ccall(:jl_tag_newly_inferred_enable, Cvoid, ())
    include("warm.jl")
    ccall(:jl_tag_newly_inferred_disable, Cvoid, ())
end
end
