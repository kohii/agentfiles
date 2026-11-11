#!/usr/bin/env node
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const { createRequire } = require("node:module");
const { execFileSync } = require("node:child_process");
const { pathToFileURL } = require("node:url");

const repo = path.resolve(__dirname, "..");
const fixture = path.join(repo, "assets/viz/label-cases.html");

function options(argv) {
  const result = { source: "current", screenshot: null, width: 1280, height: 1000 };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === "--source") result.source = argv[++i];
    else if (arg === "--screenshot") result.screenshot = argv[++i] || path.join(os.tmpdir(), "viz-link-labels.png");
    else if (arg === "--width") result.width = Number(argv[++i]);
    else if (arg === "--height") result.height = Number(argv[++i]);
    else if (arg === "--help" || arg === "-h") {
      console.log("Usage: node scripts/test-viz-links.cjs [--source current|HEAD] [--screenshot [path]] [--width px] [--height px]");
      process.exit(0);
    } else throw new Error(`Unknown option: ${arg}`);
  }
  if (!result.source) throw new Error("--source requires current or HEAD");
  if (!Number.isFinite(result.width) || result.width < 100) throw new Error("--width must be at least 100");
  if (!Number.isFinite(result.height) || result.height < 100) throw new Error("--height must be at least 100");
  return result;
}

function gitHeadFile(relativePath) {
  return execFileSync("git", ["show", `HEAD:./${relativePath}`], { cwd: repo, encoding: "utf8" });
}

function loadPlaywright() {
  try {
    return require("playwright");
  } catch {
    // playwright-cli bundles Playwright for its own browser session. Reuse it when the
    // repository has no local dependency, so this regression check adds no package.
    const cli = execFileSync("which", ["playwright-cli"], { encoding: "utf8" }).trim();
    return createRequire(fs.realpathSync(cli))("playwright");
  }
}

const measurePage = () => {
  const rect = (r, pad = 0) => ({
    x: r.left - pad,
    y: r.top - pad,
    w: r.width + pad * 2,
    h: r.height + pad * 2,
  });
  const overlaps = (a, b) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
  const roots = [...document.querySelectorAll(".viz-links")];
  return roots.map((root, rootIndex) => {
    const id = root.id || `root-${rootIndex + 1}`;
    const rootRect = rect(root.getBoundingClientRect());
    const labels = [...root.querySelectorAll(".viz-link-label")].map((node) => {
      const stroke = Number.parseFloat(getComputedStyle(node).strokeWidth) || 0;
      return { text: node.textContent.trim(), rect: rect(node.getBoundingClientRect(), stroke / 2) };
    });
    const nodes = [...root.querySelectorAll("[data-node]")].map((node) => ({
      id: node.dataset.node,
      rect: rect(node.getBoundingClientRect()),
    }));
    const paths = [...root.querySelectorAll(".viz-link-path")].map((node, index) => {
      const length = node.getTotalLength();
      const stroke = (Number.parseFloat(getComputedStyle(node).strokeWidth) || 0) / 2;
      const count = Math.max(1, Math.ceil(length / 2));
      const segments = [];
      let previous = node.getPointAtLength(0);
      for (let i = 1; i <= count; i++) {
        const next = node.getPointAtLength((length * i) / count);
        const screen = (p) => {
          const point = node.ownerSVGElement.createSVGPoint();
          point.x = p.x;
          point.y = p.y;
          const mapped = point.matrixTransform(node.getScreenCTM());
          return { x: mapped.x, y: mapped.y };
        };
        const a = screen(previous);
        const b = screen(next);
        segments.push({
          x: Math.min(a.x, b.x) - stroke,
          y: Math.min(a.y, b.y) - stroke,
          w: Math.abs(b.x - a.x) + stroke * 2,
          h: Math.abs(b.y - a.y) + stroke * 2,
        });
        previous = next;
      }
      return { index, segments };
    });
    const violations = [];
    labels.forEach((label, i) => {
      if (label.rect.x < rootRect.x - 0.5 || label.rect.y < rootRect.y - 0.5 ||
          label.rect.x + label.rect.w > rootRect.x + rootRect.w + 0.5 ||
          label.rect.y + label.rect.h > rootRect.y + rootRect.h + 0.5) {
        violations.push(`label ${JSON.stringify(label.text)} extends outside the diagram`);
      }
      for (const node of nodes) {
        if (overlaps(label.rect, node.rect)) violations.push(`label ${JSON.stringify(label.text)} overlaps node ${node.id}`);
      }
      labels.slice(i + 1).forEach((other) => {
        if (overlaps(label.rect, other.rect)) violations.push(`label ${JSON.stringify(label.text)} overlaps label ${JSON.stringify(other.text)}`);
      });
      for (const path of paths) {
        if (path.segments.some((segment) => overlaps(label.rect, segment))) {
          violations.push(`label ${JSON.stringify(label.text)} overlaps link path ${path.index + 1}`);
        }
      }
    });

    const declarations = [...root.querySelectorAll(":scope > .viz-link")].map((decl, index) => ({
      index: index + 1,
      text: decl.textContent.trim(),
      from: decl.dataset.from,
      to: decl.dataset.to,
      both: decl.dataset.both != null,
      fromName: root.querySelector(`[data-node="${CSS.escape(decl.dataset.from)}"]`)?.getAttribute("aria-label") ||
        root.querySelector(`[data-node="${CSS.escape(decl.dataset.from)}"]`)?.textContent.trim(),
      toName: root.querySelector(`[data-node="${CSS.escape(decl.dataset.to)}"]`)?.getAttribute("aria-label") ||
        root.querySelector(`[data-node="${CSS.escape(decl.dataset.to)}"]`)?.textContent.trim(),
    }));
    const legend = root.nextElementSibling?.matches(".viz-links-legend") ? root.nextElementSibling : null;
    const rows = legend ? [...legend.querySelectorAll(":scope > li")].map((row) => ({
      number: row.querySelector(".viz-link-key")?.textContent.trim() || "",
      detail: row.querySelector("span + span")?.textContent.trim() || "",
      text: row.textContent.trim(),
    })) : [];
    const labelsByText = new Set(labels.map((label) => label.text));
    for (const declaration of declarations) {
      if (!declaration.text) continue;
      const number = `[${declaration.index}]`;
      const row = rows.find((item) => item.number === number);
      if (labelsByText.has(declaration.text)) continue;
      if (!row || !row.detail.includes(declaration.text)) {
        violations.push(`declaration ${declaration.index} text is missing from its numbered legend row`);
        continue;
      }
      const arrow = declaration.both ? "↔" : "→";
      if (!row.detail.includes(arrow) || !row.detail.includes(declaration.fromName) || !row.detail.includes(declaration.toName)) {
        violations.push(`legend row ${number} does not retain the endpoints and direction`);
      }
    }
    const numericOverflow = Number(root.dataset.labelOverflow);
    const unplacedNumbers = rows.filter((row) => !labelsByText.has(row.number)).length;
    if (!Number.isInteger(numericOverflow) || numericOverflow < 0) {
      violations.push("data-label-overflow is missing or not a non-negative integer");
    } else if (numericOverflow !== unplacedNumbers) {
      violations.push(`data-label-overflow is ${numericOverflow}; expected ${unplacedNumbers} labels without a diagram marker`);
    }
    if (!legend) {
      if (rows.length) violations.push("legend is not the root's immediate next sibling");
      if (declarations.some((decl) => !labelsByText.has(decl.text))) violations.push("an external legend is missing");
    } else if (legend.parentElement !== root.parentElement) {
      violations.push("legend is not a sibling of the diagram root");
    }
    if (root.id === "overflow" && numericOverflow === 0) violations.push("the impossible-placement fixture did not report overflow");

    return { id, labels: labels.length, declarations: declarations.length, legendRows: rows.length, overflow: numericOverflow, violations };
  });
};

