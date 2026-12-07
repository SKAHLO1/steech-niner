#!/usr/bin/env node
// One command from a clean checkout: pinned Python env, demo scorer repo, every demo run, web deps.
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1")), "..");
const win = process.platform === "win32";
const py = path.join(root, ".venv", win ? "Scripts" : "bin", win ? "python.exe" : "python");
const run = (cmd, args, opts = {}) => {
  console.log(`\n$ ${[cmd, ...args].join(" ")}`);
  execFileSync(cmd, args, { stdio: "inherit", cwd: root, ...opts });
};

if (!existsSync(py)) run(win ? "python" : "python3", ["-m", "venv", ".venv"]);
run(py, ["-m", "pip", "install", "--quiet", "-r", "engine/requirements.lock"]);
run(py, ["-m", "pip", "install", "--quiet", "--no-deps", "-e", "engine"]);
run(py, ["-m", "steech", "demo", "run"]);
run(py, ["-m", "pytest", "-q", "engine/tests"]);
if (!existsSync(path.join(root, "web", "node_modules"))) run(win ? "npm.cmd" : "npm", ["install", "--no-audit", "--no-fund"], { cwd: path.join(root, "web"), shell: win });
console.log("\nDemo ready. Start the web app with:  npm --prefix web run dev   then open http://localhost:3034");
