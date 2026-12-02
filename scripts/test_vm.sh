#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPILER="${1:-${ROOT_DIR}/abyssc}"
FILTER="${2:-}"
source "${ROOT_DIR}/scripts/test_backends.sh"
PASSED=0
FAILED=0
TOTAL=0
ACTUAL=$(mktemp)
JIT_ACTUAL=$(mktemp)
trap 'rm -f "${ACTUAL}" "${JIT_ACTUAL}"' EXIT

for TEST_FILE in $(find "${ROOT_DIR}/tests" -maxdepth 1 -name '*.a' | sort); do
    TEST_NAME=$(basename "${TEST_FILE}" .a)
    if [[ -n "${FILTER}" && "${TEST_NAME}" != *"${FILTER}"* ]]; then
        continue
    fi
    OUT_FILE="${ROOT_DIR}/tests/${TEST_NAME}.out"
    if [[ ! -f "${OUT_FILE}" ]]; then
        continue
    fi
    TOTAL=$((TOTAL + 1))
    if ! timeout -k 5s 30s "${COMPILER}" r --interp "${TEST_FILE}" >"${ACTUAL}" 2>&1 ||
        ! cmp -s "${OUT_FILE}" "${ACTUAL}"; then
        echo "FAIL ${TEST_NAME} [VM]"
        diff -u "${OUT_FILE}" "${ACTUAL}" || true
        FAILED=$((FAILED + 1))
        continue
    fi
    if [[ "${ABYSS_TEST_JIT}" == true ]] &&
        { ! jit_run "${COMPILER}" "${TEST_FILE}" >"${JIT_ACTUAL}" 2>&1 || ! cmp -s "${OUT_FILE}" "${JIT_ACTUAL}"; }; then
        echo "FAIL ${TEST_NAME} [JIT]"
        diff -u "${OUT_FILE}" "${JIT_ACTUAL}" || true
        FAILED=$((FAILED + 1))
        continue
    fi
    echo "PASS ${TEST_NAME}"
    PASSED=$((PASSED + 1))
done

echo ""
echo "${PASSED}/${TOTAL} passed (${FAILED} failed)"
[[ ${TOTAL} -gt 0 && ${FAILED} -eq 0 ]]
