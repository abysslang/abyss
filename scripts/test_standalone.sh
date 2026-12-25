#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPILER="${1:-${ABYSS_COMPILER:-${ROOT_DIR}/abyssc}}"
source "$(dirname "${BASH_SOURCE[0]}")/test_backends.sh"
WORK_DIR=$(mktemp -d "${ROOT_DIR}/tmp/standalone_test.XXXXXX")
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
cp "${COMPILER}" "${WORK_DIR}/abyssc"
cp -r "${ROOT_DIR}/pods" "${WORK_DIR}/pods"
cp -r "${ROOT_DIR}/tests/modules" "${WORK_DIR}/modules"
cp "${ROOT_DIR}/tests/23_embedded_core.a" "${WORK_DIR}/main.a"
(
    cd "${WORK_DIR}"
    env -u ABYSS_SRC -u ABYSS_OUT timeout 30s ./abyssc
    "${C_COMPILER}" ${C_FLAGS} out.c -o program
    timeout 5s ./program > actual.out
    diff -u "${ROOT_DIR}/tests/23_embedded_core.out" actual.out
    for TEST_FILE in "${ROOT_DIR}"/tests/[0-9]*.a; do
        cp "${TEST_FILE}" main.a
        timeout 30s ./abyssc main.a relocated.c
        "${C_COMPILER}" ${C_FLAGS} relocated.c -o relocated
        timeout 5s ./relocated > relocated.out
        diff -u "${TEST_FILE%.a}.out" relocated.out
        if [[ "${ABYSS_TEST_JIT}" == true ]]; then
            env -u ABYSS_DEV timeout -k 5s 30s ./abyssc r --jit main.a > jit.out
            diff -u "${TEST_FILE%.a}.out" jit.out
        fi
    done
    cp "${ROOT_DIR}/tests/23_embedded_core.a" main.a
    mkdir -p std/collections core
    printf 'this is invalid Abyss\n' > std/collections/vec.a
    printf 'this is invalid Abyss\n' > core/prelude.a
    timeout 30s ./abyssc main.a shadow.c
    cmp out.c shadow.c
    if [[ "${ABYSS_TEST_JIT}" == true ]]; then
        env -u ABYSS_DEV timeout -k 5s 30s ./abyssc r --jit main.a > shadow.out
        diff -u "${ROOT_DIR}/tests/23_embedded_core.out" shadow.out
    fi
    printf 'main :: fn() { @import("std").missing.Missing() }\n' > missing.a
    printf 'Missing :: fn() u32 { 99 }\n' > std/missing.a
    if timeout 30s ./abyssc missing.a missing.c > missing.log 2>&1; then
        echo 'FAIL standalone: missing embedded module loaded from disk'
        exit 1
    else
        STATUS=$?
    fi
    [[ ${STATUS} -eq 1 && ! -e missing.c ]]
    grep -q "module has no member 'missing'" missing.log
    if [[ "${ABYSS_TEST_JIT}" == true ]]; then
        STATUS=0
        env -u ABYSS_DEV timeout -k 5s 30s ./abyssc r --jit missing.a > missing-jit.log 2>&1 || STATUS=$?
        [[ ${STATUS} -eq 1 ]]
        grep -q "module has no member 'missing'" missing-jit.log
    fi
)
printf "  \033[1;32m✔ PASS\033[0m  %-36s \033[0;90m[Isolation]\033[0m\n" "standalone_compiler_isolation"
