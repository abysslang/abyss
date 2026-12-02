if [[ "${ABYSS_TEST_WINE:-false}" != true && "$(uname -sm)" == "Linux x86_64" ]]; then
    export ABYSS_TEST_JIT=true
    export ABYSS_TEST_OBJECT=true
else
    export ABYSS_TEST_JIT=false
    export ABYSS_TEST_OBJECT=false
fi

jit_run() {
    local compiler=$1
    shift
    timeout -k 5s 30s "${compiler}" r --jit "$@"
}