async function main() {
  const opts = options(process.argv.slice(2));
  const { chromium } = loadPlaywright();
  const js = opts.source === "HEAD" ? gitHeadFile("assets/viz/viz.js") : fs.readFileSync(path.join(repo, "assets/viz/viz.js"), "utf8");
  const css = opts.source === "HEAD" ? gitHeadFile("assets/viz/viz.css") : fs.readFileSync(path.join(repo, "assets/viz/viz.css"), "utf8");
  if (!(["HEAD", "current"].includes(opts.source))) throw new Error("--source must be current or HEAD");

  const launchOptions = { headless: true };
  // Prefer Playwright's bundled browser. On machines where only Chrome is installed,
  // use that rather than downloading a second browser into the user's cache.
  if (!fs.existsSync(chromium.executablePath())) launchOptions.channel = "chrome";
  const browser = await chromium.launch(launchOptions);
  try {
    const page = await browser.newPage({ viewport: { width: opts.width, height: opts.height }, deviceScaleFactor: 1 });
    const pageErrors = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));
    await page.goto(pathToFileURL(fixture).href);
    await page.addStyleTag({ content: css });
    await page.addScriptTag({ content: js });
    await page.evaluate(() => window.vizReady);
    await page.waitForTimeout(60);

    let failures = [];
    for (const viewport of [
      { width: opts.width, height: opts.height, name: "initial" },
      { width: 390, height: 960, name: "narrow resize" },
      { width: 1360, height: 1000, name: "wide resize" },
    ]) {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      await page.waitForTimeout(60);
      const cases = await page.evaluate(measurePage);
      for (const testCase of cases) {
        console.log(`${testCase.violations.length ? "FAIL" : "PASS"} ${viewport.name} #${testCase.id}: ${testCase.labels} labels, ${testCase.legendRows} legend rows, overflow=${testCase.overflow}`);
        failures.push(...testCase.violations.map((message) => `${viewport.name} #${testCase.id}: ${message}`));
        if (viewport.name === "initial" && testCase.id === "long" && testCase.legendRows === 0) {
          failures.push("initial #long: the long-label fixture did not exercise legend fallback");
        }
      }
      if (opts.screenshot && viewport.name === "initial") {
        const screenshot = path.resolve(opts.screenshot === "true" ? path.join(os.tmpdir(), "viz-link-labels.png") : opts.screenshot);
        fs.mkdirSync(path.dirname(screenshot), { recursive: true });
        await page.screenshot({ path: screenshot, fullPage: true });
        console.log(`Screenshot: ${screenshot}`);
      }
    }
    if (pageErrors.length) failures.push(...pageErrors.map((message) => `browser error: ${message}`));
    if (failures.length) {
      console.error(`\n${failures.length} failure(s) (source=${opts.source}):`);
      failures.forEach((failure) => console.error(`- ${failure}`));
      process.exitCode = 1;
    } else {
      console.log(`All link label checks passed (source=${opts.source}).`);
    }
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});
