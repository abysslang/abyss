#!/usr/bin/env bash
set -euo pipefail

compiler="$1"
fathom="${2:-}"
policy="${3:-required}"
fixtures="pods/fathom/tests"
mkdir -p tmp
work=$(mktemp -d "tmp/fathom-test.XXXXXX")
trap 'rm -rf -- "$work"' EXIT

if [[ -z "$fathom" ]]; then
    source scripts/build_host_tool.sh
    fathom="$work/fathom"
    build_host_tool "$compiler" pods/fathom/main.a "$fathom" -O3
fi

"$fathom" --help > "$work/help"
rg -q -F -- '--timeout-ms' "$work/help"
rg -q -F -- '--coverage' "$work/help"
rg -q -F -- '--project' "$work/help"
rg -q -F -- '--strict' "$work/help"
rg -q -F -- '--module' "$work/help"

FATHOM_Z3="${FATHOM_Z3:-${ABYSS_TEST_Z3:-$(command -v z3 || true)}}"
export FATHOM_Z3
if [[ -z "$FATHOM_Z3" ]]; then
    if [[ "$policy" == optional ]]; then
        printf '  SKIP  Fathom proofs (install z3 or set ABYSS_TEST_Z3)\n'
        exit 0
    fi
    printf 'Fathom tests require Z3 (set FATHOM_Z3 or add z3 to PATH).\n' >&2
    exit 1
fi

expect_failure() {
    local fixture="$1" message="$2" model="${3:-}"
    if "$fathom" --coverage "$fixtures/$fixture.a" > "$work/result" 2>&1; then
        printf 'Expected Fathom to reject %s\n' "$fixture" >&2
        exit 1
    fi
    rg -q -F -- "$message" "$work/result" || { cat "$work/result" >&2; exit 1; }
    if [[ -n "$model" ]]; then
        rg -q -F -- 'Concrete inputs' "$work/result"
        rg -q -F -- "$model" "$work/result"
    fi
}

"$fathom" --timeout-ms 3000 "$fixtures/safe.a" | rg -F '7/7 obligations proved across 5 checked functions'
"$fathom" --timeout-ms 30000 --strict --coverage compiler/air/escape.a > "$work/coverage"
rg -q -F 'next_byte: memory proved, termination proved, logic proved' "$work/coverage"
"$fathom" --strict --coverage compiler/nexus/location.a > "$work/coverage"
rg -q -F 'calc_pos: memory proved, termination proved' "$work/coverage"
"$fathom" --timeout-ms 15000 --strict --coverage compiler/lexer/input.a > "$work/coverage"
rg -q -F 'peek: memory proved' "$work/coverage"
"$fathom" --strict --coverage compiler/parser/prec.a > "$work/coverage"
rg -q -F 'Memory safety: 3/3 proved (100%)' "$work/coverage"
printf 'Value :: 1\n' > "$work/constants.a"
if "$fathom" --strict "$work/constants.a" > "$work/result" 2>&1; then
    printf 'Expected strict verification to reject an empty coverage set\n' >&2
    exit 1
