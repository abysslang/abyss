#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPILER="$(realpath "$1")"
mkdir -p "$(dirname "$2")"
OUTPUT="$(realpath "$2")"
cd "${ROOT_DIR}"
export ABYSS_DEV="${ROOT_DIR}"

WORK_DIR=$(mktemp -d "$(dirname "${OUTPUT}")/seed-bridge.XXXXXX")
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
    bash "${bridge_dir}/scripts/seed_compile.sh" "${COMPILER}" "${bridge_dir}/bootstrap.c"
    if command -v tcc >/dev/null 2>&1; then
        tcc -std=c99 -D_POSIX_C_SOURCE=200809L "${bridge_dir}/bootstrap.c" -o "${bridge_dir}/abyssc"
    else
        "${CC:-cc}" -std=gnu99 -D_POSIX_C_SOURCE=200809L -O0 "${bridge_dir}/bootstrap.c" -o "${bridge_dir}/abyssc"
    fi
    COMPILER="${bridge_dir}/abyssc"
}

if ! "${COMPILER}" --version 2>/dev/null | grep -qx 'abyssc target-aware'; then
    build_bridge ec958cf93edcd0c877177f52286ee8cdace6f1d8 target
fi
STAGE="${WORK_DIR}/legacy"
stage_sources() {
    mkdir -p "${STAGE}/pods"
    cp -R compiler "${STAGE}/compiler"
    cp -R pods/core pods/std pods/keel "${STAGE}/pods/"
    if [ -d pods/cli ]; then
        cp -R pods/cli "${STAGE}/pods/"
    fi
    export ABYSS_DEV="${STAGE}"
    cd "${STAGE}"
}

printf '%s\n' 'E :: enum { a }' 'main :: fn() i32 { match E.a { .a { 0 } } }' > "${WORK_DIR}/probe.a"
if ! "${COMPILER}" "${WORK_DIR}/probe.a" "${WORK_DIR}/probe.c" > "${WORK_DIR}/probe.log" 2>&1; then
    stage_sources
    find compiler pods -name '*.a' -exec sed -E -i '/^[[:space:]]*\.[[:alnum:]_]+(,[[:space:]]*\.[[:alnum:]_]+)*[[:space:]]*\{/s/(^[[:space:]]*|,[[:space:]]*)\.([[:alnum:]_]+)/\1\2/g' {} +
fi
printf '%s\n' 'main :: fn() i32 { S :: struct { f :: fn(self &Self) i32 { 0 } }, if @has_method(S, "f") { 0 } else { 1 } }' > "${WORK_DIR}/probe_has_method.a"
if ! "${COMPILER}" "${WORK_DIR}/probe_has_method.a" "${WORK_DIR}/probe_has_method.c" > "${WORK_DIR}/probe.log" 2>&1; then
    build_bridge 1dfa74584bc148f47fc3bc15f33149c22d1afb39 reflection
fi

printf '%s\n' 'f :: fn(x unit) unit { ret .() }' 'main :: fn() i32 { f(.()), 0 }' > "${WORK_DIR}/probe_unit.a"
if ! "${COMPILER}" "${WORK_DIR}/probe_unit.a" "${WORK_DIR}/probe_unit.c" > "${WORK_DIR}/probe.log" 2>&1; then
    build_bridge 14f6eda97dcda9c943556c5f07dd27087704b82b unit
    export ABYSS_DEV="${ROOT_DIR}"
    cd "${ROOT_DIR}"
fi

printf '%s\n' 'main :: fn() i32 { if false { undefined_name } else { 0 } }' > "${WORK_DIR}/probe_prune.a"
if ! "${COMPILER}" "${WORK_DIR}/probe_prune.a" "${WORK_DIR}/probe_prune.c" > "${WORK_DIR}/probe.log" 2>&1; then
    build_bridge 1b1d8371c9a094ea12cd3b6a9715a9fc8a828f7d pruning
    export ABYSS_DEV="${ROOT_DIR}"
    cd "${ROOT_DIR}"
fi

printf '%s\n' 'realpath :: extern fn(path &u8, resolved &u8) &u8' 'main :: fn() i32 { buf: [4096]u8, if realpath(c".", &buf[0]) != (0 as &u8) { 0 } else { 1 } }' > "${WORK_DIR}/probe_realpath.a"
if "${COMPILER}" "${WORK_DIR}/probe_realpath.a" "${WORK_DIR}/probe_realpath.c" > "${WORK_DIR}/probe.log" 2>&1; then
    if grep -qE '^uint8_t\* realpath\(' "${WORK_DIR}/probe_realpath.c"; then
        build_bridge cf2af6bfc375398a77fa09360f32dc0cf7cf393d realpath
        export ABYSS_DEV="${ROOT_DIR}"
        cd "${ROOT_DIR}"
    fi
fi

