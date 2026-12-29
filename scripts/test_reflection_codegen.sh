#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPILER="${1:-${ROOT_DIR}/abyssc}"
source "$(dirname "${BASH_SOURCE[0]}")/test_backends.sh"
WORK_DIR=$(mktemp -d "${ROOT_DIR}/tmp/reflection_codegen.XXXXXX")
cat > "${WORK_DIR}/scalar.a" <<'ABYSS'
StaticProjectionOnly :: struct {
    unique_projection_name u32
}

main :: fn() {
    row: info(StaticProjectionOnly).type = .{ unique_projection_name: 17 }
    for cmpt .(name, ty) in StaticProjectionOnly {
        value: ty = row[name]
        if value != 17 or info(ty).size != 4 { trap() }
    }
    if info(StaticProjectionOnly).field_count != 1 { trap() }
}
ABYSS
"${COMPILER}" b "${WORK_DIR}/scalar.a" "${WORK_DIR}/scalar.c"
if grep -Eq 'StaticProjectionOnly|unique_projection_name' "${WORK_DIR}/scalar.c"; then
    echo "Static reflection retained record metadata" >&2
    exit 1
fi
cat > "${WORK_DIR}/format.a" <<'ABYSS'
format :: import("std").fmt
Arena :: import("std").allocator.Arena
print :: import("std").io.print
main :: fn() {
    arena := Arena.new(64)
    values: [3]u16 = .[7, 8, 9]
    text := format.fmt(&arena, "__FMT_STATIC_OPEN__ {} {} __FMT_STATIC_CLOSE__", .(values, true))
    format.fmt_into(&text, " __FMT_APPEND_STATIC__ {}", .(7 as u16))
    print(text)
    arena.destroy()
}
ABYSS
"${COMPILER}" b "${WORK_DIR}/format.a" "${WORK_DIR}/out.c"
python3 - "${ROOT_DIR}" "${WORK_DIR}/out.c" <<'PY'
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
generated = Path(sys.argv[2]).read_text()
assert 'AbyssFfiScope' not in generated, 'normal programs must not include the VM bridge'
starts = list(re.finditer(r'^(static [^\n;{}]*\bk_\d+\([^\n]*\)) \{\n', generated, re.M))
functions = [(match[1], generated[match.end():starts[index + 1].start() if index + 1 < len(starts) else len(generated)]) for index, match in enumerate(starts)]
def specializations(literal):
    name = re.search(r'^static const uint8_t (k_\d+)\[\] = "[^\n]*' + literal, generated, re.M)[1]
    return [(signature, body) for signature, body in functions if re.search(r'&' + name + r'\b', body)]
formats = specializations('__FMT_STATIC_OPEN__')
assert len(formats) == 1, 'expected one specialization for the format literal'
signature, body = formats[0]
assert not re.search(r'\b(?:while|for|malloc|realloc)\s*\(', body), 'format specialization contains runtime traversal or dispatch'
assert re.search(r'\bvoid\s+k_\d+\(void \* v1, void \* v2\)$', signature), 'format must specialize to a writer and values'
assert '__FMT_STATIC_OPEN__ {} {}' not in generated, 'format template was retained at runtime'
converters = [
    re.search(r'\bk_\d+', signature)[0] for signature, body in functions
    if any(re.search(r'% ' + value + r';', body) for value in re.findall(r'(v\d+) = \(uint64_t\)10ULL;', body))
]
assert len(converters) == 1, 'expected one unsigned numeric conversion helper'
direct = {re.search(r'\bk_\d+', signature)[0]: code for signature, code in functions}
def conversions(code, depth):
    if not depth:
        return 0
    return sum(1 if name == converters[0] else conversions(direct.get(name, ''), depth - 1)
               for name in re.findall(r'\b(k_\d+)\(', code))
assert conversions(body, 3) == 3, 'fixed array must specialize to three statically bound conversions'
appends = specializations('__FMT_APPEND_STATIC__')
assert len(appends) == 1, 'expected one specialization for the appended format literal'
signature, body = appends[0]
assert re.search(r'\bvoid\s+k_\d+\(void \* v1, void \* v2\)$', signature), 'append specialization must take a destination pointer and values'
assert not re.search(r'\b(?:while|for|malloc|realloc)\s*\(', body), 'append specialization contains runtime traversal or dispatch'
assert conversions(body, 2) == 1, 'append must specialize to one statically bound conversion'
assert '__FMT_APPEND_STATIC__ {}' not in generated, 'append template was retained at runtime'
assert '[format error]' not in generated, 'format parser was emitted at runtime'
assert 'TypeInfo' not in generated and 'FieldInfo' not in generated, 'reflection metadata leaked into runtime code'
core = root / 'pods/core'
for path in core.rglob('*.a'):
    if 'tests' in path.relative_to(core).parts:
        continue
    text = re.sub(r'--.*', '', path.read_text())
    assert not re.search(r'import\("(?:\.\./)?std(?:/|")', text), f'{path} depends on std'
    assert not re.search(r'\bextern\b', text), f'{path} declares a foreign symbol'
PY
gcc -std=gnu99 -D_POSIX_C_SOURCE=200809L -O0 -Werror=implicit-function-declaration -Werror=incompatible-pointer-types "${WORK_DIR}/out.c" -o "${WORK_DIR}/program"
"${WORK_DIR}/program" > "${WORK_DIR}/actual.out"
printf '__FMT_STATIC_OPEN__ [\n    7,\n    8,\n    9,\n] true __FMT_STATIC_CLOSE__ __FMT_APPEND_STATIC__ 7\n' > "${WORK_DIR}/expected.out"
cmp "${WORK_DIR}/expected.out" "${WORK_DIR}/actual.out"
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    jit_run "${COMPILER}" -O3 "${WORK_DIR}/format.a" > "${WORK_DIR}/format.jit.out"
    cmp "${WORK_DIR}/expected.out" "${WORK_DIR}/format.jit.out"
