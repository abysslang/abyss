pair u64 add64
requires eq(carry(x, y), zero)
ensures eq(lt(result, x), zero)
