#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPILER="$(realpath "${1}")"
source "${ROOT_DIR}/scripts/build_host_tool.sh"
cd "${ROOT_DIR}"
export ABYSS_DEV="${ROOT_DIR}"
BUILD_DIR="$(mktemp -d "${ROOT_DIR}/tmp/abyssls-test.XXXXXX")"
trap 'rm -rf -- "${BUILD_DIR}"' EXIT
build_host_tool "${COMPILER}" "${ROOT_DIR}/pods/abyssls/main.a" "${BUILD_DIR}/abyssls" -O2
python3 "${ROOT_DIR}/scripts/test_abyssls.py" "${BUILD_DIR}/abyssls" "${COMPILER}"
printf 'PASS  Abyss language server protocol\n'
