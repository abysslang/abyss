/^[[:space:]]*[[:alnum:]_]+[[:space:]]*::[[:space:]]*fn\(/ && match($0, /[[:upper:]][[:alnum:]_]*: type/) {
    capture = substr($0, RSTART, RLENGTH - 6)
    sub(/: type/, "")
    if (sub(/fn\(\)/, "fn(" capture " type)")) {
        print
        next
    }
    sub(/fn\(/, "fn(" capture " type, ")
}
{ print }
