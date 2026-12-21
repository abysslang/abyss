read read_at length 16
requires lt(x, 16)
ensures and(eq(offset, x), eq(result, byte))
