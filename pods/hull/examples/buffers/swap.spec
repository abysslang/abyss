buffer swap length 16
requires and(lt(x, 16), lt(y, 16))
ensures store(x, old(y)), store(y, old(x))