fi
rg -q -F 'no checked functions in the verification scope' "$work/result"
"$fathom" --strict "$fixtures/enum_casts.a"
expect_failure enum_cast_bad 'postcondition can fail'
"$fathom" --strict "$fixtures/constant_values.a"
"$fathom" "$fixtures/library.a" | rg -F '5/5 obligations proved across 2 checked functions'
"$fathom" "$fixtures/contracts.a" | rg -F '15/15 obligations proved across 4 checked functions'
"$fathom" "$fixtures/aggregates.a" | rg -F '14/14 obligations proved across 4 checked functions'
"$fathom" "$fixtures/heap.a" | rg -F '38/38 obligations proved across 1 checked functions'
"$fathom" "$fixtures/control_exits.a" | rg -F '10/10 obligations proved across 2 checked functions'
"$fathom" --timeout-ms 15000 "$fixtures/slices.a" | rg -F '49/49 obligations proved across 2 checked functions'
"$fathom" "$fixtures/casts_and_shifts.a" | rg -F '2/2 obligations proved across 2 checked functions'
"$fathom" --timeout-ms 15000 "$fixtures/inference.a" | rg -F '43/43 obligations proved across 13 checked functions'
"$fathom" "$fixtures/inferred_break.a" | rg -F '0/0 obligations proved across 1 checked functions'
"$fathom" "$fixtures/inferred_frame.a" | rg -F '6/6 obligations proved across 1 checked functions'
"$fathom" "$fixtures/typed_heap.a" | rg -F '51/51 obligations proved across 3 checked functions'
"$fathom" "$fixtures/heap_across_call.a" | rg -F 'across 5 checked functions'
"$fathom" --strict --coverage "$fixtures/frame_initialized.a" > "$work/coverage"
rg -q -F 'read_after_call: memory proved' "$work/coverage"
expect_failure frame_uninitialized 'uninitialized'
expect_failure frame_pointer_bytes 'invalid or forged representation bytes'
"$fathom" "$fixtures/range_bounds.a" | rg -F 'across 2 checked functions'
"$fathom" --coverage "$fixtures/methods.a" > "$work/coverage"
rg -F '10/10 obligations proved across 8 checked functions' "$work/coverage"
rg -q -F 'Counter.new: memory proved' "$work/coverage"
rg -q -F 'Counter.step: memory proved' "$work/coverage"
rg -q -F 'Box[u32].get' "$work/coverage"
rg -q -F 'Maybe[u32].some' "$work/coverage"
"$fathom" --coverage "$fixtures/nested_places.a" > "$work/coverage"
rg -q -F 'make_pair: memory proved' "$work/coverage"
rg -q -F 'update_nested: memory proved' "$work/coverage"
rg -q -F 'nested_pointer_field: memory proved' "$work/coverage"
"$fathom" --coverage "$fixtures/tagged_unions.a" > "$work/coverage"
rg -q -F 'check_union: memory proved' "$work/coverage"
"$fathom" --coverage "$fixtures/heap_structs.a" > "$work/coverage"
rg -q -F 'linked_nodes: memory proved' "$work/coverage"
"$fathom" --coverage "$fixtures/stack_and_slices.a" > "$work/coverage"
rg -q -F 'stack_and_slice: memory proved' "$work/coverage"
"$fathom" --coverage "$fixtures/realloc_safe.a" > "$work/coverage"
rg -q -F 'realloc_safe: memory proved' "$work/coverage"
"$fathom" --coverage "$fixtures/generic.a" > "$work/coverage"
rg -F '5/5 obligations proved across 5 checked functions' "$work/coverage"
rg -q -F 'Declared logic: 5/5 proved (100%)' "$work/coverage"
rg -q -F 'add_bias[u32=17, u32]' "$work/coverage"
if "$fathom" --coverage "$fixtures/generic_bad_instance.a" > "$work/coverage" 2>&1; then
    printf 'Expected one concrete specialization to fail\n' >&2
    exit 1
fi
rg -q -F 'Instance: read_first[' "$work/coverage"
rg -q -F 'not_proved: memory refuted, termination unknown, logic unknown' "$work/coverage"
rg -q -F 'uninstantiated: memory unknown' "$work/coverage"
rg -q -F 'Memory safety: 2/5 proved (40%)' "$work/coverage"
mkdir -p "$work/project/nested" "$work/project/.ignored"
cp "$fixtures/inferred_break.a" "$work/project/first.a"
cp "$fixtures/typed_heap_bounds.a" "$work/project/nested/second.a"
cp "$fixtures/type_error.a" "$work/project/.ignored/excluded.a"
if "$fathom" --project --coverage "$work/project" > "$work/coverage" 2>&1; then
    printf 'Expected project scan to detect an unsafe function\n' >&2
    exit 1
