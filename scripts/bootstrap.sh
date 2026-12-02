#!/usr/bin/env bash
set -euo pipefail

ROUNDS=${1:-5}

if [[ ! "${ROUNDS}" =~ ^[0-9]+$ ]] || [ "${ROUNDS}" -lt 3 ]; then
    echo "[ERROR] Bootstrap testing requires at least 3 rounds."
    exit 1
fi

GREEN='\033[1;32m'
RED='\033[1;31m'
CYAN='\033[1;36m'
YELLOW='\033[1;33m'
RESET='\033[0m'

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SEED_COMPILER="${ABYSS_COMPILER:-${ROOT_DIR}/abyssc}"
source "$(dirname "${BASH_SOURCE[0]}")/test_backends.sh"

GCC_FLAGS="-std=gnu99 -D_POSIX_C_SOURCE=200809L -O2"

echo -e "${CYAN}====================================================${RESET}"
echo -e "${CYAN}        ABYSS COMPILER BOOTSTRAP STABILITY TEST     ${RESET}"
echo -e "${CYAN}====================================================${RESET}"

if [ ! -f "${SEED_COMPILER}" ]; then
    echo -e "${RED}[ERROR] Seed compiler '${SEED_COMPILER}' not found!${RESET}"
    exit 1
fi

cd "${ROOT_DIR}"
export ABYSS_DEV="${ROOT_DIR}"
mkdir -p "${ROOT_DIR}/tmp"
WORK_DIR=$(mktemp -d "${ROOT_DIR}/tmp/bootstrap_test.XXXXXX")

CURRENT_COMPILER="${SEED_COMPILER}"
PREV_C_HASH=""
FIXED_POINT_REACHED=false

for i in $(seq 1 "${ROUNDS}"); do
    echo -e "\n${YELLOW}>>> [Round ${i}/${ROUNDS}] Compiling compiler with: $(basename "${CURRENT_COMPILER}")...${RESET}"

    OUT_C="${WORK_DIR}/gen_${i}.c"
    if [ "${i}" -eq 1 ]; then
        COMMAND=(bash "${ROOT_DIR}/scripts/seed_compile.sh" "${CURRENT_COMPILER}" "${OUT_C}")
    else
        COMMAND=("${CURRENT_COMPILER}" "${ROOT_DIR}/compiler/main.a" "${OUT_C}")
    fi
    if ! "${COMMAND[@]}"; then
        if [ "${i}" -eq 1 ]; then
            echo -e "${RED}[FAIL] Seed compiler failed to compile Generation 1!${RESET}"
        else
            echo -e "${RED}[FAIL] Generation $((i-1)) compiler crashed while compiling Generation ${i} (self-hosting regression)!${RESET}"
        fi
        exit 1
    fi

    if [ ! -s "${OUT_C}" ]; then
        echo -e "${RED}[FAIL] Generation ${i} did not produce '${OUT_C}' or file is empty!${RESET}"
        exit 1
    fi

    GEN_C="${WORK_DIR}/gen_${i}.c"

    GEN_BIN="${WORK_DIR}/abyss_gen_${i}"
    echo -e "    Compiling C output..."
    if ! "${CC:-gcc}" ${GCC_FLAGS} "${GEN_C}" -o "${GEN_BIN}"; then
        echo -e "${RED}[FAIL] C compilation failed for Generation ${i}!${RESET}"
        exit 1
    fi

    CURR_C_HASH=$(sha256sum "${GEN_C}" | awk '{print $1}')
    echo -e "    Gen ${i} C Hash: ${CYAN}${CURR_C_HASH}${RESET}"

    if [ -n "${PREV_C_HASH}" ]; then
        if [ "${CURR_C_HASH}" == "${PREV_C_HASH}" ]; then
            echo -e "    ${GREEN}✔ C output is BIT-IDENTICAL to Generation $((i-1))!${RESET}"
            FIXED_POINT_REACHED=true
        else
            if [ "${i}" -gt 2 ]; then
                echo -e "    ${RED}✘ Divergence detected! Gen ${i} differs from Gen $((i-1))!${RESET}"
                echo -e "    Diff summary:"
                diff -u "${WORK_DIR}/gen_$((i-1)).c" "${GEN_C}" | head -n 20 || true
                exit 1
            else
                echo -e "    ${YELLOW}ℹ Transitioning from Seed to Self-Hosted code generation.${RESET}"
            fi
        fi
    fi

    PREV_C_HASH="${CURR_C_HASH}"
    CURRENT_COMPILER="${GEN_BIN}"
