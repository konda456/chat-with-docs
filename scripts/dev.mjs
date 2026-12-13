// `npm run dev`: sets up on first run, validates env, then runs Django (:8000) and Next.js (:3000) together.
import { spawn, spawnSync } from "node:child_process";
import { BACKEND, FRONTEND, IS_WIN, NPM, VENV_PY, isSetUp, log, run } from "./common.mjs";
import { setup } from "./setup.mjs";

if (!isSetUp()) {
  log("First run detected - running setup ...");
  setup();
} else {
  run(VENV_PY, ["manage.py", "migrate", "--noinput", "-v", "0"], { cwd: BACKEND });
}

// Fail fast with a readable message if required env vars are missing.
const check = spawnSync(VENV_PY, ["manage.py", "check_env"], { cwd: BACKEND, stdio: "inherit" });
if (check.status !== 0) process.exit(1);

const children = [];
function start(name, color, cmd, args, cwd) {
  const child = spawn(cmd, args, { cwd, shell: IS_WIN && cmd.endsWith(".cmd"), env: { ...process.env, PYTHONUNBUFFERED: "1" } });
  const prefix = `\x1b[${color}m[${name}]\x1b[0m `;
  const pipe = (stream, out) =>
    stream.on("data", (buf) => {
      for (const line of buf.toString().split(/\r?\n/)) if (line.trim()) out.write(prefix + line + "\n");
    });
  pipe(child.stdout, process.stdout);
  pipe(child.stderr, process.stderr);
  child.on("exit", (code) => {
    log(`${name} exited (code ${code}). Stopping everything.`);
    shutdown(code ?? 1);
  });
  children.push(child);
}

let stopping = false;
function shutdown(code = 0) {
  if (stopping) return;
  stopping = true;
  for (const c of children) {
    if (c.exitCode !== null) continue;
    if (IS_WIN) spawnSync("taskkill", ["/pid", String(c.pid), "/T", "/F"], { stdio: "ignore" });
    else c.kill("SIGTERM");
  }
  process.exit(code);
}
process.on("SIGINT", () => shutdown(0));
process.on("SIGTERM", () => shutdown(0));

start("api", "35", VENV_PY, ["manage.py", "runserver", "127.0.0.1:8000"], BACKEND);
start("web", "32", NPM, ["run", "dev"], FRONTEND);
log("App: http://localhost:3000   (API: http://127.0.0.1:8000/api)");
