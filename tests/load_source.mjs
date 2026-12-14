// Builds one of the plugin's src/ modules for these tests, with the same Rollup preset as the real build
// (@decky/rollup), so React and @decky/ui become the SP_REACT and DFL globals the tests fill in.
import { rollup } from "rollup";
import deckyPlugin from "@decky/rollup";
import { mkdtempSync } from "fs";
import { tmpdir } from "os";
import { join } from "path";
import { fileURLToPath } from "url";

const ROOT = fileURLToPath(new URL("..", import.meta.url));

/** Bundles src/<name> into a temporary ES module and imports it. */
export async function loadSource(name) {
  const out = join(mkdtempSync(join(tmpdir(), "romm-deck-test-")), name.replace(/\.tsx?$/, ".mjs"));
  const config = deckyPlugin({}, ROOT);
  const bundle = await rollup({
    ...config,
    input: join(ROOT, "src", name),
    // the preset's first plugin empties dist/; a test build must leave the real one alone
    plugins: config.plugins.filter((p) => p && p.name !== "delete"),
    treeshake: false,  // keep every export, the tests call them directly
    onwarn: (w) => { if (w.code !== "CIRCULAR_DEPENDENCY") console.warn(w.message); },
  });
  await bundle.write({ file: out, format: "esm" });
  await bundle.close();
  return import(out);
}
