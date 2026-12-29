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

archive_pods() {
    local revision="$1"
    local dest="$WORK_DIR/era-$2"
    mkdir -p "$dest"
    git -C "${ROOT_DIR}" archive "${revision}" pods | tar -x -C "$dest"
    printf '%s\n' "$dest"
}

if ! probe_in "${ROOT_DIR}" 'true :: 1 == 1' 'main :: fn() { _ := true }'; then
    era2="$(archive_pods 91c35ab865546fb862605152ee0878b28610f097 era2)"
    if ! probe_in "${era2}" 'main :: fn() { for cmpt .(_, _) in struct {} {} }'; then
        era1="$(archive_pods bc32ddd922d1a039134edfb8a45a7a8cc4ebb650 era1)"
        if ! probe_in "${era1}" 'main :: fn() { for cmpt i in 1 { _ := i } }'; then
            build_bridge 8008326f177f684a2768f608366051ea7425945d typed-loops
        fi
        build_bridge bc32ddd922d1a039134edfb8a45a7a8cc4ebb650 compiler-services
        build_bridge 91c35ab865546fb862605152ee0878b28610f097 field-loops
    fi
    bridge_dir="${WORK_DIR}/bool-prelude"
    mkdir -p "${bridge_dir}"
    tar -C "${ROOT_DIR}" --exclude=.abyss --exclude=.vendor --exclude=node_modules -cf - compiler pods | tar -xf - -C "${bridge_dir}"
    sed -e '/^true :: 1 == 1$/d' -e '/^false :: 1 != 1$/d' \
        "${ROOT_DIR}/pods/core/prelude.a" > "${bridge_dir}/pods/core/prelude.a"
    (cd "${bridge_dir}" && ABYSS_DEV="${bridge_dir}" "${COMPILER}" compiler/main.a "${bridge_dir}/bootstrap.c")
    if command -v tcc >/dev/null 2>&1; then
        tcc -std=c99 -D_POSIX_C_SOURCE=200809L "${bridge_dir}/bootstrap.c" -o "${bridge_dir}/abyssc"
    else
        "${CC:-cc}" -std=gnu99 -D_POSIX_C_SOURCE=200809L -O0 "${bridge_dir}/bootstrap.c" -o "${bridge_dir}/abyssc"
    fi
    COMPILER="${bridge_dir}/abyssc"
fi
"$COMPILER" compiler/main.a "$OUTPUT"
