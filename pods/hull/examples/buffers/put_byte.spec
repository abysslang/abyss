buffer put_byte length 16
requires lt(x, 16)
ensures store(x, 42)
