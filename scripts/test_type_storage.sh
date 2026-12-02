#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPILER="${1:-${ROOT_DIR}/abyssc}"
WORK_DIR=$(mktemp -d "${ROOT_DIR}/tmp/type_storage.XXXXXX")
SOURCE="${ROOT_DIR}/tests/compiler/type_storage.a"
EXPECTED="${SOURCE%.a}.out"
source "$(dirname "${BASH_SOURCE[0]}")/test_backends.sh"
C_COMPILER="${ABYSS_C_COMPILER:-}"
if [[ -z "${C_COMPILER}" ]]; then
    if command -v tcc >/dev/null 2>&1; then
        C_COMPILER="tcc"
    elif command -v gcc >/dev/null 2>&1; then
        C_COMPILER="gcc"
    elif command -v clang >/dev/null 2>&1; then
        C_COMPILER="clang"
    fi
fi

if [[ "${C_COMPILER}" == *"tcc"* ]]; then
    C_FLAGS="-std=c99 -D_POSIX_C_SOURCE=200809L"
else
    C_FLAGS="-std=gnu99 -D_POSIX_C_SOURCE=200809L -O0 -Werror=implicit-function-declaration -Werror=incompatible-pointer-types"
fi

T_START=$(date +%s%3N)
timeout 30s "${COMPILER}" b "${SOURCE}" "${WORK_DIR}/out.c"
"${C_COMPILER}" ${C_FLAGS} "${WORK_DIR}/out.c" -o "${WORK_DIR}/program"
timeout 10s "${WORK_DIR}/program" > "${WORK_DIR}/c.out"
diff -u "${EXPECTED}" "${WORK_DIR}/c.out"
timeout 30s "${COMPILER}" r "${SOURCE}" > "${WORK_DIR}/vm.out"
diff -u "${EXPECTED}" "${WORK_DIR}/vm.out"
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    for level in -O0 -O2; do
        jit_run "${COMPILER}" "${level}" "${SOURCE}" > "${WORK_DIR}/jit-${level#-}.out"
        diff -u "${EXPECTED}" "${WORK_DIR}/jit-${level#-}.out"
    done
fi
if [[ "${ABYSS_TEST_OBJECT:-false}" == true ]]; then
    timeout 30s "${COMPILER}" b --emit-obj --hosted "${SOURCE}" "${WORK_DIR}/out.o"
    bash "${ROOT_DIR}/scripts/link_object.sh" "${WORK_DIR}/out.o" -o "${WORK_DIR}/elf-program"
    timeout 10s "${WORK_DIR}/elf-program" > "${WORK_DIR}/elf.out"
    diff -u "${EXPECTED}" "${WORK_DIR}/elf.out"
fi
T_END=$(date +%s%3N)
T_MS=$((T_END - T_START))
printf "  \033[1;32m✔ PASS\033[0m  %-36s \033[0;90m[Unit]\033[0m \033[0;90m(%sms)\033[0m\n" "type_storage_unit_tests" "${T_MS}"
