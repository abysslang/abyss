#!/usr/bin/env bash
set -euo pipefail

compiler="$1"
fathom="$2"
fixtures="pods/fathom/tests"
work=$(mktemp -d "tmp/fathom-test.XXXXXX")
trap 'rm -rf -- "$work"' EXIT

FATHOM_Z3="${FATHOM_Z3:-${ABYSS_TEST_Z3:-$(command -v z3 || true)}}"
export FATHOM_Z3
if [[ -z "$FATHOM_Z3" ]]; then
    printf 'Fathom tests require Z3 (set FATHOM_Z3 or add z3 to PATH).\n' >&2
    exit 1
fi

expect_failure() {
    local fixture="$1" message="$2" model="${3:-}"
    if "$fathom" "$fixtures/$fixture.a" > "$work/result" 2>&1; then
        printf 'Expected Fathom to reject %s\n' "$fixture" >&2
        exit 1
    fi
    rg -q -F -- "$message" "$work/result" || { cat "$work/result" >&2; exit 1; }
    if [[ -n "$model" ]]; then
        rg -q -F -- 'Concrete inputs' "$work/result"
        rg -q -F -- "$model" "$work/result"
    fi
}

"$fathom" --help > "$work/help"
rg -q -F -- '--timeout-ms' "$work/help"
"$fathom" --timeout-ms 3000 "$fixtures/safe.a" | rg -F '7/7 obligations proved across 5 checked functions'
"$fathom" "$fixtures/library.a" | rg -F '5/5 obligations proved across 2 checked functions'
expect_failure zero_divisor 'integer divisor can be zero' 'arg_divisor'
expect_failure signed_overflow 'signed division can overflow' '#x80000000'
expect_failure out_of_bounds 'array index can be out of bounds (length 4)' 'arg_index'
expect_failure false_assertion 'assertion can fail' 'arg_value'
expect_failure contradiction 'the requires clauses admit no input'
expect_failure bad_annotation 'invalid annotation'
expect_failure unsupported 'While is outside the Fathom subset'
FATHOM_Z3=/dev/null/z3 expect_failure zero_divisor 'could not launch Z3'

if "$compiler" b "$fixtures/type_error.a" "$work/type-error.c" > "$work/compiler" 2>&1; then
    printf 'Expected the frontend fixture to fail compilation.\n' >&2
    exit 1
fi
expect_failure type_error 'type mismatch'
cmp "$work/compiler" "$work/result"

printf 'Fathom integration tests passed.\n'
