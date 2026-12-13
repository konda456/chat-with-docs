// Shared helpers for the root npm scripts. Plain Node, no dependencies, works on Windows/macOS/Linux.
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const BACKEND = path.join(ROOT, "backend");
export const FRONTEND = path.join(ROOT, "frontend");
export const VENV = path.join(BACKEND, ".venv");
export const IS_WIN = process.platform === "win32";
export const VENV_PY = IS_WIN
  ? path.join(VENV, "Scripts", "python.exe")
  : path.join(VENV, "bin", "python");
export const NPM = IS_WIN ? "npm.cmd" : "npm";

export function log(msg) {
  console.log(`\x1b[36m[cwd]\x1b[0m ${msg}`);
}

export function fail(msg) {
  console.error(`\x1b[31m[cwd] ${msg}\x1b[0m`);
  process.exit(1);
}

/** .cmd files on Windows need a shell; pass one command string (args here are fixed, not user input). */
export function spawnCompat(fn, cmd, args, opts = {}) {
  if (IS_WIN && cmd.endsWith(".cmd")) return fn([cmd, ...args].join(" "), { ...opts, shell: true });
  return fn(cmd, args, opts);
}

/** Run a command, inherit stdio, exit on failure. */
export function run(cmd, args, opts = {}) {
  const res = spawnCompat(spawnSync, cmd, args, { stdio: "inherit", ...opts });
  if (res.status !== 0) {
    fail(`Command failed: ${cmd} ${args.join(" ")}`);
  }
}

/** Find a system Python >= 3.11. */
export function findPython() {
  const candidates = IS_WIN ? ["python", "py", "python3"] : ["python3", "python"];
  for (const c of candidates) {
    const res = spawnSync(c, ["-c", "import sys; print('%d.%d' % sys.version_info[:2])"], {
      encoding: "utf8",
    });
    if (res.status === 0) {
      const [maj, min] = res.stdout.trim().split(".").map(Number);
      if (maj === 3 && min >= 11) return c;
    }
  }
  return null;
}

export function isSetUp() {
  return (
    existsSync(path.join(ROOT, ".env")) &&
    existsSync(VENV_PY) &&
    existsSync(path.join(FRONTEND, "node_modules"))
  );
}
