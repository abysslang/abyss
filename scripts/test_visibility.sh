#!/usr/bin/env bash
set -euo pipefail

compiler="$1"
work="$(realpath "$2")"
mkdir -p "$work/pkg/tests" "$work/pkg/sub"
source "$(dirname "${BASH_SOURCE[0]}")/test_backends.sh"

cat > "$work/pkg/broken.a" <<'EOF'
this is intentionally invalid syntax {{{
EOF

cat > "$work/pkg/secret.a" <<'EOF'
Secret :: struct {
    value i32
}

HiddenEnum :: enum u8 {
    a
    b
}
EOF

cat > "$work/pkg/sub/sub.a" <<'EOF'
deep :: import("../secret")

helper :: fn() i32 { 7 }
EOF

cat > "$work/pkg/impl.a" <<'EOF'
secret :: import("./secret")
Secret :: secret.Secret

Handle :: struct {
    public_val i32
    hidden     secret.Secret
    items      List(secret.Secret)

    get_secret :: fn(self &Self) i32 {
        descriptor := info(Handle)
        if descriptor.field_count != 3 or descriptor.has_private_fields { trap() }
        self.hidden.value
    }

    leak_generic :: fn(self &Self, T type) secret.Secret {
        .{ value: self.hidden.value }
    }

    leak_deferred :: fn(self &Self, T type) _ {
        secret.Secret.{ value: self.hidden.value }
    }

    leak_static :: fn(T type) secret.Secret {
        .{ value: 1 }
    }
}

Box :: fn(T type) type {
    struct {
        value T

        get :: fn(self &Self) T { self.value }

        leak_generic :: fn(self &Self, U type) Secret {
            .{ value: 1 }
        }
    }
}

make_box :: fn(x T: type) Box(T) { .{ value: x } }
identity :: fn(x T: type) T { x }

make :: fn(x i32) Handle {
    .{
        public_val: x
        hidden: .{ value: x * 2 }
        items: List(secret.Secret).new(alloc.os_handle())
    }
}

read :: fn(h Handle) i32 { h.public_val + h.hidden.value }

leak_ret :: fn() secret.Secret { .{ value: 1 } }
leak_param :: fn(x &secret.Secret) i32 { x.value }
leak_maybe :: fn() Maybe(secret.Secret) { Maybe(secret.Secret).none() }
leak_vec :: fn() List(secret.Secret) { List(secret.Secret).new(alloc.os_handle()) }
leak_fn :: fn(cb &fn(secret.Secret) i32) i32 { cb(.{ value: 1 }) }
leak_tuple :: fn() (i32, secret.Secret) { .(1, .{ value: 2 }) }
leak_enum :: fn() secret.HiddenEnum { secret.HiddenEnum.a }
EOF

cat > "$work/pkg/pkg.a" <<'EOF'
unused_broken :: import("./broken")
sub :: import("./sub")

Handle :: import("./impl").Handle
Box :: import("./impl").Box
make_box :: import("./impl").make_box
identity :: import("./impl").identity
make :: import("./impl").make
read :: import("./impl").read
leak_ret :: import("./impl").leak_ret
leak_param :: import("./impl").leak_param
leak_maybe :: import("./impl").leak_maybe
leak_vec :: import("./impl").leak_vec
leak_fn :: import("./impl").leak_fn
leak_tuple :: import("./impl").leak_tuple
leak_enum :: import("./impl").leak_enum
EOF

cat > "$work/pkg/tests/test_internal.a" <<'EOF'
pkg :: import("../pkg")
sec :: import("../secret")
main :: fn() {
    h := pkg.Handle.{
        public_val: 10
        hidden: sec.Secret.{ value: 20 }
        items: List(sec.Secret).new(alloc.os_handle())
    }
    .{ public_val, hidden, items } := h
    print(public_val + hidden.value + items.len as i32)
}
EOF

cat > "$work/ok.a" <<'EOF'
pkg :: import("pkg")
LocalSecret :: struct { x i32 }
main :: fn() {
    h := pkg.make(21)
    h2 := h
    print(h.public_val)
    print(h.get_secret())
    print(pkg.read(h2))
    print(pkg.identity(LocalSecret.{ x: 5 }).x)
    print(pkg.make_box(LocalSecret.{ x: 6 }).get().x)
    descriptor := info(pkg.Handle)
    if not descriptor.has_private_fields or descriptor.field_count != 1 { trap() }
    for cmpt .(name, ty) in pkg.Handle {
        value: ty = h[name]
        if value != 21 or not name.eq("public_val") { trap() }
    }
    for cmpt i in info(pkg.Handle).field_count {
        key :: cmpt info(pkg.Handle).fields[i].name
        value: pkg.Handle[key] = h[key]
        if value != 21 { trap() }
    }
    print(descriptor.field_count)
}
EOF

printf '21\n42\n63\n5\n6\n1\n' > "$work/ok.expected"
"$compiler" --map "pkg=$work/pkg" r "$work/ok.a" > "$work/ok.vm"
diff -u "$work/ok.expected" "$work/ok.vm"
if [[ "$ABYSS_TEST_JIT" == true ]]; then
    jit_run "$compiler" --map "pkg=$work/pkg" "$work/ok.a" > "$work/ok.jit"
    diff -u "$work/ok.expected" "$work/ok.jit"
fi
"$compiler" --map "pkg=$work/pkg" b "$work/ok.a" "$work/ok.c"
"${CC:-gcc}" -std=gnu99 -D_POSIX_C_SOURCE=200809L -O0 "$work/ok.c" -o "$work/ok.bin"
"$work/ok.bin" > "$work/ok.c.out"
diff -u "$work/ok.expected" "$work/ok.c.out"

"$compiler" --map "pkg=$work/pkg" r "$work/pkg/tests/test_internal.a" > "$work/int.out"
printf '30\n' | diff -u - "$work/int.out"

ln -sfn "$work/pkg/secret.a" "$work/sym_secret.a"

reject_case() {
    local name="$1"
    local expected="$2"
    local code="$3"
    local file="$work/neg_${name}.a"
    printf '%s\n' "$code" > "$file"
    local status=0
    "$compiler" --map "pkg=$work/pkg" r "$file" > "$work/neg_${name}.out" 2> "$work/neg_${name}.err" || status=$?
    if [[ "$status" -ne 1 ]]; then
        printf 'FAIL visibility [%s]: expected exit 1, got %s\n' "$name" "$status"
        cat "$work/neg_${name}.err"
        exit 1
    fi
    if ! grep -Fq -- "$expected" "$work/neg_${name}.err"; then
        printf 'FAIL visibility [%s]: missing expected message: %s\n' "$name" "$expected"
        cat "$work/neg_${name}.err"
        exit 1
    fi
}

reject_case subpath_pkg "cannot import internal path of root 'pkg'; import 'pkg' instead" \
    'main :: fn() { import("pkg/secret") }'
reject_case subpath_std "cannot import internal path of root 'std'; import 'std' instead" \
    'main :: fn() { import("std/alloc") }'
reject_case subpath_core "cannot import internal path of root 'core'; import 'core' instead" \
    'main :: fn() { import("core/target") }'
reject_case rel_traverse "module is private to root 'pkg'; import 'pkg' instead" \
    'main :: fn() { import("./pkg/secret") }'
reject_case sym_traverse "module is private to root 'pkg'; import 'pkg' instead" \
    'main :: fn() { import("./sym_secret") }'
reject_case ns_traverse "module 'deep' is private to root 'pkg'" \
    'pkg :: import("pkg")
main :: fn() { pkg.sub.deep }'
reject_case leak_ret "private type 'Secret' leaks through public signature of 'leak_ret'" \
    'pkg :: import("pkg")
main :: fn() { pkg.leak_ret() }'
reject_case leak_param "private type 'Secret' leaks through public signature of 'leak_param'" \
    'pkg :: import("pkg")
main :: fn() { pkg.leak_param }'
reject_case leak_maybe "private type 'Secret' leaks through public signature of 'leak_maybe'" \
    'pkg :: import("pkg")
main :: fn() { pkg.leak_maybe() }'
reject_case leak_vec "private type 'Secret' leaks through public signature of 'leak_vec'" \
    'pkg :: import("pkg")
main :: fn() { pkg.leak_vec() }'
reject_case leak_fn "private type 'Secret' leaks through public signature of 'leak_fn'" \
    'pkg :: import("pkg")
main :: fn() { pkg.leak_fn }'
reject_case leak_tuple "private type 'Secret' leaks through public signature of 'leak_tuple'" \
    'pkg :: import("pkg")
main :: fn() { pkg.leak_tuple() }'
reject_case leak_enum "private type 'HiddenEnum' leaks through public signature of 'leak_enum'" \
    'pkg :: import("pkg")
main :: fn() { pkg.leak_enum() }'
reject_case field_read "field 'hidden' of 'Handle' is private to root 'pkg'" \
    'pkg :: import("pkg")
main :: fn() { h := pkg.make(1), print(h.hidden.value) }'
reject_case field_projection "field 'hidden' of 'Handle' is private to root 'pkg'" \
    'pkg :: import("pkg")
main :: fn() { h := pkg.make(1), key :: "hidden", print(h[key].value) }'
reject_case field_key_type "field 'hidden' of 'Handle' is private to root 'pkg'" \
    'pkg :: import("pkg")
main :: fn() { key :: "hidden", T :: pkg.Handle[key], print(info(T).size) }'
reject_case field_ptr_read "field 'hidden' of 'Handle' is private to root 'pkg'" \
    'pkg :: import("pkg")
main :: fn() { h := pkg.make(1), hp := &h, print(hp.hidden.value) }'
reject_case field_generic_read "field 'items' of 'Handle' is private to root 'pkg'" \
    'pkg :: import("pkg")
main :: fn() { h := pkg.make(1), print(h.items.len) }'
reject_case field_write "field 'hidden' of 'Handle' is private to root 'pkg'" \
    'pkg :: import("pkg")
main :: fn() { h := pkg.make(1), h.hidden = h.hidden }'
reject_case construct_qualified "cannot construct 'Handle' outside root 'pkg': struct contains private fields" \
    'pkg :: import("pkg")
main :: fn() { h := pkg.Handle.{ public_val: 1 }, print(h.public_val) }'
reject_case construct_contextual "cannot construct 'Handle' outside root 'pkg': struct contains private fields" \
    'pkg :: import("pkg")
main :: fn() { h: pkg.Handle = .{ public_val: 1 }, print(h.public_val) }'
reject_case destructure "cannot destructure 'Handle' outside root 'pkg': struct contains private fields" \
    'pkg :: import("pkg")
main :: fn() { h := pkg.make(1), .{ public_val, hidden, items } := h, print(public_val) }'
reject_case field_type_reflect "field 'hidden' of 'Handle' is private to root 'pkg'" \
    'pkg :: import("pkg")
main :: fn() { T :: pkg.Handle["hidden"], print(info(T).size) }'
reject_case generic_method_leak "private type 'Secret' leaks through public signature of 'leak_generic'" \
    'pkg :: import("pkg")
main :: fn() { h := pkg.make(1), s := h.leak_generic(i32), print(s.value) }'
reject_case generic_method_deferred_leak "private type 'Secret' leaks through public signature of 'leak_deferred'" \
    'pkg :: import("pkg")
main :: fn() { h := pkg.make(1), s := h.leak_deferred(i32), print(s.value) }'
reject_case generic_method_static_leak "private type 'Secret' leaks through public signature of 'leak_static'" \
    'pkg :: import("pkg")
main :: fn() { s := pkg.Handle.leak_static(i32), print(s.value) }'
reject_case generic_method_alias_leak "generic call requires a known function declaration" \
    'pkg :: import("pkg")
leak :: pkg.Handle.leak_generic
main :: fn() { h := pkg.make(1), s := leak(&h, i32), print(s.value) }'
reject_case generic_box_method_leak "private type 'Secret' leaks through public signature of 'leak_generic'" \
    'pkg :: import("pkg")
main :: fn() { b := pkg.make_box(7), s := b.leak_generic(i32), print(s.value) }'