fi
printf "  \033[1;32m✔ PASS\033[0m  %-36s \033[0;90m[Comptime]\033[0m\n" "format_and_reflection_metadata"
cat > "${WORK_DIR}/wide.a" <<'ABYSS'
print :: import("std").io.print
main :: fn() {
    maximum := ~(0 as u128)
    minimum := ((1 as u128) << 127) as i128
    print(maximum)
    print(minimum)
}
ABYSS
"${COMPILER}" b "${WORK_DIR}/wide.a" "${WORK_DIR}/wide.c"
gcc -std=gnu99 -D_POSIX_C_SOURCE=200809L -O0 -Werror=implicit-function-declaration "${WORK_DIR}/wide.c" -o "${WORK_DIR}/wide"
"${WORK_DIR}/wide" > "${WORK_DIR}/wide.out"
printf '340282366920938463463374607431768211455\n-170141183460469231731687303715884105728\n' > "${WORK_DIR}/wide.expected"
cmp "${WORK_DIR}/wide.expected" "${WORK_DIR}/wide.out"
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    jit_run "${COMPILER}" "${WORK_DIR}/wide.a" > "${WORK_DIR}/wide.jit.out"
    cmp "${WORK_DIR}/wide.expected" "${WORK_DIR}/wide.jit.out"
fi
if [[ "${ABYSS_TEST_OBJECT:-false}" == true ]]; then
    "${COMPILER}" b --emit-obj --hosted "${WORK_DIR}/wide.a" "${WORK_DIR}/wide.o"
    bash "${ROOT_DIR}/scripts/link_object.sh" "${WORK_DIR}/wide.o" -o "${WORK_DIR}/wide-elf"
    timeout 10s "${WORK_DIR}/wide-elf" > "${WORK_DIR}/wide.elf.out"
    cmp "${WORK_DIR}/wide.expected" "${WORK_DIR}/wide.elf.out"
fi
printf "  \033[1;32m✔ PASS\033[0m  %-36s \033[0;90m[Precision]\033[0m\n" "wide_128bit_integer_preservation"
cat > "${WORK_DIR}/balance.a" <<'ABYSS'
print :: import("std").io.print
printf :: import("std").io.printf
fall :: import("std").sys.fall
allocation_balance :: extern fn() u64
main :: fn() {
    i: u32 = 0
    while i < 1000 {
        print(i)
        printf("v={}\n", .(i))
        if allocation_balance() != 0 { fall(source_location()) }
        i = i + 1
    }
}
ABYSS
cat > "${WORK_DIR}/allocator.a" <<'ABYSS'
real_malloc :: extern "__real_malloc" fn(size u64) &u8
real_free :: extern "__real_free" fn(ptr &u8)

active_allocations: u64

wrap_malloc :: extern "__wrap_malloc" fn(size u64) &u8 {
    ptr := real_malloc(size)
    if ptr != (0 as &u8) { active_allocations = active_allocations + 1 }
    ptr
}

wrap_free :: extern "__wrap_free" fn(ptr &u8) {
    if ptr != (0 as &u8) { active_allocations = active_allocations - 1 }
    real_free(ptr)
}

allocation_balance :: extern fn() u64 { active_allocations }
ABYSS
"${COMPILER}" b --library "${WORK_DIR}/allocator.a" "${WORK_DIR}/allocator.c"
"${COMPILER}" b "${WORK_DIR}/balance.a" "${WORK_DIR}/balance_program.c"
gcc -std=gnu99 -D_POSIX_C_SOURCE=200809L -O0 "${WORK_DIR}/balance_program.c" "${WORK_DIR}/allocator.c" -Wl,--wrap=malloc,--wrap=free -o "${WORK_DIR}/balance"
"${WORK_DIR}/balance" > "${WORK_DIR}/balance.out"
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    cat > "${WORK_DIR}/allocator_host.c" <<'C'
#include <stdint.h>
#include <stdlib.h>

uint8_t *__real_malloc(uint64_t size) { return malloc(size); }
void __real_free(uint8_t *ptr) { free(ptr); }
C
    gcc -std=gnu99 -fPIC -shared -Wl,--no-undefined "${WORK_DIR}/allocator.c" \
        "${WORK_DIR}/allocator_host.c" -o "${WORK_DIR}/allocator.so"
    cp "${WORK_DIR}/balance.a" "${WORK_DIR}/balance-jit.a"
    cat >> "${WORK_DIR}/balance-jit.a" <<'ABYSS'

counted_malloc :: extern "__wrap_malloc" fn(size u64) &u8
counted_free :: extern "__wrap_free" fn(ptr &u8)
guest_malloc :: extern "malloc" fn(size u64) &u8 { counted_malloc(size) }
guest_free :: extern "free" fn(ptr &u8) { counted_free(ptr) }
ABYSS
    timeout -k 5s 30s env LD_PRELOAD="${WORK_DIR}/allocator.so" "${COMPILER}" r --jit -O3 \
        "${WORK_DIR}/balance-jit.a" > "${WORK_DIR}/balance.jit.out"
    cmp "${WORK_DIR}/balance.out" "${WORK_DIR}/balance.jit.out"
fi
printf "  \033[1;32m✔ PASS\033[0m  %-36s \033[0;90m[Memory]\033[0m\n" "temporary_arena_allocation_balance"
