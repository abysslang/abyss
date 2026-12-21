read read_next length 16
requires lt(x, 15)
ensures and(eq(offset, add(x, 1)), eq(result, byte))
