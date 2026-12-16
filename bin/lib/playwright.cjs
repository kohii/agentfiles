"use strict";

// Playwright を、手元の依存が無ければ PATH 上の playwright-cli が同梱するものから読み込む。
// PATH の先頭がバージョン管理ツールの shim だと実体の場所が分からないので、全候補を順に試す。

const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");

function loadPlaywright() {
  try {
    return require("playwright");
  } catch {}
  for (const dir of (process.env.PATH || "").split(path.delimiter)) {
    const cli = path.join(dir, "playwright-cli");
    try {
      return createRequire(fs.realpathSync(cli))("playwright");
    } catch {}
  }
  throw new Error("Playwright が見つからない。playwright か @playwright/cli を入れる");
}

module.exports = { loadPlaywright };