fi
rg -q -F 'first.a:1 loop: memory proved' "$work/coverage"
rg -q -F 'second.a:3 example: memory refuted' "$work/coverage"
rg -q -F 'Memory safety: 1/2 proved (50%)' "$work/coverage"
if rg -q -F 'excluded.a' "$work/coverage"; then exit 1; fi
mkdir -p "$work/extra"
cp "$fixtures/typed_heap_bounds.a" "$work/extra/memory.a"
if "$fathom" --strict --coverage "$work/project/first.a" --module ../extra/memory > "$work/coverage" 2>&1; then
    printf 'Expected an explicit unimported module root to be verified\n' >&2
    exit 1
fi
rg -q -F 'first.a:1 loop: memory proved' "$work/coverage"
rg -q -F 'memory.a:3 example: memory refuted' "$work/coverage"

cp -R "$fixtures/projects" "$work/modules"
positive="$work/modules/positive/app"
"$fathom" --coverage "$positive/main.a" > "$work/coverage"
rg -F '17/17 obligations proved across 9 checked functions' "$work/coverage"
"$fathom" --project --coverage "$positive" > "$work/coverage"
rg -F '17/17 obligations proved across 9 checked functions' "$work/coverage"
rg -q -F 'math_specs.a:1 half: memory proved' "$work/coverage"
rg -q -F 'pure_helpers.a:8 forward: memory proved' "$work/coverage"
rg -q -F 'convert[u8, bool=0, u8]: memory proved' "$work/coverage"
rg -q -F 'convert[u16, bool=1, u16]: memory proved' "$work/coverage"
if rg -q -F 'unreferenced' "$work/coverage"; then exit 1; fi

expect_module_failure() {
    local location="$1" message="$2"
    shift 2
    if "$fathom" --coverage "$@" "$work/modules/$location" > "$work/coverage" 2>&1; then
        printf 'Expected Fathom to reject %s\n' "$location" >&2
        exit 1
    fi
    rg -q -F -- "$message" "$work/coverage" || { cat "$work/coverage" >&2; exit 1; }
}

expect_module_failure precondition/main.a 'callee precondition can fail'
rg -q 'precondition/main\.a:3:[0-9]+: counterexample:' "$work/coverage"
rg -q -F 'Concrete inputs' "$work/coverage"
rg -q -F 'arg_value' "$work/coverage"
expect_module_failure postcondition/main.a 'postcondition can fail'
rg -q 'postcondition/broken\.a:7:[0-9]+: counterexample:' "$work/coverage"
rg -q -F 'outer: memory unknown, termination unknown, logic unknown' "$work/coverage"
rg -q -F 'middle: memory unknown, termination unknown, logic unknown' "$work/coverage"
rg -q -F '1 refuted; 2 unknown' "$work/coverage"
expect_module_failure cycle 'mutual recursion cannot use cyclic contract assumptions' --project
rg -q -F '0 refuted; 2 unknown' "$work/coverage"
expect_module_failure extern/main.a 'external declaration has no body to verify'
rg -q -F 'native.a:1 random_value: memory unknown' "$work/coverage"
rg -q -F 'outer: memory unknown, termination unknown, logic unknown' "$work/coverage"
rg -q -F '0 refuted; 3 unknown' "$work/coverage"
expect_module_failure malformed/main.a "expected a single well-formed 'modifies' clause"
rg -q 'malformed/library\.a:2:[0-9]+: invalid annotation:' "$work/coverage"
rg -q -F '|     --: modifies heap extra' "$work/coverage"

