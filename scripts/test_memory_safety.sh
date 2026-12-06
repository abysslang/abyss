#!/usr/bin/env bash
set -euo pipefail

case "$(uname -s)" in
    Linux) host=linux ;;
    Darwin) host=darwin ;;
    MINGW*|MSYS*|CYGWIN*) host=windows ;;
    *) printf 'Unsupported Fathom proof host\n' >&2; exit 1 ;;
esac
case "$(uname -m)" in
    x86_64|amd64) arch=x86_64 ;;
    arm64|aarch64) arch=aarch64 ;;
    *) printf 'Unsupported Fathom proof architecture\n' >&2; exit 1 ;;
esac

sources=$(rg --files -g '*.a' pods/std | sort)
declare -A modules=()
roots=()
while IFS= read -r source; do
    case "$source" in
        pods/std/tests/*) continue ;;
        *."$host"."$arch".a) source="${source%."$host"."$arch".a}.a" ;;
        *."$host".a) source="${source%."$host".a}.a" ;;
        *.linux.*.a|*.darwin.*.a|*.windows.*.a|*.wasi.*.a|*.freestanding.*.a|\
        *.linux.a|*.darwin.a|*.windows.a|*.wasi.a|*.freestanding.a) continue ;;
    esac
    module="${source#pods/}"
    if [[ -n "${modules[$module]:-}" ]]; then continue; fi
    modules[$module]=true
    roots+=(--module "$module")
done <<< "$sources"

exec "$1" --strict --project --coverage \
    --timeout-ms "${ABYSS_FATHOM_TIMEOUT_MS:-3000}" compiler "${roots[@]}"
