// The fast checks: lint and unit tests, all at the same time. Browser tests: npm run e2e
import { spawn } from "node:child_process";
import { delimiter, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const python = join(root, "..", "venv", "Scripts", "python.exe");
const paths = [root, join(root, "tests"), join(root, "../src/terminal"), join(root, "../tools")].join(delimiter);
const unit = (name) => ["unit " + name, python, ["-X", "utf8", "-m", "unittest", name]];
const jobs = [
  ["eslint", process.execPath, [join(root, "node_modules/eslint/bin/eslint.js"), "."]],
  ["ruff", python, ["-m", "ruff", "check", "--config", "ruff.toml", "--exclude", "node_modules", ".", "../tools"]],
  unit("test_files"), unit("test_backup"), unit("test_app"), unit("test_agent.Answer"), unit("test_agent.Messages"), unit("test_agent.Addresses"), unit("test_computer"), unit("test_drawing.Drawing"), unit("test_drawing.Editing"), unit("test_server.Api"), unit("test_server.Pictures"), unit("test_server.Engine"), unit("test_mcp_filter"), unit("test_prepare"), unit("test_install"),
];

const results = await Promise.all(jobs.map(([name, command, args]) => new Promise((resolve) => {
  const child = spawn(command, args, { cwd: name.startsWith("unit") ? join(root, "tests") : root, env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONPATH: paths } });
  let output = "";
  for (const s of [child.stdout, child.stderr]) s.on("data", (d) => { output += d; });
  child.on("error", (e) => resolve([name, 1, String(e)]));
  child.on("close", (code) => resolve([name, code, output]));
})));

for (const [name, code, output] of results) {
  const count = /Ran \d+ tests? in \S+/.exec(output)?.[0] ?? "";
  console.log(`${code === 0 ? "ok  " : "FAIL"} ${name} ${count}`);
  if (code !== 0) console.log(output);
}
process.exit(results.some(([, code]) => code !== 0) ? 1 : 0);