expect_failure zero_divisor 'integer divisor can be zero' 'arg_divisor'
expect_failure signed_overflow 'signed division can overflow' '#x80000000'
expect_failure out_of_bounds 'array index can be out of bounds (length 4)' 'arg_index'
expect_failure false_assertion 'assertion can fail' 'arg_value'
expect_failure contradiction 'the requires clauses admit no input'
expect_failure bad_annotation 'invalid annotation'
expect_failure bad_postcondition 'postcondition can fail' '#x0000000d'
expect_failure bad_call 'callee precondition can fail' 'arg_value'
expect_failure bad_annotation_arithmetic 'annotation arithmetic can be undefined' 'arg_value'
expect_failure bad_invariant 'loop invariant may fail after an iteration'
expect_failure nondecreasing_while 'ranking expression may fail to decrease' 'arg_value'
expect_failure nondecreasing_recursion 'ranking expression may fail to decrease' 'arg_value'
expect_failure mutual_recursion 'cyclic contract assumptions'
expect_failure slice_bounds 'slice index can be out of bounds' 'arg_index'
"$fathom" --strict "$fixtures/slice_contract.a"
expect_failure slice_contract_bad 'null pointer access'
expect_failure slice_precondition_bad 'callee precondition can fail'
expect_failure subslice_bounds 'subslice can be out of bounds' 'arg_start'
expect_failure null_read 'null pointer access'
expect_failure null_index 'null pointer access'
expect_failure uninitialized_read 'read of uninitialized memory'
expect_failure use_after_free 'use after free'
expect_failure double_free 'invalid free'
expect_failure leak 'memory leak' 'arg_release'
expect_failure heap_bounds 'memory access can be out of bounds' 'arg_index'
expect_failure typed_partial_init 'read of uninitialized memory'
expect_failure typed_heap_bounds 'memory access can be out of bounds' 'arg_index'
expect_failure inferred_bad_result 'integer divisor can be zero' 'arg_input'
expect_failure inferred_bad_loop 'ranking expression may fail to decrease'
expect_failure inferred_bad_recursion 'inferred recursive ranking may fail to decrease' 'arg_input'
expect_failure inferred_wrapping_loop 'ranking expression may fail to decrease'
expect_failure inferred_leak 'memory leak'
expect_failure missing_rank 'could not infer a loop rank'
expect_failure heap_call_escape 'invalid free'
"$fathom" --coverage "$fixtures/heap_call_slice.a" > "$work/coverage"
rg -q -F 'hold_live: memory proved' "$work/coverage"
expect_failure bad_modifies_clause "expected a single well-formed 'modifies' clause"
[[ $(rg -c -F "invalid annotation: expected a single well-formed 'modifies' clause" "$work/result") == 2 ]]
rg -q -F 'caller: memory unknown' "$work/result"
expect_failure branch_uaf 'use after free' 'arg_dispose true'
expect_failure branch_leak 'memory leak' 'arg_early true'
expect_failure heap_index_overflow 'memory access can be out of bounds' 'arg_index'
expect_failure slice_sub_overflow 'subslice can be out of bounds' '#xffffffffffffffff'
expect_failure cast_uaf 'use after free'
expect_failure typed_partial_wide 'read of uninitialized memory'
rg -q -F 'partial_u32: memory refuted' "$work/result"
rg -q -F 'partial_u64: memory refuted' "$work/result"
expect_failure summarized_error 'integer divisor can be zero' 'arg_divisor'
rg -q -F '3 refuted; 0 unknown' "$work/result"
expect_failure rejected_branches 'integer divisor can be zero' 'arg_divisor'
rg -q -F '5 refuted; 0 unknown' "$work/result"
expect_failure unverified_dependency 'postcondition can fail'
rg -q -F 'outer: memory unknown, termination unknown, logic unknown' "$work/result"
rg -q -F 'intermediate: memory unknown, termination unknown, logic unknown' "$work/result"
rg -q -F 'not_checked: memory unknown' "$work/result"
rg -q -F '1 refuted; 3 unknown' "$work/result"
expect_failure union_cast_bad 'union cast can fail at runtime' 'arg_u'
expect_failure union_match_nonexhaustive 'integer divisor can be zero' 'arg_u'
expect_failure nested_place_oob 'array write can be out of bounds' 'arg_idx'
expect_failure nested_loop_havoc 'assertion can fail'
expect_failure sizeof_extern_bad '@sizeof target type is outside the Fathom subset'
expect_failure method_ptr_receiver 'null pointer access'
rg -q -F 'Point.bad_ptr: memory refuted' "$work/result"
rg -q -F '<nested callable>: memory unknown' "$work/result"
expect_failure stack_dangling 'use after free' 'arg_cond true'
expect_failure free_stack 'invalid free: pointer does not refer to a heap allocation'
expect_failure free_interior 'invalid free: cannot free an interior pointer'
expect_failure slice_mem_uninit 'read of uninitialized memory'
expect_failure slice_mem_uaf 'use after free'
expect_failure realloc_leak 'memory leak: allocated region was not freed'
expect_failure misaligned_cast 'misaligned memory access'
expect_failure forged_ptr_read 'read of invalid or forged representation bytes'
"$fathom" --coverage "$fixtures/phase5_pointers.a" | rg -F '84/84 obligations proved across 5 checked functions'
"$fathom" --coverage "$fixtures/phase5_ownership.a" | rg -F '85/85 obligations proved across 4 checked functions'
"$fathom" --coverage "$fixtures/phase5_mut_methods.a" | rg -F '46/46 obligations proved across 2 checked functions'
"$fathom" --coverage "$fixtures/phase5_loops.a" | rg -F '62/62 obligations proved across 3 checked functions'
expect_failure alias_same_var 'mutable pointer arguments may alias'
expect_failure alias_array_elem 'mutable pointer arguments may alias' 'arg_i'
expect_failure alias_conditional 'mutable pointer arguments may alias' 'arg_cond true'
expect_failure frame_violation 'memory write outside declared modifies frame' 'arg_p'
expect_failure interproc_leak 'memory leak: allocated region was not freed' 'arg_x'
expect_failure interproc_uaf 'use after free' 'arg_x'
expect_failure null_self_method 'callee precondition can fail'
expect_failure loop_unframed_index "loop memory writes require an explicit '--: modifies' clause"
"$fathom" --coverage "$fixtures/rich_specs.a" | rg -F 'ordered: memory proved, termination proved, logic proved'
"$fathom" --coverage "$fixtures/struct_invariants.a" | rg -F 'use: memory proved, termination proved, logic proved'
"$fathom" --coverage "$fixtures/generic_struct_invariant.a" | rg -F 'use: memory proved, termination proved, logic proved'
"$fathom" --coverage "$fixtures/ghost_regions.a" | rg -F 'two_slots: memory proved, termination proved, logic proved'
"$fathom" --coverage "$fixtures/ghost_struct.a" | rg -F 'two_slots: memory proved, termination proved, logic proved'
expect_failure quantifier_undefined 'annotation arithmetic can be undefined'
expect_failure guarded_ownership 'invalid annotation'
expect_failure inline_directive 'invalid annotation'
expect_failure reachable_trap 'execution can reach @trap()'
"$fathom" --coverage "$fixtures/unreachable_trap.a" | rg -F 'safe: memory proved, termination proved, logic proved'
expect_failure struct_invariant_constructor 'struct invariant can fail on construction'
expect_failure struct_invariant_method 'method can break struct invariant'
expect_failure struct_invariant_mutation 'field assignment can break struct invariant'
expect_failure struct_invariant_pointer 'field assignment can break struct invariant'
expect_failure struct_invariant_alias 'cannot take the address of an invariant-protected field'
expect_failure ghost_overlap 'ghost carve can overlap a previously carved range'
expect_failure ghost_leak 'memory leak: ghost region still owns live allocations on return'
expect_failure ghost_struct_leak 'memory leak: ghost region still owns live allocations on return'
expect_failure ghost_struct_bad_field 'expected a unique ghost field'
"$fathom" --coverage "$fixtures/user_custom_allocator.a" > "$work/coverage"
rg -q -F 'Slab.reserve: memory proved, termination proved, logic proved' "$work/coverage"
rg -q -F 'use: memory proved, termination proved, logic proved' "$work/coverage"
expect_failure user_custom_allocator_bug 'ghost carve can overlap a previously carved range'

