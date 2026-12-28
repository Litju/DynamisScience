# Independently enumerate ordered signals, using exact rational arithmetic.
for n in 1:6
    total = 0//1
    for history in Iterators.product(ntuple(_ -> (false,true), n)...)
        m0, m1 = 2//5, 3//5
        for bit in history
            m0 *= bit ? 1//5 : 4//5
            m1 *= bit ? 4//5 : 1//5
        end
        total += 10*max(m0,m1)
    end
    println(Float64(total-6))
end
