buffer choose length 16 requires and(lt(x,16),lt(y,16))
ensures store(x,23),store(y,23),when(lt(x,y),store(x,11)),when(lt(x,y),store(y,11))
