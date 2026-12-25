#!/usr/bin/env bash
set -euo pipefail

sonar=$1
export ABYSS_COMPILER=$2
work=$3
remote="$work/registry's mono repo"
app="$work/project with spaces"

mkdir -p "$remote"/{compiler,pods/first,pods/second} "$app"
git init -q "$remote"
git -C "$remote" config uploadpack.allowFilter true
printf '%s\n' 'This file is outside the requested pods.' > "$remote/compiler/unrelated.a"
blob=$(git -C "$remote" hash-object compiler/unrelated.a)
printf '%s\n' 'value :: fn() i32 { 21 }' > "$remote/pods/second/second.a"
printf '%s\n' '{"name":"second","entry":"second.a"}' > "$remote/pods/second/pod.json"
printf '%s\n' 'second :: @import("second")' 'value :: fn() i32 { second.value() }' > "$remote/pods/first/first.a"
printf '%s\n' '{"name":"first","entry":"first.a","dependencies":{"second":{"path":"../second"}}}' > "$remote/pods/first/pod.json"
git -C "$remote" add .
git -C "$remote" -c user.name=Sonar -c user.email=sonar@example.invalid commit -qm fixture

cd "$app"
"$sonar" --help > "$work/help"
rg -q 'Commands:' "$work/help"
rg -q 'Command options:' "$work/help"
rg -Fq -- '--backend <c99|elf|vm|jit>' "$work/help"
rg -Fq -- '-O <0..3>' "$work/help"
"$sonar" help > "$work/overview"
diff -u "$work/help" "$work/overview"
"$sonar" help run > "$work/topic"
"$sonar" run --help > "$work/run-help"
diff -u "$work/run-help" "$work/topic"
rg -Fq -- '--backend <c99|elf|vm|jit>' "$work/topic"
"$sonar" build --help > "$work/help"
rg -q 'Usage: sonar build.*SOURCE.*OUTPUT' "$work/help"
rg -Fq -- '--backend <c99|elf>' "$work/help"
"$sonar" help vendor > "$work/topic"
if rg -Fq -- '--backend' "$work/topic"; then exit 1; fi
if "$sonar" add > "$work/stdout" 2> "$work/error"; then exit 1; fi
rg -q 'missing argument: POD' "$work/error"
if "$sonar" vendor extra > "$work/stdout" 2> "$work/error"; then exit 1; fi
rg -q 'unexpected argument: extra' "$work/error"

cat > pod.json <<EOF
{"name":"app","dependencies":{"first":{"git":"$remote","subdir":"pods/first"},"second":{"git":"$remote","subdir":"pods/second"}},"c_build":{"sources":["native code.c"],"c_flags":["-DSONAR_NATIVE=42"]}}
EOF
printf '%s\n' 'int native_value(void) { return SONAR_NATIVE; }' > 'native code.c'
cat > main.a <<'EOF'
first :: @import("first")
second :: @import("second")
native_value :: extern fn() i32
main :: fn() i32 {
    print(first.value() + second.value() + native_value())
    0
}
EOF

