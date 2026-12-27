// All browser tests in five parts at the same time. One part alone, for a small computer: npm run e2e -- 2/3
// One test: npx playwright test -g "name"
import { spawn } from "node:child_process";
import { rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const only = process.argv[2];
if (only && !/^[1-9]\/[1-9]$/.test(only)) { console.log(`Not a part: ${only}. Example: 2/3`); process.exit(1); }
const shards = only ? [only] : ["1/5", "2/5", "3/5", "4/5", "5/5"];
rmSync(join(root, "e2e/.data"), { recursive: true, force: true });   // chats of earlier runs pile up and slow every test
const codes = await Promise.all(shards.map((shard, part) => new Promise((resolve) => {
  const child = spawn(process.execPath, [join(root, "node_modules/@playwright/test/cli.js"), "test", `--shard=${shard}`],
    { cwd: root, env: { ...process.env, E2E_PART: String(part) } });
  let output = "";
  for (const s of [child.stdout, child.stderr]) s.on("data", (d) => { output += d; });
  child.on("error", (e) => { console.log(String(e)); resolve(1); });
  child.on("close", (code) => { console.log(output); resolve(code); });
})));
process.exit(codes.some((code) => code !== 0) ? 1 : 0);
