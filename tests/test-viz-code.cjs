#!/usr/bin/env node
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const { execFileSync } = require("node:child_process");

// node scripts/test-viz-code.cjs [--source-head]
// CDN 接続が必要。失敗時の検証では highlight.js だけ通信を遮断する。
const repo = path.resolve(__dirname, "..");
const read = (file) => process.argv.includes("--source-head")
  ? execFileSync("git", ["show", `HEAD:${file}`], { cwd: repo, encoding: "utf8" })
  : fs.readFileSync(path.join(repo, file), "utf8");
let playwright;
try {
  playwright = require("playwright");
} catch {
  const cli = execFileSync("which", ["playwright-cli"], { encoding: "utf8" }).trim();
  playwright = createRequire(fs.realpathSync(cli))("playwright");
}

const fixture = `<pre class="viz-markdown" id="markdown">
### コードの表示


\`\`\`typescript
// 型と文字列
const label: string = "&lt;review&gt;";
\`\`\`

\`\`\`
def greet(name):
    return f"Hello, {name}!"
\`\`\`

\`\`\`text
const plain = "そのまま";
\`\`\`

\`\`\`unknown-language
&lt;script&gt;alert("コードとして表示")&lt;/script&gt;
\`\`\`

\`\`\`mermaid
flowchart LR
  A --> B
\`\`\`
</pre>
<pre><code class="language-bash">echo "hello"</code></pre>`;

async function main() {
  const { chromium } = playwright;
  const browser = await chromium.launch({
    headless: true,
    ...(fs.existsSync(chromium.executablePath()) ? {} : { channel: "chrome" }),
  });
  try {
    for (const offline of [false, true]) {
      const page = await browser.newPage();
      const errors = [];
      page.on("pageerror", (error) => errors.push(error.message));
      if (offline) await page.route("**/highlight.min.js", (route) => route.abort());
      await page.setContent(fixture);
      await page.addStyleTag({ content: read("assets/viz/viz.css") });
      await page.addScriptTag({ content: read("assets/viz/viz.js") });
      await page.evaluate(() => window.vizReady);
      const blocks = page.locator("pre > code");
      assert.equal(await blocks.count(), 5);
      assert.equal(await blocks.nth(0).textContent(), '// 型と文字列\nconst label: string = "<review>";\n');
      assert.equal(await blocks.nth(3).textContent(), '<script>alert("コードとして表示")</script>\n');
      assert.equal(await page.locator("#markdown script").count(), 0);
      assert.equal(await page.locator(".viz-mermaid-body svg").count(), 1);
      assert.equal(await blocks.nth(2).locator("span").count(), 0);
      assert.equal(await blocks.nth(3).locator("span").count(), 0);
      if (offline) {
        assert.equal(await page.locator(".hljs").count(), 0);
      } else {
        for (const index of [0, 1, 4]) assert.ok(await blocks.nth(index).locator("span").count() > 0);
        const colors = [];
        for (const colorScheme of ["light", "dark"]) {
          await page.emulateMedia({ colorScheme });
          colors.push(await page.locator(".hljs-keyword").first().evaluate((node) => getComputedStyle(node).color));
          await page.locator("#markdown").screenshot({ path: `/tmp/viz-code-${colorScheme}.png` });
        }
        assert.notEqual(colors[0], colors[1]);
      }
      assert.deepEqual(errors, []);
      console.log(`PASS ${offline ? "CDN failure preserves code and Mermaid" : "language, auto detection, plaintext, unknown language, HTML escaping, Mermaid, light/dark"}`);
      await page.close();
    }
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
