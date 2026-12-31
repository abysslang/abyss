#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPILER="$(realpath "$1")"
mkdir -p "$(dirname "$2")"
OUTPUT="$(realpath "$2")"
cd "${ROOT_DIR}"
export ABYSS_DEV="${ROOT_DIR}"

WORK_DIR=$(mktemp -d)
trap 'rm -rf "${WORK_DIR}"' EXIT

build_bridge() {
    local revision="$1"
    local label="$2"
    local bridge_dir="${WORK_DIR}/${label}"
    mkdir -p "${bridge_dir}"
    if ! git -C "${ROOT_DIR}" archive "${revision}" compiler pods scripts | tar -x -C "${bridge_dir}"; then
        printf 'This seed lacks %s support. Use a newer compiler or a checkout containing %s.\n' "${label}" "${revision}" >&2
        exit 1
    fi
    GIT_DIR="$(git rev-parse --absolute-git-dir)" GIT_WORK_TREE="${bridge_dir}" bash "${bridge_dir}/scripts/seed_compile.sh" "${COMPILER}" "${bridge_dir}/bootstrap.c"
    if command -v tcc >/dev/null 2>&1; then
        tcc -std=c99 -D_POSIX_C_SOURCE=200809L "${bridge_dir}/bootstrap.c" -o "${bridge_dir}/abyssc"
    else
        "${CC:-cc}" -std=gnu99 -D_POSIX_C_SOURCE=200809L -O0 "${bridge_dir}/bootstrap.c" -o "${bridge_dir}/abyssc"
    fi
    COMPILER="${bridge_dir}/abyssc"
}

probe_in() {
    local dev="$1"
    shift
    printf '%s\n' "$@" > "$WORK_DIR/probe.a"
    (cd "$WORK_DIR" && ABYSS_DEV="$dev" "$COMPILER" "$WORK_DIR/probe.a" "$WORK_DIR/probe.c") > "$WORK_DIR/probe.log" 2>&1
}

if ! probe_in "${ROOT_DIR}" 'main :: fn() {' '    a := List(i32).new(alloc.os_handle())' '    a.destroy()' '}'; then
    build_bridge 0f6af67a7f55446347b9e7ee2ab29b61b8e3f22f dyn-alloc
fi
"$COMPILER" compiler/main.a "$OUTPUT"