printf '%s\n' 'main :: fn() i32 { .(a, b) := .(1, 2), a + b }' > "${WORK_DIR}/probe.a"
if ! "${COMPILER}" "${WORK_DIR}/probe.a" "${WORK_DIR}/probe.c" > "${WORK_DIR}/probe.log" 2>&1; then
    if [[ "${ABYSS_DEV}" == "${ROOT_DIR}" ]]; then stage_sources; fi
    find compiler pods -name '*.a' -exec sed -E -i 's/^([[:space:]]*)\.\(([^()]*)\)([[:space:]]*:=)/\1(\2)\3/' {} +
fi

legacy_tuples=true
legacy_functions=true
legacy_captures=true
printf '%s\n' 'main :: fn() i32 { @import("core").target.target.ptr_bits as i32 }' > "${WORK_DIR}/probe.a"
if "${COMPILER}" "${WORK_DIR}/probe.a" "${WORK_DIR}/probe.c" > "${WORK_DIR}/probe.log" 2>&1; then
    legacy_imports=false
    printf '%s\n' 'main :: fn() i32 { .(1, 2).0 }' > "${WORK_DIR}/probe.a"
    if "${COMPILER}" "${WORK_DIR}/probe.a" "${WORK_DIR}/probe.c" > "${WORK_DIR}/probe.log" 2>&1; then
        legacy_tuples=false
        printf '%s\n' 'Callback :: fn(i32) i32' 'main :: fn() i32 { @sizeof(Callback) as i32 }' > "${WORK_DIR}/probe.a"
        if ! "${COMPILER}" "${WORK_DIR}/probe.a" "${WORK_DIR}/probe.c" > "${WORK_DIR}/probe.log" 2>&1; then
            legacy_functions=false
            printf '%s\n' 'identity :: fn(value T: type) T { value }' 'main :: fn() i32 { identity(0) }' > "${WORK_DIR}/probe.a"
            if "${COMPILER}" "${WORK_DIR}/probe.a" "${WORK_DIR}/probe.c" > "${WORK_DIR}/probe.log" 2>&1; then
                if "${COMPILER}" "${ABYSS_DEV}/compiler/main.a" "${OUTPUT}" > "${WORK_DIR}/stage.log" 2>&1; then
                    exit 0
                fi
                if ! {
                    grep -q 'reflection requires a fully resolved type' "${WORK_DIR}/stage.log" &&
                        grep -q 'core/maybe.a' "${WORK_DIR}/stage.log"
                } && ! {
                    grep -q 'field has no runtime offset' "${WORK_DIR}/stage.log" &&
                        grep -qE 'core/(target|maybe)\.a' "${WORK_DIR}/stage.log"
                }; then
                    cat "${WORK_DIR}/stage.log" >&2
                    exit 1
                fi
                if [[ "${ABYSS_DEV}" == "${ROOT_DIR}" ]]; then
                    STAGE="${WORK_DIR}/maybe"
                    stage_sources
                fi
                cp "${ROOT_DIR}/scripts/seed_maybe.a" pods/core/maybe.a
                "${COMPILER}" "${ABYSS_DEV}/compiler/main.a" "${OUTPUT}"
                exit
            fi
        fi
    fi
else
    legacy_imports=true
fi

if [[ "${ABYSS_DEV}" == "${ROOT_DIR}" ]]; then
    stage_sources
fi
while IFS= read -r -d '' source; do
    if "${legacy_tuples}"; then
        awk -f "${ROOT_DIR}/scripts/seed_tuples.awk" "${source}" > "${source}.seed"
        mv "${source}.seed" "${source}"
    fi
    if "${legacy_functions}"; then
        sed 's/&fn(/fn(/g' "${source}" > "${source}.seed"
        mv "${source}.seed" "${source}"
    fi
    if "${legacy_captures}"; then
        awk -f "${ROOT_DIR}/scripts/seed_captures.awk" "${source}" > "${source}.seed"
        mv "${source}.seed" "${source}"
    fi
    if "${legacy_imports}"; then
        awk -f "${ROOT_DIR}/scripts/seed_imports.awk" "${source}" > "${source}.seed"
        mv "${source}.seed" "${source}"
    fi
done < <(find "${STAGE}/compiler" "${STAGE}/pods" -name '*.a' -print0)

printf '%s\n' 'main :: fn() i32 { @source_location().line as i32 }' > "${WORK_DIR}/probe.a"
if "${legacy_imports}" &&
    ! (cd "${STAGE}" && ABYSS_DEV="${STAGE}" "${COMPILER}" "${WORK_DIR}/probe.a" "${WORK_DIR}/probe.c") > "${WORK_DIR}/probe.log" 2>&1 &&
    grep -aFq "unknown builtin function '@source_location'" "${WORK_DIR}/probe.log"; then
    build_bridge 1c10ec868b91068e42dad421c9fccfbc7f0cb0ed source-location
fi

cd "${STAGE}"
ABYSS_DEV="${STAGE}" "${COMPILER}" compiler/main.a "${OUTPUT}"