{
    printf 'wide :: fn() u32 {\n    --: ensures result == 1'
    for (( clause = 0; clause < 150; clause++ )); do
        printf '\n    --: and 1 == 1'
    done
    printf '\n    1\n}\n'
} > "$work/wide.a"
"$fathom" --coverage "$work/wide.a" | rg -F 'wide: memory proved, termination proved, logic proved'

cat > "$work/solver" <<'EOF'
#!/usr/bin/env bash
set -eu
request=$(cat)
[[ "$request" == *'(echo "abyss-z3-query-complete")' ]] || exit 97
case "$FAKE_Z3" in
    truncated_unsat) printf 'unsat\n'; exit 0 ;;
    truncated_sat) printf 'sat\n'; exit 0 ;;
    partial_footer) printf 'unsat\nabyss-z3-query-complete'; exit 0 ;;
    stdout_noise) printf 'unsat\nwarning: solver response corrupted\n' ;;
    stderr_noise) printf 'unsat\n'; printf 'warning: solver response corrupted\n' >&2 ;;
    crash) printf 'unsat\nabyss-z3-query-complete\n'; exit 1 ;;
    signal) printf 'unsat\nabyss-z3-query-complete\n'; kill -TERM "$$" ;;
    timeout)
        printf 'unknown\n'
        if [[ "$request" == *'(get-info :reason-unknown)'* ]]; then
            printf '(:reason-unknown "timeout")\n'
        fi
        ;;
    truncated_model)
        printf 'sat\n'
        if [[ "$request" == *'(get-value '* ]]; then
            printf '((arg_divisor #x00000000)\n'
        fi
        ;;
