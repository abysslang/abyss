read read_even length 16
requires lt(x, 8)
ensures and(eq(offset, add(x, x)), eq(result, byte))
