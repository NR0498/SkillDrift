import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const winVenvPython = path.resolve(".venv", "Scripts", "python.exe");
const unixVenvPython = path.resolve(".venv", "bin", "python");
const pythonBin = fs.existsSync(winVenvPython)
  ? winVenvPython
  : fs.existsSync(unixVenvPython)
    ? unixVenvPython
    : "python";

const healthUrl = "http://127.0.0.1:8123/health";

async function waitForHealth(timeoutMs = 25_000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const resp = await fetch(healthUrl);
      if (resp.ok) return;
    } catch {
      // Server still booting.
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Timed out waiting for E2E server at ${healthUrl}`);
}

const server = spawn(pythonBin, ["tests/e2e/seed_server.py"], {
  stdio: "ignore",
});

try {
  await waitForHealth();
  const pwCli = path.resolve("node_modules", "@playwright", "test", "cli.js");
  const exitCode = await new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [pwCli, "test", ...process.argv.slice(2)], {
      stdio: "inherit",
    });
    child.on("error", reject);
    child.on("exit", (code) => resolve(code ?? 1));
  });
  process.exitCode = exitCode;
} finally {
  server.kill("SIGKILL");
}