done

if ! "${CURRENT_COMPILER}" "${ROOT_DIR}/compiler/main.a" "${WORK_DIR}/final.c"; then
    echo -e "${RED}[FAIL] Final compiler crashed!${RESET}"
    exit 1
fi

if ! cmp -s "${WORK_DIR}/final.c" "${WORK_DIR}/gen_${ROUNDS}.c"; then
    echo -e "${RED}[FAIL] Final compiler output diverged!${RESET}"
    exit 1
fi

export ABYSS_TEST_FULL=true
TEST_COMPILER="${CURRENT_COMPILER}"
if [[ "$(uname -sm)" == "Linux x86_64" ]]; then
    echo -e "\n${CYAN}Verifying the ELF object bootstrap...${RESET}"
    NATIVE_COMPILER="${CURRENT_COMPILER}"
    PREV_OBJECT=""
    for round in $(seq 1 "${ROUNDS}"); do
        object="${WORK_DIR}/native_${round}.o"
        binary="${WORK_DIR}/abyss_native_${round}"
        timeout 90s "${NATIVE_COMPILER}" b --emit-obj --hosted "${ROOT_DIR}/compiler/main.a" "${object}"
        bash "${ROOT_DIR}/scripts/link_object.sh" "${object}" -o "${binary}"
        if [[ -n "${PREV_OBJECT}" ]] && ! cmp -s "${PREV_OBJECT}" "${object}"; then
            echo "[FAIL] ELF object diverged at generation ${round}"
            exit 1
        fi
        printf '    ELF generation %s: ' "${round}"
        sha256sum "${object}"
        PREV_OBJECT="${object}"
        NATIVE_COMPILER="${binary}"
    done
    timeout 90s "${NATIVE_COMPILER}" b --emit-obj --hosted "${ROOT_DIR}/compiler/main.a" "${WORK_DIR}/final.o"
    cmp "${PREV_OBJECT}" "${WORK_DIR}/final.o"
    TEST_COMPILER="${NATIVE_COMPILER}"
    echo "ELF fixed point verified."
fi
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    for level in -O0 -O2; do
        jit_run "${TEST_COMPILER}" "${level}" "${ROOT_DIR}/compiler/main.a" -- b \
            "${ROOT_DIR}/compiler/main.a" "${WORK_DIR}/jit-${level#-}.c"
        cmp "${WORK_DIR}/final.c" "${WORK_DIR}/jit-${level#-}.c"
        jit_run "${TEST_COMPILER}" "${level}" "${ROOT_DIR}/compiler/main.a" -- b --emit-obj --hosted \
            "${ROOT_DIR}/compiler/main.a" "${WORK_DIR}/jit-${level#-}.o"
        cmp "${WORK_DIR}/final.o" "${WORK_DIR}/jit-${level#-}.o"
    done
    echo "JIT self-hosting verified against the C and ELF fixed points."
fi
bash "${ROOT_DIR}/scripts/test_compiler.sh" "${TEST_COMPILER}"

echo -e "\n${CYAN}====================================================${RESET}"
if [ "${FIXED_POINT_REACHED}" = true ]; then
    echo -e "${GREEN}SUCCESS: Fixed-point bootstrap verified across generations!${RESET}"
    echo -e "Artifacts kept safe inside: ${WORK_DIR}"
    if [ "${PROMOTE:-false}" = "true" ]; then
        cp "${ROOT_DIR}/abyssc" "${ROOT_DIR}/tmp/abyssc.bak" 2>/dev/null || true
        cp "${WORK_DIR}/abyss_gen_${ROUNDS}" "${ROOT_DIR}/abyssc"
        chmod +x "${ROOT_DIR}/abyssc"
        echo -e "${GREEN}✔ Successfully promoted verified Generation ${ROUNDS} compiler to ./abyssc!${RESET}"
    else
        echo -e "To promote the verified compiler, run:"
        echo -e "  ${YELLOW}./abyss promote ${ROUNDS}${RESET}"
    fi
else
    echo -e "${RED}[FAIL] Completed rounds without reaching a stable fixed-point.${RESET}"
    exit 1
fi
echo -e "${CYAN}====================================================${RESET}"
