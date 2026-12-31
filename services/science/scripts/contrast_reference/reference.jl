x = [0.7,-1.6,-0.2,-1.2,-0.1,3.4,3.7,0.8,0.0,2.0]
y = [1.9,0.8,1.1,0.1,-0.1,4.4,5.5,1.6,4.6,3.4]
avg(x) = sum(x)/length(x)
variance(x) = sum((v-avg(x))^2 for v in x)/(length(x)-1)
d = y .- x
a,b = variance(x)/length(x),variance(y)/length(y)
println(avg(d))
println((1-3/(4*length(d)-5))*avg(d)/sqrt(variance(d)))
println((a+b)^2/(a^2/(length(x)-1)+b^2/(length(y)-1)))
