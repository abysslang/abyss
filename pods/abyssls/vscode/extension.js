const { existsSync } = require("node:fs");
const { homedir } = require("node:os");
const { join } = require("node:path");
const { workspace } = require("vscode");
const { LanguageClient, TransportKind } = require("vscode-languageclient/node");

let client;

async function activate() {
    const config = workspace.getConfiguration("abyssls");
    const binary = process.platform === "win32" ? "abyssls.exe" : "abyssls";
    const installed = join(process.env.ABYSS_INSTALL_DIR || join(homedir(), ".abyss"), "bin", binary);
    const command = config.get("serverPath") || (existsSync(installed) ? installed : binary);
    const cwd = workspace.workspaceFolders?.[0]?.uri.fsPath;
    client = new LanguageClient(
        "abyssls",
        "Abyss Language Server",
        { command, args: ["--stdio"], transport: TransportKind.stdio, options: { cwd } },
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
