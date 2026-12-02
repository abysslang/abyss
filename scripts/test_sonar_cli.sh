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
"$sonar" build --help > "$work/help"
rg -q 'Usage: sonar build.*SOURCE.*OUTPUT' "$work/help"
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
printf '%s\n' '  PASS  sonar CLI, build output, layout, and shared partial Git cache'
