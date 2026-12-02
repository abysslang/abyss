set -euo pipefail

COMPILER="$1"
CC="$2"
WORK_DIR="$3"
HOST="$(uname -s)"
source "$(dirname "${BASH_SOURCE[0]}")/test_backends.sh"
STRICT=(-Werror=implicit-function-declaration -Werror=incompatible-pointer-types)
mkdir -p "${WORK_DIR}"

"${COMPILER}" b tests/native/thread.a "${WORK_DIR}/thread.c"
if rg -q 'abyss_native_thread_' "${WORK_DIR}/thread.c"; then
    printf 'A compiler thread shim was emitted\n' >&2
    exit 1
fi
if [[ "${HOST}" == MINGW* || "${HOST}" == MSYS* ]]; then
    "${CC}" -std=gnu99 -O2 "${STRICT[@]}" "${WORK_DIR}/thread.c" -o "${WORK_DIR}/thread"
elif [[ "${CC}" == *tcc* ]]; then
    "${CC}" -std=c99 -D_POSIX_C_SOURCE=200809L -lpthread "${WORK_DIR}/thread.c" -o "${WORK_DIR}/thread"
else
    "${CC}" -std=gnu99 -D_POSIX_C_SOURCE=200809L -O2 -pthread "${STRICT[@]}" "${WORK_DIR}/thread.c" -o "${WORK_DIR}/thread"
fi

for _ in {1..5}; do
    timeout 15s "${WORK_DIR}/thread"
done
if [[ "${ABYSS_TEST_OBJECT:-false}" == true ]]; then
    "${COMPILER}" b --emit-obj --hosted tests/native/thread.a "${WORK_DIR}/thread.o"
    bash scripts/link_object.sh "${WORK_DIR}/thread.o" -o "${WORK_DIR}/thread-elf"
    timeout 15s "${WORK_DIR}/thread-elf"
fi
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    for level in -O0 -O3; do
        for _ in {1..3}; do
            jit_run "${COMPILER}" "${level}" tests/native/thread.a
        done
    done
fi

if [[ "${HOST}" == Linux ]] && command -v gcc >/dev/null; then
    "${COMPILER}" b tests/native/thread_failures.a "${WORK_DIR}/failures.c"
    gcc -std=gnu11 -pthread -O2 "${STRICT[@]}" "${WORK_DIR}/failures.c" tests/native/thread_faults.c \
        -Wl,--wrap=malloc,--wrap=free,--wrap=pthread_create,--wrap=pthread_join,--wrap=pthread_mutex_init \
        -Wl,--wrap=nanosleep \
        -o "${WORK_DIR}/failures"
    timeout 15s "${WORK_DIR}/failures"
    if [[ "${ABYSS_TEST_OBJECT:-false}" == true ]]; then
        "${COMPILER}" b --emit-obj --hosted tests/native/thread_failures.a "${WORK_DIR}/failures.o"
        gcc -std=gnu11 -pthread -O2 "${STRICT[@]}" -c tests/native/thread_faults.c -o "${WORK_DIR}/faults.o"
        bash scripts/link_object.sh "${WORK_DIR}/failures.o" "${WORK_DIR}/faults.o" \
            -Wl,--wrap=malloc,--wrap=free,--wrap=pthread_create,--wrap=pthread_join,--wrap=pthread_mutex_init,--wrap=nanosleep \
            -o "${WORK_DIR}/failures-elf"
        timeout 15s "${WORK_DIR}/failures-elf"
    fi
    if [[ "${ABYSS_TEST_JIT}" == true ]]; then
        gcc -std=gnu11 -pthread -O2 -fPIC -shared "${STRICT[@]}" -Wl,--no-undefined \
            -D__real_malloc=malloc -D__real_free=free -D__real_pthread_create=pthread_create \
            -D__real_pthread_join=pthread_join -D__real_pthread_mutex_init=pthread_mutex_init \
            -D__real_nanosleep=nanosleep tests/native/thread_faults.c -o "${WORK_DIR}/faults.so"
        cat tests/native/thread_failures.a tests/native/thread_faults_jit.a > "${WORK_DIR}/failures-jit.a"
        for level in -O0 -O3; do
            timeout -k 5s 30s env LD_PRELOAD="${WORK_DIR}/faults.so" "${COMPILER}" r --jit "${level}" "${WORK_DIR}/failures-jit.a"
        done
    fi
fi

if command -v x86_64-w64-mingw32-gcc >/dev/null; then
    "${COMPILER}" b --target windows --arch x86_64 tests/native/thread.a "${WORK_DIR}/windows.c"
    if rg -q 'abyss_native_thread_' "${WORK_DIR}/windows.c"; then
        printf 'A Windows compiler thread shim was emitted\n' >&2
        exit 1
    fi
    x86_64-w64-mingw32-gcc -std=gnu99 -O2 "${STRICT[@]}" "${WORK_DIR}/windows.c" -o "${WORK_DIR}/thread.exe"
fi

cat > "${WORK_DIR}/unsupported.a" <<'ABYSS'
thread :: @import("std/thread")
answer :: fn() i32 { 42 }
start :: extern fn() { thread.spawn(answer) }
main :: fn() { start() }
ABYSS

reject() {
    local status=0
    timeout 15s "${COMPILER}" "$@" > "${WORK_DIR}/unsupported.log" 2>&1 || status=$?
    if [[ "${status}" != 1 ]] || ! rg -qF "C headers require a hosted native target" "${WORK_DIR}/unsupported.log"; then
        cat "${WORK_DIR}/unsupported.log" >&2
        return 1
    fi
}

reject r "${WORK_DIR}/unsupported.a"
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    jit_run "${COMPILER}" "${WORK_DIR}/unsupported.a"
fi
reject b --target wasi "${WORK_DIR}/unsupported.a" "${WORK_DIR}/wasi.c"
reject b --target freestanding "${WORK_DIR}/unsupported.a" "${WORK_DIR}/free.c"
[[ ! -e "${WORK_DIR}/wasi.c" && ! -e "${WORK_DIR}/free.c" ]]

cat > "${WORK_DIR}/sleep.a" <<'ABYSS'
thread :: @import("std/thread")
main :: fn() { thread.sleep(1).unwrap() }
ABYSS

reject r "${WORK_DIR}/sleep.a"
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    jit_run "${COMPILER}" "${WORK_DIR}/sleep.a"
fi
if [[ "${HOST}" == Linux ]]; then
    "${COMPILER}" b "${WORK_DIR}/sleep.a" "${WORK_DIR}/sleep.c"
    rg -q '^#include <time.h>$' "${WORK_DIR}/sleep.c"
    if rg -q 'pthread.h|pthread_create' "${WORK_DIR}/sleep.c"; then
        printf 'Sleep pulled in the POSIX thread runtime\n' >&2
        exit 1
    fi
fi

cat > "${WORK_DIR}/availability.a" <<'ABYSS'
thread :: @import("std/thread")
main :: fn() { print(thread.supported) }
ABYSS

[[ "$(timeout 15s "${COMPILER}" r "${WORK_DIR}/availability.a")" == false ]]
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    [[ "$(jit_run "${COMPILER}" "${WORK_DIR}/availability.a")" == true ]]
fi
"${COMPILER}" b "${WORK_DIR}/availability.a" "${WORK_DIR}/availability.c"
if rg -q "abyss_native_thread_|pthread.h" "${WORK_DIR}/availability.c"; then
    printf 'Unused thread runtime was emitted\n' >&2
    exit 1
fi
