build_host_tool() {
    local compiler="$1" source="$2" output="$3" level="$4"
    shift 4
    "${compiler}" b "${level}" "$@" "${source}" "${output}.c" &&
        gcc -std=gnu99 -D_POSIX_C_SOURCE=200809L "${level}" -Wno-builtin-declaration-mismatch \
            -Wno-error=incompatible-pointer-types -Wno-implicit-function-declaration "${output}.c" -o "${output}"
}
