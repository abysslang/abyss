buffer copy_byte length 16
requires and(lt(x, 16), lt(y, 16))
ensures store(x, old(y))