esac
printf 'abyss-z3-query-complete\n'
EOF
chmod +x "$work/solver"
for mode in truncated_unsat partial_footer stdout_noise stderr_noise crash signal; do
    FAKE_Z3="$mode" FATHOM_Z3="$work/solver" expect_failure zero_divisor 'Z3 did not return a complete result'
done
FAKE_Z3=truncated_sat FATHOM_Z3="$work/solver" expect_failure contradiction 'Z3 did not return a complete result'
FAKE_Z3=timeout FATHOM_Z3="$work/solver" expect_failure inference 'Z3 could not establish an inferred fact'
FAKE_Z3=timeout FATHOM_Z3="$work/solver" expect_failure rich_specs 'inconclusive'
FAKE_Z3=truncated_model FATHOM_Z3="$work/solver" expect_failure zero_divisor 'did not return a model'
if rg -q -F 'Concrete inputs' "$work/result"; then exit 1; fi
if FAKE_Z3=timeout FATHOM_Z3="$work/solver" "$fathom" --timeout-ms 1 "$fixtures/zero_divisor.a" > "$work/result" 2>&1; then
    printf 'Expected an inconclusive Z3 result to fail verification\n' >&2
    exit 1
fi
rg -q -F 'inconclusive: integer divisor can be zero' "$work/result"
rg -q -F '(:reason-unknown "timeout")' "$work/result"
FATHOM_Z3=/dev/null/z3 expect_failure zero_divisor 'could not launch Z3'

if "$compiler" b "$fixtures/type_error.a" "$work/type-error.c" > "$work/compiler" 2>&1; then
    printf 'Expected the frontend fixture to fail compilation.\n' >&2
    exit 1
fi
expect_failure type_error 'type mismatch'
cmp "$work/compiler" "$work/result"

printf 'Fathom integration tests passed.\n'
