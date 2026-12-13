// `npm test` -> backend test suite. `npm run check` -> tests + frontend typecheck + lint.
import { BACKEND, FRONTEND, NPM, VENV_PY, isSetUp, log, run } from "./common.mjs";
import { setup } from "./setup.mjs";

const task = process.argv[2];
if (!isSetUp()) setup();

log("Backend tests (pytest, fake LLM + embedder, no API key needed) ...");
run(VENV_PY, ["-m", "pytest", "-q"], { cwd: BACKEND });

if (task === "check") {
  log("Frontend typecheck + lint ...");
  run(NPM, ["run", "typecheck"], { cwd: FRONTEND });
  run(NPM, ["run", "lint"], { cwd: FRONTEND });
}
log("All good.");
