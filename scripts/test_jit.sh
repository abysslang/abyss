#!/usr/bin/env bash
set -euo pipefail

compiler=$1
work=$2
source "$(dirname "${BASH_SOURCE[0]}")/test_backends.sh"
mkdir -p "$work"

cat > "$work/run.a" <<'ABYSS'
Env :: @import("std").env.Env
Cmp :: &fn(&u8, &u8) i32
AbiHook :: &fn(i32, &u8)
qsort :: extern fn(base &i32, count, stride u64, compare Cmp)
register_exit :: extern "on_exit" fn(handler AbiHook, context &u8) i32
process_count :: extern "abyss_process_arg_count" fn() i32
foreign_sum :: extern "jit_test_sum" fn(left, right i32) i32

jit_test_sum :: extern fn(left, right i32) i32 { left + right }
literal :: fn() i32 { 3 * 4 }
seed: i32 = 0

compare :: extern fn(left, right &u8) i32 { *(left as &i32) - *(right as &i32) }
at_exit :: extern fn(status i32, context &u8) { print(seed) }

main :: fn() i32 {
    nums: [4]i32 = .[42, 19, 2, -1]
    first := &nums[0]
    qsort(first, 4, 4, compare)
    hook := register_exit
    if hook(at_exit, 0 as &u8) != 0 { ret 99 }
    seed = foreign_sum(cmpt literal(), 9)
    print(Str.of(Env.arg(1)))
    print(process_count())
    print(nums[0])
    print(nums[3])
    42
}
ABYSS

printf '%s\n' '--jit' '3' '-1' '42' '21' > "$work/expected"
for level in -O0 -O1 -O2 -O3; do
    status=0
    timeout -k 5s 30s env PATH=/nonexistent "$compiler" r --jit "$level" "$work/run.a" -- --jit payload > "$work/${level#-}.out" || status=$?
    diff -u "$work/expected" "$work/${level#-}.out"
    [[ "$status" == 42 ]]
done

cat > "$work/wide.a" <<'ABYSS'
read_count :: extern "abyss_process_arg_count" fn() i32
divide :: fn(left, right u128) u128 { left / right }
main :: fn() {
    result := divide((1 as u128) << 100, read_count() as u128 + 1)
    print((result >> 98) as u64)
}
ABYSS
jit_run "$compiler" "$work/wide.a" -- one two > "$work/wide.out"
printf '1\n' | diff -u - "$work/wide.out"
jit_run "$compiler" --profile=tsv "$work/wide.a" -- one two > "$work/wide.out" 2> "$work/profile"
printf '1\n' | diff -u - "$work/wide.out"
grep -Fq 'backend/jit_emit' "$work/profile"
grep -Fq 'backend/jit_load' "$work/profile"

cat > "$work/missing.a" <<'ABYSS'
missing :: extern "abyss_missing_jit_symbol" fn()
main :: fn() { missing() }
ABYSS

reject() {
    local expected=$1
    shift
    local status=0
    timeout -k 5s 30s "$compiler" "$@" > "$work/missing.log" 2>&1 || status=$?
    if [[ "$status" != 1 ]] || ! grep -Fq -- "$expected" "$work/missing.log"; then
        cat "$work/missing.log" >&2
        return 1
    fi
}

reject 'unresolved JIT symbol: abyss_missing_jit_symbol' r --jit "$work/missing.a"
reject 'only available with run' b --jit "$work/run.a"
reject 'cannot be combined' r --interp --jit "$work/run.a"
reject 'requires a program for the host target' r --jit --target windows "$work/run.a"

cat > "$work/embed.a" <<'ABYSS'
keel :: @import("pods/keel")
jit :: @import("pods/keel/target/jit")
host :: @import("pods/keel/host")
abi :: @import("pods/keel/abi_types")
fs :: @import("std").fs
io :: @import("std").io
Arena :: @import("std").allocator.Arena
fall :: @import("std").sys.fall
Ty :: keel.Ty
Val :: keel.Val
Operation :: &fn(i32) i32

twice :: fn(input i32) i32 { input * 2 }

