read read_previous length 16
requires and(lt(zero, x), lt(x, 17))
ensures and(eq(offset, sub(x, 1)), eq(result, byte))
