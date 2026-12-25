#!/usr/bin/env bash
set -euo pipefail

compiler="$1"
work="$2"
mkdir -p "$work"
source "$(dirname "${BASH_SOURCE[0]}")/test_backends.sh"

"$compiler" --help > "$work/help"
grep -Fq 'Usage: abyssc [COMMAND] [OPTIONS] [SOURCE]' "$work/help"
grep -Fxq 'Commands:' "$work/help"
grep -Eq '^  build, b +Compile source to C99 or an ELF object$' "$work/help"
grep -Eq '^  run, r +Run an Abyss program on the host$' "$work/help"
grep -Eq '^  --verbose +Emit compact verbose diagnostics$' "$work/help"
grep -Eq '^  --help, -h +Show this help$' "$work/help"
if grep -Fq $'\033' "$work/help"; then
    exit 1
fi
"$compiler" r -h > "$work/run-help"
grep -Fq 'Usage: abyssc run [OPTIONS] [SOURCE] [-- ARGS...]' "$work/run-help"
"$compiler" b --help > "$work/build-help"
grep -Fq '[SOURCE] [OUTPUT]' "$work/build-help"
"$compiler" --version > "$work/version"
grep -Fxq 'abyssc target-aware' "$work/version"

cat > "$work/source with spaces.a" <<'EOF'
Env :: @import("std/env").Env
main :: fn() {
    print(Env.args_len())
    print(Str.of(Env.arg(1)))
    print(Str.of(Env.arg(2)))
}
EOF
source_file="$work/source with spaces.a"
printf '%s\n' '3' '--help' '' > "$work/expected"
"$compiler" --interp r "$source_file" -- --help "" > "$work/interp"
diff -u "$work/expected" "$work/interp"
if [[ "$ABYSS_TEST_JIT" == true ]]; then
    jit_run "$compiler" "$source_file" -- --help "" > "$work/jit"
    diff -u "$work/expected" "$work/jit"
fi
ABYSS_SRC="$source_file" ABYSS_OUT="$work/env.c" "$compiler"
"$compiler" build --target=linux -I. --map=unused=path "$source_file" "$work/build.c"
test -s "$work/env.c"
test -s "$work/build.c"

reject() {
    local expected="$1" status=0
    shift
    "$compiler" "$@" > "$work/rejected.stdout" 2> "$work/rejected.stderr" || status=$?
    [[ "$status" == 1 ]]
    grep -Fq -- "$expected" "$work/rejected.stderr"
}

reject 'unknown option: --typo' b --typo
reject 'unknown option: --incremental' b --incremental
reject 'unknown option: --dump-air' --dump-air
reject 'unknown option: --guest' r "$source_file" --guest
reject 'unexpected argument: extra' b "$source_file" "$work/no.c" extra
reject 'missing value for --target' b --target
reject 'missing value for -I' b -I --library
reject 'invalid value for --map (expected PREFIX=PATH)' --map=missing
reject 'invalid value for -O (expected 0..3)' -O9
reject 'invalid value for --profile' b --profile=wat

mkdir -p "$work/real/sub"
ln -sfn "$work/real" "$work/link"
cat > "$work/real/types.a" <<'EOF'
Marker :: struct {
    v i32
}
EOF
cat > "$work/real/via_link.a" <<EOF
t :: @import("$work/link/types")
make :: fn(x i32) t.Marker { .{ v: x } }
EOF
cat > "$work/real/via_parent.a" <<EOF
t :: @import("$work/real/sub/../types")
read :: fn(m t.Marker) i32 { m.v }
EOF
cat > "$work/symlink_main.a" <<EOF
t :: @import("$work/real/types")
a :: @import("$work/real/via_link")
b :: @import("$work/real/via_parent")
main :: fn() {
    m: t.Marker = a.make(42)
    print(b.read(m))
}
EOF
"$compiler" r "$work/symlink_main.a" > "$work/symlink.out"
printf '42\n' | diff -u - "$work/symlink.out"
"$compiler" b "$work/symlink_main.a" "$work/symlink_main.c"
test -s "$work/symlink_main.c"