"$sonar" build > "$work/stdout" 2> "$work/build"
test ! -s "$work/stdout"
rg -q '^Finished in [0-9]+ ms$' "$work/build"
rg -q 'Binary: .*\.abyss/sonar/bin/app$' "$work/build"
if rg -q $'\033' "$work/build"; then exit 1; fi
test -x .abyss/sonar/bin/app
test -f .abyss/sonar/vendor/first/first.a
test -f .abyss/sonar/vendor/second/second.a
repos=(.abyss/sonar/cache/git/*)
test "${#repos[@]}" -eq 1
test ! -e "${repos[0]}/compiler"
mv "$remote" "$work/offline"
if GIT_NO_LAZY_FETCH=1 git -C "${repos[0]}" cat-file -e "$blob" 2>/dev/null; then exit 1; fi

"$sonar" run > "$work/stdout" 2> "$work/build"
test "$(cat "$work/stdout")" = 84
rg -q '^Finished in [0-9]+ ms$' "$work/build"
rg -q 'Binary: .*\.abyss/sonar/bin/app$' "$work/build"
test "$(find . -mindepth 1 -maxdepth 1 -printf '%f\n' | LC_ALL=C sort)" = $'.abyss\nmain.a\nnative code.c\npod.json'
test -z "$(find .abyss/sonar/tmp -mindepth 1 -print -quit)"

"$sonar" build main.a "$work/custom output" > "$work/stdout" 2> "$work/build"
test -x "$work/custom output"
test ! -e "$work/custom output.c"
rg -Fq "Binary: $work/custom output" "$work/build"

printf '%s\n' 'main :: fn() i32 { 7 }' > exit.a
status=0
"$sonar" run exit.a > "$work/stdout" 2> "$work/build" || status=$?
test "$status" -eq 7
"$ABYSS_COMPILER" b exit.a "$work/plain.c" > "$work/stdout" 2> "$work/error"
test ! -s "$work/stdout"
test ! -s "$work/error"

if "$sonar" build absent.a > "$work/stdout" 2> "$work/error"; then exit 1; fi
if rg -q '^Finished' "$work/error"; then exit 1; fi
rg -q '^sonar: error: build failed$' "$work/error"
if command -v python3 >/dev/null 2>&1; then
    python3 - "$sonar" <<'PY'
import os
import subprocess
import sys
import tty

def capture(args, **overrides):
    master, slave = os.openpty()
    try:
        tty.setraw(slave)
        env = dict(os.environ, TERM="xterm")
        env.pop("NO_COLOR", None)
        env.update(overrides)
        result = subprocess.run([sys.argv[1], *args], stdout=subprocess.PIPE, stderr=slave, env=env)
        return result.returncode, os.read(master, 8192)
    finally:
        os.close(slave)
        os.close(master)

success, report = capture(["build", "exit.a"])
assert success == 0 and b"\x1b[1;32mFinished\x1b[0m" in report
failure, report = capture(["add"])
assert failure == 1 and b"\x1b[1;31msonar: error:\x1b[0m" in report
assert b"\x1b" not in capture(["add"], NO_COLOR="1")[1]
assert b"\x1b" not in capture(["add"], TERM="dumb")[1]
PY
fi

reject() {
    local message=$1
    shift
    local code=0
    "$sonar" "$@" > "$work/stdout" 2> "$work/error" || code=$?
    test "$code" -eq 1
    rg -Fq -- "$message" "$work/error"
}

reject 'build requires the c99 or elf backend' build --backend=vm
reject 'build requires the c99 or elf backend' build --backend=jit
reject 'invalid value for --backend' run --backend=unknown
reject 'invalid value for -O' run -O4
reject 'unexpected argument: extra' run main.a extra
reject 'VM and JIT cannot link native C dependencies' run --backend=vm
reject 'unknown option: --backend' vendor --backend=elf
reject 'unknown command: unknown' help unknown

if [[ "$(uname -sm)" == 'Linux x86_64' ]]; then
    "$sonar" build --backend=elf -O0 main.a "$work/elf app" > "$work/stdout" 2> "$work/build"
    test "$("$work/elf app")" = 84
fi

mkdir -p "$work/runner/tests"
cd "$work/runner"
printf '{"name":"runner","dependencies":{"first":{"path":"%s/offline/pods/first"}}}\n' "$work" > pod.json
cat > main.a <<'EOF'
first :: @import("first")
Env :: @import("std/env").Env
main :: fn() i32 {
    print(first.value())
    print(Env.args_len())
    print(Str.of(Env.arg(1)))
    print(Str.of(Env.arg(2)))
    print(Str.of(Env.arg(3)))
    7
}
EOF
cat > tests/suite.a <<'EOF'
first :: @import("first")
main :: fn() i32 { if first.value() == 21 { 0 } else { 1 } }
EOF

export SONAR_TEST_COMPILER="$ABYSS_COMPILER"
export SONAR_TEST_TRACE="$work/compiler.args"
cat > "$work/compiler-wrapper" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$SONAR_TEST_TRACE"
exec "$SONAR_TEST_COMPILER" "$@"
EOF
chmod +x "$work/compiler-wrapper"
export ABYSS_COMPILER="$work/compiler-wrapper"

printf '%s\n' 21 4 'two words' '' --help > "$work/expected"
modes=(c99 vm)
if [[ "$(uname -sm)" == 'Linux x86_64' ]]; then modes+=(elf jit); fi
index=0
for mode in "${modes[@]}"; do
    code=0
    source=()
    if [[ "$mode" == c99 || "$mode" == jit ]]; then source=(main.a); fi
    "$sonar" run --backend "$mode" "-O$index" "${source[@]}" -- 'two words' '' --help \
        > "$work/stdout" 2> "$work/run" || code=$?
    test "$code" -eq 7
    diff -u "$work/expected" "$work/stdout"
    rg -Fxq -- "-O$index" "$SONAR_TEST_TRACE"
    case "$mode" in
        elf) rg -Fxq -- '--emit-obj' "$SONAR_TEST_TRACE" ;;
        jit|vm)
            flag=--jit
            if [[ "$mode" == vm ]]; then flag=--interp; fi
            rg -Fxq -- "$flag" "$SONAR_TEST_TRACE"
            if rg -q '(Binary:|Finished)' "$work/run"; then exit 1; fi
            ;;
    esac
    "$sonar" test --backend="$mode" "-O$index" > "$work/stdout" 2> "$work/test"
    rg -q '^Passed 1 test suite' "$work/test"
    index=$((index + 1))
done
mkdir -p "$work/scaffold"
cd "$work/scaffold"
"$sonar" new demo-app > "$work/stdout" 2> "$work/new"
test -f demo-app/pod.json
test -f demo-app/main.a
rg -q '"name": "demo-app"' demo-app/pod.json
if "$sonar" new demo-app > "$work/stdout" 2> "$work/error"; then exit 1; fi
rg -q 'path already exists' "$work/error"
if "$sonar" new ../escape > "$work/stdout" 2> "$work/error"; then exit 1; fi
rg -q 'invalid pod name' "$work/error"
mkdir -p "$work/scaffold-init"
cd "$work/scaffold-init"
"$sonar" init local-app > "$work/stdout" 2> "$work/init"
test -f pod.json
test -f main.a
printf 'custom\n' > main.a
cat > pod.json <<'EOF'
{"name":"keep-me","version":"2.3.4","entry":"src/app.a","dependencies":{"second":{"path":"../offline/pods/second"}},"c_build":{"c_flags":["-DAPP_NAME=\"demo\""]}}
EOF
cp pod.json "$work/pod.before"
"$sonar" init local-app > "$work/stdout" 2> "$work/init"
test "$(cat main.a)" = custom
diff -u "$work/pod.before" pod.json

mkdir -p "$work/init-dir/pod.json"
cd "$work/init-dir"
if "$sonar" init blocked > "$work/stdout" 2> "$work/error"; then exit 1; fi
rg -q 'cannot write pod.json' "$work/error"

mkdir -p "$work/fake-index/pods"
printf '{"git":"%s/offline","subdir":"pods/second","latest":"0.1.0"}\n' "$work" > "$work/fake-index/pods/second.json"

mkdir -p "$work/add-corrupt"
cd "$work/add-corrupt"
printf '{broken\n' > pod.json
cp pod.json "$work/corrupt.before"
if SONAR_INDEX_PATH="$work/fake-index" "$sonar" add second > "$work/stdout" 2> "$work/error"; then exit 1; fi
rg -q 'cannot find or parse pod.json' "$work/error"
diff -u "$work/corrupt.before" pod.json

mkdir -p "$work/add-escape"
cd "$work/add-escape"
cat > pod.json <<'EOF'
{"name":"esc","version":"0.1.0","entry":"main.a","dependencies":{},"c_build":{"sources":[],"include_dirs":[],"c_flags":["-DAPP_NAME=\"demo\""],"ld_flags":[]}}
EOF
SONAR_INDEX_PATH="$work/fake-index" "$sonar" add second > "$work/stdout" 2> "$work/add"
python3 - pod.json <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    data = json.load(fh)
assert data["c_build"]["c_flags"] == ['-DAPP_NAME="demo"'], data["c_build"]["c_flags"]
assert "second" in data["dependencies"], data["dependencies"]
PY

cd "$work/scaffold/demo-app"
"$sonar" run --backend vm > "$work/stdout" 2> "$work/run"
test "$(cat "$work/stdout")" = "hello from abyss"
test -f .abyss/CACHEDIR.TAG
rg -Fxq 'Signature: 8a477f597d28d172789f06886806bc55' .abyss/CACHEDIR.TAG

printf '%s\n' '  PASS  Sonar CLI, backend selection, program arguments, and shared Git cache'
