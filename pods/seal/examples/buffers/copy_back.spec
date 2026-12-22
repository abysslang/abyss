buffer copy_back length 16
requires and(lt(x, 16), lt(y, 16))
ensures store(x, old(y))
