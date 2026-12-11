# Abyss language server

`abyssls` provides live diagnostics, Go to Definition, type hover, and the document outline. It embeds the Abyss compiler frontend, so the lexer, parser, type checker, compile-time evaluator, and diagnostic messages are shared with `abyssc`. Unsaved edits are visible to imports as well as the file being edited.

## Try it in VS Code

Keep your existing **Abyss Language Support** extension (`abyss.abyss-lang`) for syntax highlighting. The companion in this directory uses its `abyss` language ID and starts the server. It needs VS Code 1.82 or later and npm to install the client dependency.

From the repository root:

```sh
./abyss install
npm --prefix pods/abyssls/vscode ci
code --new-window --extensionDevelopmentPath="$PWD/pods/abyssls/vscode" /path/to/your/project
```

Open a file ending in `.a` in the new window. Use **F12** on a call to jump to the declaration, hover over a binding to see its type, or open **Outline** to see the top-level bindings. Change an `i32` return value to `false` to see a compiler diagnostic before saving. Undo the edit to clear it.

The companion tries `$ABYSS_INSTALL_DIR/bin` (or `~/.abyss/bin`) and then `PATH`. To use a development build, run `./abyss b-abyssls` and set `abyssls.serverPath` in your user settings to the absolute path to `tmp/abyssls`. Set `abyssls.importPaths` or `abyssls.moduleMappings` to mirror your build's `-I` or `--map` flags, then reload the window. Relative settings are resolved against the workspace root.

Other editors can launch `abyssls --stdio` for the `abyss` language. The server uses UTF-16 positions and full document synchronization. It checks open files as hosted programs when they declare `main`, or as libraries otherwise. It does not run the program or generate backend output. Compilation can execute compile-time code, so the VS Code companion only runs in trusted workspaces.

This first version rechecks open files after edits. It does not index unopened files across a workspace, infer Sonar mappings, or provide completion or rename. Definition lookup uses the compiler's resolved symbols.

`./abyss test-abyssls` exercises the protocol and compares diagnostic messages with the compiler CLI.
