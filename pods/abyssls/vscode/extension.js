const { existsSync, readFileSync } = require("node:fs");
const { homedir } = require("node:os");
const { join } = require("node:path");
const { workspace } = require("vscode");
const { LanguageClient, TransportKind } = require("vscode-languageclient/node");

let client;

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
    client = new LanguageClient(
        "abyssls",
        "Abyss Language Server",
        { command: serverCommand(config), transport: TransportKind.stdio, options: { cwd } },
        {
            documentSelector: [{ scheme: "file", language: "abyss" }],
            initializationOptions: {
                importPaths: config.get("importPaths"),
                moduleMappings: config.get("moduleMappings"),
            },
        },
    );
    await client.start();
}

function deactivate() {
    return client?.stop();
}

module.exports = { activate, deactivate };
