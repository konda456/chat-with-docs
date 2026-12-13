// One-time (idempotent) setup: .env, Python venv + deps, DB migrations, frontend deps.
import { createHash, randomBytes } from "node:crypto";
import { copyFileSync, existsSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { BACKEND, FRONTEND, NPM, ROOT, VENV, VENV_PY, fail, findPython, log, run } from "./common.mjs";

export function setup() {
  // 1. .env with a generated secret key
  const envPath = path.join(ROOT, ".env");
  if (!existsSync(envPath)) {
    copyFileSync(path.join(ROOT, ".env.example"), envPath);
    const secret = randomBytes(48).toString("base64url");
    const text = readFileSync(envPath, "utf8").replace(/^DJANGO_SECRET_KEY=.*$/m, `DJANGO_SECRET_KEY=${secret}`);
    writeFileSync(envPath, text);
    log("Created .env from .env.example (secret key generated). Add your API key(s) there.");
  }

  // 2. Python virtualenv
  if (!existsSync(VENV_PY)) {
    const py = findPython();
    if (!py) fail("Python 3.11+ not found on PATH. Install it from https://www.python.org/downloads/");
    log(`Creating virtualenv with ${py} ...`);
    run(py, ["-m", "venv", VENV]);
  }

  // 3. Python deps (skipped when requirements.txt is unchanged)
  const req = path.join(BACKEND, "requirements.txt");
  const stamp = path.join(VENV, ".requirements.sha256");
  const hash = createHash("sha256").update(readFileSync(req)).digest("hex");
  if (!existsSync(stamp) || readFileSync(stamp, "utf8") !== hash) {
    log("Installing Python dependencies ...");
    run(VENV_PY, ["-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", req]);
    writeFileSync(stamp, hash);
  }

  // 4. Database
  log("Applying database migrations ...");
  run(VENV_PY, ["manage.py", "migrate", "--noinput", "-v", "0"], { cwd: BACKEND });

  // 5. Frontend deps
  if (!existsSync(path.join(FRONTEND, "node_modules"))) {
    log("Installing frontend dependencies ...");
    run(NPM, ["install", "--no-fund", "--no-audit"], { cwd: FRONTEND });
  }
  log("Setup complete.");
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  setup();
}
