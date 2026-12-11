const { existsSync, readFileSync } = require("node:fs");
const { homedir } = require("node:os");
const { dirname, join, resolve } = require("node:path");
const { RelativePattern, workspace } = require("vscode");
const { LanguageClient, TransportKind } = require("vscode-languageclient/node");

let client;
let watchers = [];

function serverCommand(config) {
    const configured = config.get("serverPath");
    if (configured) return configured;

    const binary = process.platform === "win32" ? "abyssls.exe" : "abyssls";
    const prefix = process.env.ABYSS_INSTALL_DIR;
    const metadata = join(__dirname, "installation.json");
    const installed = existsSync(metadata) ? JSON.parse(readFileSync(metadata, "utf8")).serverPath : undefined;
    const candidates = [prefix && join(prefix, "bin", binary), installed, join(homedir(), ".abyss", "bin", binary)];
    return candidates.find(path => path && existsSync(path)) || binary;
}

async function activate() {
    const config = workspace.getConfiguration("abyssls");
    const cwd = workspace.workspaceFolders?.[0]?.uri.fsPath;
    const importPaths = config.get("importPaths") ?? [];
    const moduleMappings = config.get("moduleMappings") ?? {};
    const base = cwd ?? process.cwd();
    const libraryRoots = new Set([
        resolve(process.env.ABYSS_INSTALL_DIR || join(homedir(), ".abyss"), "pods"),
        ...importPaths.map(path => resolve(base, path)),
        ...Object.values(moduleMappings).map(path => dirname(resolve(base, path))),
    ]);
    if (process.env.ABYSS_DEV && !["1", "true"].includes(process.env.ABYSS_DEV)) {
        libraryRoots.add(resolve(process.env.ABYSS_DEV, "pods"));
    }
    watchers = [
        workspace.createFileSystemWatcher("**/*.a"),
        ...[...libraryRoots].map(path => workspace.createFileSystemWatcher(new RelativePattern(path, "**/*.a"))),
    ];
    client = new LanguageClient(
        "abyssls",
        "Abyss Language Server",
        { command: serverCommand(config), transport: TransportKind.stdio, options: { cwd } },
        {
            documentSelector: [{ scheme: "file", language: "abyss" }],
            synchronize: { fileEvents: watchers },
            initializationOptions: {
                importPaths,
                moduleMappings,
            },
        },
    );
    await client.start();
}

async function deactivate() {
    await client?.stop();
    for (const watcher of watchers) watcher.dispose();
}

module.exports = { activate, deactivate };
