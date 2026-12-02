#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
compiler=$1
shift
compiler=$(realpath "$compiler")
source "${root}/scripts/test_backends.sh"
args=(--map "json=${root}/pods/json/json" "${root}/pods/sonar/test_sonar.a" -- "$@")
export ABYSS_DEV="${root}"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
(
    cd "$work"
    timeout -k 5s 30s "${compiler}" r --interp "${args[@]}"
    if [[ "${ABYSS_TEST_JIT}" == true ]]; then
        jit_run "${compiler}" -O2 "${args[@]}"
    fi
)
if [[ "${ABYSS_TEST_WINE:-false}" != true ]]; then
    "${compiler}" b --map "json=${root}/pods/json/json" "${root}/pods/sonar/main.a" "$work/sonar.c"
    gcc -std=gnu99 -D_POSIX_C_SOURCE=200809L -Wno-builtin-declaration-mismatch -O2 "$work/sonar.c" -o "$work/sonar"
    bash "${root}/scripts/test_sonar_cli.sh" "$work/sonar" "$compiler" "$work"
fi
