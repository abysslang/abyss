#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPILER="${1:-${ABYSS_COMPILER:-${ROOT_DIR}/abyssc}}"
[[ "${COMPILER}" = /* ]] || COMPILER="${PWD}/${COMPILER}"
FILTER="${2:-}"
FULL_TEST="${ABYSS_TEST_FULL:-false}"

if [[ "${FILTER}" == "--full" || "${FILTER}" == "all" ]]; then
    FULL_TEST=true
    FILTER=""
fi

cd "${ROOT_DIR}"
rm -f "${ROOT_DIR}/vm_dyn_io.txt"
trap 'rm -f "${ROOT_DIR}/vm_dyn_io.txt"' EXIT
mkdir -p tmp
WORK_DIR=$(mktemp -d "${ROOT_DIR}/tmp/compiler_test.XXXXXX")
PASSED=0
FAILED=0
TOTAL=0

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    GREEN='\033[1;32m'
    RED='\033[1;31m'
    YELLOW='\033[1;33m'
    CYAN='\033[1;36m'
    BOLD='\033[1m'
    DIM='\033[0;90m'
    RESET='\033[0m'
else
    GREEN=''
    RED=''
    YELLOW=''
    CYAN=''
    BOLD=''
    DIM=''
    RESET=''
fi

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

SUITE_START=$(date +%s%3N)
source "${ROOT_DIR}/scripts/test_backends.sh"
OBJECT_TEST="${ABYSS_TEST_OBJECT}"
SHARED_BACKENDS=C+VM
NATIVE_BACKENDS=C
if [[ "${OBJECT_TEST}" == true ]]; then
    SHARED_BACKENDS+=+ELF
    NATIVE_BACKENDS+=+ELF
fi
JIT_LEVELS=(-O0 -O2)
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    SHARED_BACKENDS+=+JIT
    NATIVE_BACKENDS+=+JIT
    if [[ "${FULL_TEST}" == true ]]; then JIT_LEVELS=(-O0 -O1 -O2 -O3); fi
else
    printf '  SKIP JIT (requires a native Linux x86-64 compiler)\n'
fi

match_diagnostic() {
    local log=$1
    local expected=$2
    shift 2
    [[ -s "${expected}" ]] || return 1
    local status=0
    "$@" > "${log}" 2>&1 || status=$?
    if [[ ${status} -ne 1 ]]; then
        printf 'Expected exit status 1, got %s\n' "${status}"
        return 1
    fi
    local pattern
    while IFS= read -r pattern || [[ -n "${pattern}" ]]; do
        grep -Fq -- "${pattern}" "${log}" || return 1
    done < "${expected}"
}

echo -e "${CYAN}========================================================================${RESET}"
echo -e "${BOLD}   ABYSS TEST RUNNER${RESET}  ${DIM}(Backend: ${C_COMPILER} | Target: $(basename "${COMPILER}"))${RESET}"
echo -e "${CYAN}========================================================================${RESET}"

if [[ "${FULL_TEST}" == true && -z "${FILTER}" ]]; then
    FP_START=$(date +%s%3N)
    SELF_HOST_DIR="${WORK_DIR}/self_host"
    mkdir -p "${SELF_HOST_DIR}"
    if ! timeout 60s "${COMPILER}" b "${ROOT_DIR}/compiler/main.a" "${SELF_HOST_DIR}/stage1.c" > "${SELF_HOST_DIR}/stage1_compile.log" 2>&1; then
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}stage 1 compilation failed${RESET}\n" "fixed_point_verification"
        cat "${SELF_HOST_DIR}/stage1_compile.log"
        exit 1
    fi
    if ! "${CC:-gcc}" -std=gnu99 -D_POSIX_C_SOURCE=200809L -O2 "${SELF_HOST_DIR}/stage1.c" -o "${SELF_HOST_DIR}/stage1_bin" > "${SELF_HOST_DIR}/stage1_c.log" 2>&1; then
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}stage 1 C build failed${RESET}\n" "fixed_point_verification"
        cat "${SELF_HOST_DIR}/stage1_c.log"
        exit 1
    fi
    if ! timeout 60s "${SELF_HOST_DIR}/stage1_bin" b "${ROOT_DIR}/compiler/main.a" "${SELF_HOST_DIR}/stage2.c" > "${SELF_HOST_DIR}/stage2_compile.log" 2>&1; then
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}stage 2 self-hosting failed${RESET}\n" "fixed_point_verification"
        cat "${SELF_HOST_DIR}/stage2_compile.log"
        exit 1
    fi
    if ! grep -q '^b1: ;$' "${SELF_HOST_DIR}/stage2.c"; then
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}Keel blocks were not emitted${RESET}\n" "fixed_point_verification"
        exit 1
    fi
    if ! cmp -s "${SELF_HOST_DIR}/stage1.c" "${SELF_HOST_DIR}/stage2.c"; then
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}stage 1 and 2 outputs diverge${RESET}\n" "fixed_point_verification"
        diff -u "${SELF_HOST_DIR}/stage1.c" "${SELF_HOST_DIR}/stage2.c" | head -n 30
        exit 1
    fi
    FP_END=$(date +%s%3N)
    FP_MS=$((FP_END - FP_START))
    printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[Fixed-Point]${RESET} ${DIM}(%sms)${RESET}\n" "compiler_self_hosting" "${FP_MS}"
fi

while IFS= read -r TEST_FILE; do
    if [[ ("${TEST_FILE}" != tests/errors/* && ! "${TEST_FILE}" =~ ^tests/[^/]+\.a$) ]]; then
        continue
    fi
    TEST_NAME=$(basename "${TEST_FILE}" .a)
    if [[ -n "${FILTER}" && "${TEST_FILE}" != *"${FILTER}"* ]]; then
        continue
    fi
    TOTAL=$((TOTAL + 1))
    CASE_DIR="${WORK_DIR}/${TEST_NAME}"
    mkdir -p "${CASE_DIR}"
    CASE_START=$(date +%s%3N)

    if [[ "${TEST_FILE}" == tests/errors/* ]]; then
        C_OUT="${CASE_DIR}/out.c"
        C_LOG="${CASE_DIR}/c_compile.log"
        if timeout 30s "${COMPILER}" b "${TEST_FILE}" "${C_OUT}" > "${C_LOG}" 2>&1; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[C] invalid program accepted${RESET}\n" "${TEST_NAME}"
            FAILED=$((FAILED + 1))
            continue
        else
            STATUS=$?
        fi
        if [[ ${STATUS} -ne 1 || -e "${C_OUT}" ]]; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[C] crash or emitted C (status ${STATUS})${RESET}\n" "${TEST_NAME}"
            cat "${C_LOG}"
            FAILED=$((FAILED + 1))
            continue
        fi
        if [[ ! -f "${TEST_FILE%.a}.err" ]]; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[C] missing expected diagnostic${RESET}\n" "${TEST_NAME}"
            FAILED=$((FAILED + 1))
            continue
        fi
        MATCHED=true
        while IFS= read -r PATTERN; do
            if ! grep -Fq -- "${PATTERN}" "${C_LOG}"; then
                MATCHED=false
            fi
        done < "${TEST_FILE%.a}.err"
        if [[ "${MATCHED}" != true ]]; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[C] diagnostic mismatch${RESET}\n" "${TEST_NAME}"
            cat "${C_LOG}"
            FAILED=$((FAILED + 1))
            continue
        fi

        VM_LOG="${CASE_DIR}/vm_compile.log"
        if timeout 30s "${COMPILER}" r "${TEST_FILE}" > "${VM_LOG}" 2>&1; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[VM] invalid program accepted${RESET}\n" "${TEST_NAME}"
            FAILED=$((FAILED + 1))
            continue
        else
            VM_STATUS=$?
        fi
        if [[ ${VM_STATUS} -ne 1 ]]; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[VM] crash or timeout (status ${VM_STATUS})${RESET}\n" "${TEST_NAME}"
            cat "${VM_LOG}"
            FAILED=$((FAILED + 1))
            continue
        fi
        VM_MATCHED=true
        while IFS= read -r PATTERN; do
            if ! grep -Fq -- "${PATTERN}" "${VM_LOG}"; then
                VM_MATCHED=false
            fi
        done < "${TEST_FILE%.a}.err"
        if [[ "${VM_MATCHED}" != true ]]; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[VM] diagnostic mismatch${RESET}\n" "${TEST_NAME}"
            cat "${VM_LOG}"
            FAILED=$((FAILED + 1))
            continue
        fi
        if [[ "${OBJECT_TEST}" == true ]]; then
            OBJECT_FILE="${CASE_DIR}/out.o"
            OBJECT_LOG="${CASE_DIR}/object_compile.log"
            OBJECT_STATUS=0
            timeout 30s "${COMPILER}" b --emit-obj --hosted "${TEST_FILE}" "${OBJECT_FILE}" > "${OBJECT_LOG}" 2>&1 || OBJECT_STATUS=$?
            OBJECT_MATCHED=true
            while IFS= read -r PATTERN; do
                if ! grep -Fq -- "${PATTERN}" "${OBJECT_LOG}"; then
                    OBJECT_MATCHED=false
                fi
            done < "${TEST_FILE%.a}.err"
            if [[ ${OBJECT_STATUS} -ne 1 || -e "${OBJECT_FILE}" || "${OBJECT_MATCHED}" != true ]]; then
                printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[ELF] diagnostic mismatch (status %s)${RESET}\n" "${TEST_NAME}" "${OBJECT_STATUS}"
                cat "${OBJECT_LOG}"
                FAILED=$((FAILED + 1))
                continue
            fi
        fi
        if [[ "${ABYSS_TEST_JIT}" == true ]]; then
            JIT_LOG="${CASE_DIR}/jit_compile.log"
            if ! match_diagnostic "${JIT_LOG}" "${TEST_FILE%.a}.err" jit_run "${COMPILER}" "${TEST_FILE}"; then
                printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[JIT] diagnostic mismatch${RESET}\n" "${TEST_NAME}"
                cat "${JIT_LOG}"
                FAILED=$((FAILED + 1))
                continue
            fi
        fi
        CASE_END=$(date +%s%3N)
        CASE_MS=$((CASE_END - CASE_START))
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[Errors: %s]${RESET} ${DIM}(%sms)${RESET}\n" "${TEST_NAME}" "${SHARED_BACKENDS}" "${CASE_MS}"
    else
        C_OUT="${CASE_DIR}/out.c"
        C_LOG="${CASE_DIR}/c_compile.log"
        INPUT="${TEST_FILE%.a}.in"
        if [[ ! -f "${INPUT}" ]]; then INPUT=/dev/null; fi
        if ! timeout 30s "${COMPILER}" b "${TEST_FILE}" "${C_OUT}" > "${C_LOG}" 2>&1; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[C] Abyss compilation error${RESET}\n" "${TEST_NAME}"
            cat "${C_LOG}"
            FAILED=$((FAILED + 1))
            continue
        fi
        if [[ ! -s "${C_OUT}" ]]; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[C] compiler emitted empty C${RESET}\n" "${TEST_NAME}"
            FAILED=$((FAILED + 1))
            continue
        fi
        if ! "${C_COMPILER}" ${C_FLAGS} "${C_OUT}" -o "${CASE_DIR}/c_program" > "${CASE_DIR}/c_build.log" 2>&1; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[C] C backend build error${RESET}\n" "${TEST_NAME}"
            cat "${CASE_DIR}/c_build.log"
            FAILED=$((FAILED + 1))
            continue
        fi
        if ! timeout 5s "${CASE_DIR}/c_program" < "${INPUT}" > "${CASE_DIR}/c_actual.out" 2> "${CASE_DIR}/c_runtime.log"; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[C] runtime error${RESET}\n" "${TEST_NAME}"
            cat "${CASE_DIR}/c_runtime.log"
            FAILED=$((FAILED + 1))
            continue
        fi
        if [[ ! -f "${TEST_FILE%.a}.out" ]]; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}missing .out snapshot${RESET}\n" "${TEST_NAME}"
            FAILED=$((FAILED + 1))
            continue
        fi
        if ! diff --strip-trailing-cr -u "${TEST_FILE%.a}.out" "${CASE_DIR}/c_actual.out" > "${CASE_DIR}/c_diff.log"; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[C] output mismatch${RESET}\n" "${TEST_NAME}"
            cat "${CASE_DIR}/c_diff.log"
            FAILED=$((FAILED + 1))
            continue
        fi

        VM_OUT="${CASE_DIR}/vm_actual.out"
        VM_LOG="${CASE_DIR}/vm_runtime.log"
        if ! timeout 10s "${COMPILER}" r "${TEST_FILE}" < "${INPUT}" > "${VM_OUT}" 2> "${VM_LOG}"; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[VM] execution failed${RESET}\n" "${TEST_NAME}"
            cat "${VM_LOG}"
            FAILED=$((FAILED + 1))
            continue
        fi
        if ! diff --strip-trailing-cr -u "${TEST_FILE%.a}.out" "${VM_OUT}" > "${CASE_DIR}/vm_diff.log"; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[VM] output mismatch${RESET}\n" "${TEST_NAME}"
            cat "${CASE_DIR}/vm_diff.log"
            FAILED=$((FAILED + 1))
            continue
        fi
        if ! diff --strip-trailing-cr -u "${CASE_DIR}/c_actual.out" "${VM_OUT}" > "${CASE_DIR}/c_vm_diff.log"; then
            printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}C and VM output diverge${RESET}\n" "${TEST_NAME}"
            cat "${CASE_DIR}/c_vm_diff.log"
            FAILED=$((FAILED + 1))
            continue
        fi
        if [[ "${OBJECT_TEST}" == true ]]; then
            OBJECT_LOG="${CASE_DIR}/object.log"
            OBJECT_OUT="${CASE_DIR}/object_actual.out"
            if ! {
                timeout 30s "${COMPILER}" b --emit-obj --hosted "${TEST_FILE}" "${CASE_DIR}/out.o" &&
                bash "${ROOT_DIR}/scripts/link_object.sh" "${CASE_DIR}/out.o" -o "${CASE_DIR}/object_program" &&
                timeout 5s "${CASE_DIR}/object_program" < "${INPUT}" > "${OBJECT_OUT}" &&
                diff --strip-trailing-cr -u "${TEST_FILE%.a}.out" "${OBJECT_OUT}"
            } > "${OBJECT_LOG}" 2>&1; then
                printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[ELF] compile, link, or execution failed${RESET}\n" "${TEST_NAME}"
                cat "${OBJECT_LOG}"
                FAILED=$((FAILED + 1))
                continue
            fi
        fi
        if [[ "${ABYSS_TEST_JIT}" == true ]]; then
            for level in "${JIT_LEVELS[@]}"; do
                JIT_OUT="${CASE_DIR}/jit_${level#-}.out"
                JIT_LOG="${CASE_DIR}/jit_${level#-}.log"
                if ! jit_run "${COMPILER}" "${level}" "${TEST_FILE}" < "${INPUT}" > "${JIT_OUT}" 2> "${JIT_LOG}" ||
                    ! diff --strip-trailing-cr -u "${TEST_FILE%.a}.out" "${JIT_OUT}" >> "${JIT_LOG}"; then
                    printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[JIT %s] execution or output mismatch${RESET}\n" "${TEST_NAME}" "${level}"
                    cat "${JIT_LOG}" "${JIT_OUT}"
                    FAILED=$((FAILED + 1))
                    continue 2
                fi
            done
        fi
        CASE_END=$(date +%s%3N)
        CASE_MS=$((CASE_END - CASE_START))
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[%s]${RESET} ${DIM}(%sms)${RESET}\n" "${TEST_NAME}" "${SHARED_BACKENDS}" "${CASE_MS}"
    fi
    PASSED=$((PASSED + 1))
done < <(find tests -type f -name '*.a' | sort)

if [[ -z "${FILTER}" || extern == *"${FILTER}"* ]]; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_c_abi.sh" "${COMPILER}"; then
        PASSED=$((PASSED + 1))
    else
        FAILED=$((FAILED + 1))
    fi
fi

if [[ -z "${FILTER}" || diagnostics == *"${FILTER}"* ]]; then
    TOTAL=$((TOTAL + 1))
    DIAGNOSTICS_LOG="${WORK_DIR}/diagnostics.log"
    DIAGNOSTICS_OUT="${WORK_DIR}/diagnostics.stdout"
    DIAGNOSTICS_STATUS=0
    NO_COLOR=1 timeout 30s "${COMPILER}" b tests/errors/diagnostics_multiple.a "${WORK_DIR}/diagnostics.c" \
        >"${DIAGNOSTICS_OUT}" 2>"${DIAGNOSTICS_LOG}" || DIAGNOSTICS_STATUS=$?
    if [[ ${DIAGNOSTICS_STATUS} -eq 1 && ! -s "${DIAGNOSTICS_OUT}" &&
        ! -e "${WORK_DIR}/diagnostics.c" &&
        $(rg -c '^  ● (lex|syntax|type|import)( · |$)' "${DIAGNOSTICS_LOG}") -eq 7 ]] &&
        rg -q '^  │ +(\^|─+)' "${DIAGNOSTICS_LOG}" &&
        ! rg -qF $'\033' "${DIAGNOSTICS_LOG}"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[Diagnostics]${RESET}\n" "diagnostics_stderr_and_recovery"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${DIM}[Diagnostics]${RESET}\n" "diagnostics_stderr_and_recovery"
        cat "${DIAGNOSTICS_LOG}"
        FAILED=$((FAILED + 1))
    fi

    TOTAL=$((TOTAL + 1))
    DIAG_VERB_LOG="${WORK_DIR}/diagnostics_verbose.log"
    DIAG_VERB_OUT="${WORK_DIR}/diagnostics_verbose.stdout"
    DIAG_VERB_STATUS=0
    timeout 30s "${COMPILER}" b --verbose tests/errors/diagnostics_multiple.a "${WORK_DIR}/diagnostics_verbose.c" \
        >"${DIAG_VERB_OUT}" 2>"${DIAG_VERB_LOG}" || DIAG_VERB_STATUS=$?
    if [[ ${DIAG_VERB_STATUS} -eq 1 && ! -s "${DIAG_VERB_OUT}" &&
        ! -e "${WORK_DIR}/diagnostics_verbose.c" ]] &&
        rg -qx 'errors: 7' "${DIAG_VERB_LOG}" &&
        [[ $(rg -c '^\[[0-9]+\] (lex|syntax|type|import)(/mismatch)? ' "${DIAG_VERB_LOG}") -eq 7 ]] &&
        rg -q '^expected: bool$' "${DIAG_VERB_LOG}" &&
        rg -q '^actual: i32$' "${DIAG_VERB_LOG}" &&
        rg -q '^span: ' "${DIAG_VERB_LOG}" &&
        rg -q '^line: ' "${DIAG_VERB_LOG}" &&
        ! rg -qF $'\033' "${DIAG_VERB_LOG}"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[Diagnostics]${RESET}\n" "diagnostics_verbose"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${DIM}[Diagnostics]${RESET}\n" "diagnostics_verbose"
        cat "${DIAG_VERB_LOG}"
        FAILED=$((FAILED + 1))
    fi
fi

if [[ -z "${FILTER}" || fall == *"${FILTER}"* ]]; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_fall.sh" "${COMPILER}" "${C_COMPILER}" "${WORK_DIR}/fall"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[%s]${RESET}\n" "fall_source_location" "${SHARED_BACKENDS}"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[%s]${RESET}\n" "fall_source_location" "${SHARED_BACKENDS}"
        FAILED=$((FAILED + 1))
    fi
fi

if [[ -z "${FILTER}" || thread == *"${FILTER}"* ]]; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_threads.sh" "${COMPILER}" "${C_COMPILER}" "${WORK_DIR}/thread"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[%s]${RESET}\n" "thread_runtime" "${NATIVE_BACKENDS}"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${DIM}[%s]${RESET}\n" "thread_runtime" "${NATIVE_BACKENDS}"
        FAILED=$((FAILED + 1))
    fi
fi

if [[ -z "${FILTER}" || air == *"${FILTER}"* ]]; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_air.sh" "${COMPILER}" "${WORK_DIR}/air"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[AIR]${RESET}\n" "air_dump"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${DIM}[AIR]${RESET}\n" "air_dump"
        FAILED=$((FAILED + 1))
    fi
fi

if [[ "${OBJECT_TEST}" == true && ( -z "${FILTER}" || object == *"${FILTER}"* ) ]]; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_object.sh" "${COMPILER}" "${WORK_DIR}/object"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[ELF]${RESET}\n" "object_backend"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[ELF]${RESET}\n" "object_backend"
        FAILED=$((FAILED + 1))
    fi
fi

if [[ "${ABYSS_TEST_JIT}" == true && ( -z "${FILTER}" || jit == *"${FILTER}"* ) ]]; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_jit.sh" "${COMPILER}" "${WORK_DIR}/jit"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[JIT]${RESET}\n" "jit_backend"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[JIT]${RESET}\n" "jit_backend"
        printf '  JIT artifacts: %s\n' "${WORK_DIR}/jit"
        FAILED=$((FAILED + 1))
    fi
fi

if [[ "${ABYSS_TEST_WINE:-false}" != true && ( -z "${FILTER}" || profile == *"${FILTER}"* ) ]] &&
    command -v python3 >/dev/null; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_profile.sh" "${COMPILER}" "${WORK_DIR}/profile"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[CLI]${RESET}\n" "compiler_profile_and_benchmark"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${DIM}[CLI]${RESET}\n" "compiler_profile_and_benchmark"
        FAILED=$((FAILED + 1))
    fi
fi

if [[ -z "${FILTER}" || compiler_cli == *"${FILTER}"* ]]; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_compiler_cli.sh" "${COMPILER}" "${WORK_DIR}/cli"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[CLI]${RESET}\n" "compiler_cli"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[CLI]${RESET}\n" "compiler_cli"
        printf '  CLI artifacts: %s\n' "${WORK_DIR}/cli"
        FAILED=$((FAILED + 1))
    fi
fi

if [[ -z "${FILTER}" || module_visibility == *"${FILTER}"* ]]; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_visibility.sh" "${COMPILER}" "${WORK_DIR}/visibility"; then
        printf "  ${GREEN}✔ PASS${RESET}  %-36s ${DIM}[Visibility]${RESET}\n" "module_visibility"
        PASSED=$((PASSED + 1))
    else
        printf "  ${RED}✘ FAIL${RESET}  %-36s ${RED}[Visibility]${RESET}\n" "module_visibility"
        printf '  Visibility artifacts: %s\n' "${WORK_DIR}/visibility"
        FAILED=$((FAILED + 1))
    fi
fi

if [[ "${ABYSS_TEST_WINE:-false}" != true && ( "${FILTER}" == abyssls || ( -z "${FILTER}" && "${FULL_TEST}" == true ) ) ]]; then
    TOTAL=$((TOTAL + 1))
    if bash "${ROOT_DIR}/scripts/test_abyssls.sh" "${COMPILER}"; then
        PASSED=$((PASSED + 1))
    else
        FAILED=$((FAILED + 1))
    fi
fi

if [[ ${TOTAL} -eq 0 ]]; then
    echo -e "${YELLOW}No tests matched: ${FILTER}${RESET}"
    exit 1
fi

if [[ -z "${FILTER}" ]]; then
    bash "${ROOT_DIR}/scripts/test_type_storage.sh" "${COMPILER}"
    bash "${ROOT_DIR}/scripts/test_lexer.sh" "${COMPILER}"
    bash "${ROOT_DIR}/scripts/test_pods.sh" "${COMPILER}"
    if [[ "${FULL_TEST}" == true ]]; then
        if [[ "${ABYSS_TEST_WINE:-false}" != true ]]; then
            bash "${ROOT_DIR}/scripts/test_sonar.sh" "${COMPILER}"
        fi
        bash "${ROOT_DIR}/scripts/test_reflection_codegen.sh" "${COMPILER}"
        bash "${ROOT_DIR}/scripts/test_targets.sh" "${COMPILER}"
        bash "${ROOT_DIR}/scripts/test_standalone.sh" "${COMPILER}"
        bash "${ROOT_DIR}/scripts/test_cli_embedding.sh" "${COMPILER}"
    fi
fi

SUITE_END=$(date +%s%3N)
TOTAL_MS=$((SUITE_END - SUITE_START))
TOTAL_SEC=$(awk "BEGIN {printf \"%.2f\", ${TOTAL_MS}/1000}")

echo -e "\n${CYAN}========================================================================${RESET}"
echo -e "${BOLD}   TEST RUNNER SUMMARY${RESET}"
echo -e "${CYAN}========================================================================${RESET}"
echo -e "  Backend:    ${CYAN}${C_COMPILER}${RESET} ${DIM}(${C_FLAGS})${RESET}"
echo -e "  Duration:   ${BOLD}${TOTAL_SEC}s${RESET} ${DIM}(${TOTAL_MS}ms)${RESET}"
if [[ ${FAILED} -eq 0 ]]; then
    echo -e "  Status:     ${GREEN}✔ ALL ${PASSED} TESTS PASSED${RESET} ${DIM}(0 failures)${RESET}"
else
    echo -e "  Status:     ${RED}✘ ${FAILED} FAILED${RESET}, ${GREEN}${PASSED} passed${RESET} (${TOTAL} total)"
fi
echo -e "  Artifacts:  ${DIM}${WORK_DIR}${RESET}"
echo -e "${CYAN}========================================================================${RESET}"

[[ ${FAILED} -eq 0 ]]