main :: fn() {
    arena := Arena.new(4096)
    air := keel.Program.new()
    scalar := abi.Type.new(abi.Kind.scalar)
    scalar.scalar = Ty.i32_
    air.abi_types.push(scalar)
    signature := abi.Type.new(abi.Kind.function)
    signature.inner = 1
    signature.count = 1
    air.abi_types.push(signature)
    field: abi.Field = .{ ty: 1, name: Str.empty() }
    air.abi_fields.push(field)

    ty := Ty.i32_
    params := Slice(Ty).new(&ty, 1)
    imported := air.declare("twice", params, ty, true)
    air.declarations.ptr_at(0).abi_signature = 2
    exported := air.declare("compute", params, ty, false)
    air.declarations.ptr_at(1).abi_signature = 2
    air.declarations.ptr_at(1).exported = true
    body := keel.Function.new()
    block := body.block_with_params(params)
    body.begin(block)
    input := body.parameter(block, 0)
    result := body.call(imported, ty, Slice(Val).new(&input, 1))
    body.ret_value(result)
    air.define(exported, body)

    state := air.global("state", 4, 4)
    increment := air.declare("increment", params, ty, false)
    decl := air.declarations.ptr_at((increment as u64) - 1)
    decl.abi_signature = 2
    decl.exported = true
    update := keel.Function.new()
    block = update.block_with_params(params)
    update.begin(block)
    pointer := update.address(state)
    value := update.binary(keel.Op.iadd, update.load(ty, pointer), update.parameter(block, 0))
    update.store(pointer, value)
    update.ret_value(value)
    air.define(increment, update)

    bindings := jit.Bindings.new()
    image := jit.compile(&arena, &air)
    missing := jit.load(&image, &bindings)
    if missing.code.is_some() or not missing.symbol.eq("twice") { fall(@source_location()) }
    impl: Operation = twice
    bindings.register("twice", jit.address_of(Operation, impl))
    loaded := jit.load(&image, &bindings).code
    if loaded.is_none() { fall(@source_location()) }
    code := loaded.unwrap()
    address := code.lookup(&image, "compute")
    if address == 0 or code.lookup(&image, "twice") != 0 { fall(@source_location()) }
    call := jit.function(Operation, address as &u8)
    if call(21) != 42 or call(-8) != -16 { fall(@source_location()) }
    second := jit.load(&image, &bindings).code
    if second.is_none() { fall(@source_location()) }
    other := second.unwrap()
    first_increment := jit.function(Operation, code.lookup(&image, "increment") as &u8)
    second_increment := jit.function(Operation, other.lookup(&image, "increment") as &u8)
    if first_increment(7) != 7 or second_increment(2) != 2 or first_increment(1) != 8 { fall(@source_location()) }
    print(address)
    print(code.data as u64)
    maps := fs.File.open_read("/proc/self/maps").unwrap()
    chunk: [4096]u8
    while true {
        count := maps.read(&chunk[0], 4096)
        if count == 0 { break }
        io.write_str(.{ ptr: &chunk[0], len: count })
    }
    maps.close()
    code.destroy()
    if second_increment(1) != 3 { fall(@source_location()) }
    other.destroy()
    image.destroy()

    runtime := host.Host.new()
    runtime.bindings = &bindings
    machine := runtime.machine(&air)
    callback := runtime.callback_address(&machine, exported)
    invoke := jit.function(Operation, callback as &u8)
    if invoke(14) != 28 { fall(@source_location()) }
    machine.destroy()
    runtime.destroy()
    bindings.destroy()
    air.destroy()
    arena.destroy()
}
ABYSS
jit_run "$compiler" "$work/embed.a" > "$work/maps.out"
python3 - "$work/maps.out" <<'PY'
from pathlib import Path
import sys

code, data, *mappings = Path(sys.argv[1]).read_text().splitlines()

def permissions(address):
    for line in mappings:
        region, flags, *_ = line.split()
        start, end = (int(part, 16) for part in region.split("-"))
        if start <= int(address) < end:
            return flags[:3]

assert permissions(code) == "r-x", "JIT text must be readable and executable only"
assert permissions(data) == "rw-", "JIT globals must be writable and non-executable"
PY
