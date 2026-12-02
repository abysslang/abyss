#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
compiler=$1
shift
source "${root}/scripts/test_backends.sh"
args=(--map "json=${root}/pods/json/json" "${root}/pods/sonar/test_sonar.a" -- "$@")
export ABYSS_DEV="${root}"
timeout -k 5s 30s "${compiler}" r --interp "${args[@]}"
if [[ "${ABYSS_TEST_JIT}" == true ]]; then
    jit_run "${compiler}" -O2 "${args[@]}"
fi
