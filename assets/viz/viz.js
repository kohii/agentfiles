/*
 * viz.js — visualize / review-map の描画部品。書式は viz-new --parts。
 *
 * JS が動かなくても元の HTML が読める形に拡張する。書式は viz-new --parts、実例は demo.html。
 */
(() => {
  "use strict";

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  };

  const COLORS = { ok: "is-ok", warn: "is-warn", bad: "is-bad", info: "is-info", mute: "is-mute" };

  // ------------------------------------------------------ markdown / mermaid

  function replacement(pre, className) {
    const root = el("div");
    for (const attr of pre.attributes) root.setAttribute(attr.name, attr.value);
    root.classList.remove("viz-markdown", "viz-mermaid");
    root.classList.add(className);
    return root;
  }

  function renderFailure(node, message, error) {
    node.after(el("p", "viz-render-error", message + "（原文を表示しています）"));
    console.warn(message, error);
  }

  async function enhanceMarkdown() {
    const blocks = [...document.querySelectorAll("pre.viz-markdown")];
    if (!blocks.length) return;
    try {
      const { default: MarkdownIt } = await import("https://cdn.jsdelivr.net/npm/markdown-it@15.0.3/dist/browser/markdown-it.esm.min.mjs");
      const md = new MarkdownIt({ html: false });
      for (const pre of blocks) {
        const root = replacement(pre, "viz-markdown-body");
        root.innerHTML = md.render(pre.textContent);
        root.querySelectorAll("pre > code.language-mermaid").forEach((code) => {
          const diagram = el("pre", "viz-mermaid", code.textContent);
          code.parentElement.replaceWith(diagram);
        });
        root.querySelectorAll('a[href^="https://"], a[href^="http://"]').forEach((a) => {
          a.target = "_blank";
          a.rel = "noopener noreferrer";
        });
        pre.replaceWith(root);
      }
    } catch (error) {
      blocks.filter((pre) => pre.isConnected).forEach((pre) => renderFailure(pre, "Markdown を描画できませんでした", error));
    }
  }

  async function enhanceMermaid() {
    const blocks = [...document.querySelectorAll("pre.viz-mermaid")];
    if (!blocks.length) return;
    let mermaid;
    try {
      ({ default: mermaid } = await import("https://cdn.jsdelivr.net/npm/mermaid@12.4.1/dist/mermaid.esm.min.mjs"));
      // 図だけ明るいまま取り残されないように、OS の設定に合わせて theme を選ぶ
      const dark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
      mermaid.initialize({
        startOnLoad: false,
        securityLevel: "strict",
        suppressErrorRendering: true,
        theme: dark ? "dark" : "default",
        darkMode: !!dark,
      });
    } catch (error) {
      blocks.forEach((pre) => renderFailure(pre, "Mermaid を読み込めませんでした", error));
      return;
    }
    let sequence = 0;
    for (const pre of blocks) {
      const root = replacement(pre, "viz-mermaid-body");
      let id;
      do { id = "viz-mermaid-svg-" + ++sequence; } while (document.getElementById(id));
      try {
        const { svg } = await mermaid.render(id, pre.textContent);
        root.innerHTML = svg;
        pre.replaceWith(root);
      } catch (error) {
        renderFailure(pre, "Mermaid の図を描画できませんでした", error);
      }
    }
  }

  async function enhanceCode() {
    const blocks = [...document.querySelectorAll("pre > code")];
    if (!blocks.length) return;
    try {
      const { default: hljs } = await import("https://cdn.jsdelivr.net/gh/highlightjs/cdn-release@11.12.0/build/es/highlight.min.js");
      blocks.forEach((code) => hljs.highlightElement(code));
    } catch (error) {
      console.warn("シンタックスハイライトを読み込めませんでした（本文は表示しています）", error);
    }
  }

  // ---------------------------------------------------------------- diff

  // unified diff を行の配列に読み替える。@@ が無い断片でも受け付ける。
  function parseDiff(text) {
    const rows = [];
    let file = null;
    let oldLn = null;
    let newLn = null;

    for (const line of text.replace(/\n$/, "").split("\n")) {
      const git = /^diff --git a\/(.+) b\/(.+)$/.exec(line);
      if (git) {
        file = git[2];
        continue;
      }
      if (/^(index |similarity |rename |new file |deleted file |old mode |new mode |Binary )/.test(line)) continue;
      if (/^(--- |\+\+\+ )/.test(line)) continue;
      if (/^\\ No newline/.test(line)) continue;

      const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$/.exec(line);
      if (hunk) {
        oldLn = Number(hunk[1]);
        newLn = Number(hunk[2]);
        rows.push({ type: "hunk", text: hunk[3].trim() });
        continue;
      }
      if (line.startsWith("+")) {
        rows.push({ type: "add", newLn: newLn, text: line.slice(1) });
        if (newLn != null) newLn++;
      } else if (line.startsWith("-")) {
        rows.push({ type: "del", oldLn: oldLn, text: line.slice(1) });
        if (oldLn != null) oldLn++;
      } else {
        rows.push({ type: "ctx", oldLn: oldLn, newLn: newLn, text: line.replace(/^ /, "") });
        if (oldLn != null) oldLn++;
        if (newLn != null) newLn++;
      }
    }
    return { rows, file };
  }

  // 長い文脈行の連なりを畳む。両端 keep 行だけ残す。
  function foldRanges(rows, keep) {
    const ranges = [];
    let start = -1;
    const flush = (end) => {
      if (start >= 0 && end - start > keep * 2 + 1) {
        ranges.push([start + keep, end - keep]);
      }
      start = -1;
    };
    rows.forEach((row, i) => {
      if (row.type === "ctx") {
        if (start < 0) start = i;
      } else {
        flush(i);
      }
    });
    flush(rows.length);
    return ranges;
  }

  function enhanceDiff(pre) {
    const { rows, file } = parseDiff(pre.textContent);
    const name = pre.dataset.file || file;
    const href = pre.dataset.href;
    const keepRaw = pre.dataset.context;
    const keep = keepRaw === "all" ? -1 : keepRaw ? Number(keepRaw) : 3;

    const root = el("div", "viz-diff-root");

    if (name || href) {
      const head = el("div", "viz-diff-head");
      if (href) {
        const a = el("a", null, name || href);
        a.href = href;
        a.target = "_blank";
        a.rel = "noopener";
        head.append(a);
      } else {
        head.append(el("span", null, name));
      }
      const adds = rows.filter((r) => r.type === "add").length;
      const dels = rows.filter((r) => r.type === "del").length;
      const stat = el("span", "viz-diff-stat");
      stat.append(el("span", "add", `+${adds}`), document.createTextNode(" "), el("span", "del", `−${dels}`));
      head.append(stat);
      root.append(head);
    }

    const table = el("table", "viz-diff-body");
    const tbody = el("tbody");
    const trs = rows.map((row) => {
      const tr = el("tr", "viz-diff-" + row.type);
      if (row.type === "hunk") {
        const td = el("td", null, row.text || "…");
        td.colSpan = 3;
        tr.append(td);
      } else {
        tr.append(
          el("td", "viz-ln", row.oldLn != null && row.type !== "add" ? String(row.oldLn) : ""),
          el("td", "viz-ln", row.newLn != null && row.type !== "del" ? String(row.newLn) : ""),
          el("td", "viz-code", (row.type === "add" ? "+" : row.type === "del" ? "−" : " ") + row.text),
        );
      }
      tbody.append(tr);
      return tr;
    });

    if (keep >= 0) {
      for (const [from, to] of foldRanges(rows, keep)) {
        const hidden = trs.slice(from, to);
        hidden.forEach((tr) => (tr.hidden = true));
        const fold = el("tr", "viz-diff-fold");
        const td = el("td");
        td.colSpan = 3;
        const btn = el("button", null, `⋯ ${hidden.length} 行`);
        btn.type = "button";
        btn.addEventListener("click", () => {
          hidden.forEach((tr) => (tr.hidden = false));
          fold.remove();
        });
        td.append(btn);
        fold.append(td);
        tbody.insertBefore(fold, hidden[0]);
      }
    }

    table.append(tbody);
    root.append(table);
    pre.replaceWith(root);
  }

  // ---------------------------------------------------------------- tree

  // "+ packages/a/b.ts   +12 -3   一言" のような行をノードに読み替える
  function parseTreeLine(raw) {
    const line = raw.trim();
    if (!line) return null;
    let status = "";
    let rest = line;
    const mark = /^([+\-~.])\s+(.*)$/.exec(line);
    if (mark) {
      status = { "+": "add", "-": "del", "~": "", ".": "skip" }[mark[1]];
      rest = mark[2];
    }
    const parts = rest.split(/\s{2,}/);
    const path = parts.shift();
    let meta = parts.join("  ");
    let stat = null;
    const statM = /^([+-]\d+(?:\s+[+-]\d+)?)\s*/.exec(meta);
    if (statM) {
      stat = statM[1];
      meta = meta.slice(statM[0].length);
    }
    return { path, status, stat, note: meta.trim() };
  }

  function buildTree(entries) {
    const root = { children: new Map() };
    for (const e of entries) {
      const segs = e.path.replace(/\/$/, "").split("/").filter(Boolean);
      let node = root;
      segs.forEach((seg, i) => {
        if (!node.children.has(seg)) node.children.set(seg, { name: seg, children: new Map() });
        node = node.children.get(seg);
        if (i === segs.length - 1) Object.assign(node, { status: e.status, stat: e.stat, note: e.note });
      });
    }
    return root;
  }

  function renderTree(root) {
    const out = el("div", "viz-tree-root");

    const walk = (node, prefix) => {
      const kids = [...node.children.values()];
      kids.forEach((kid, i) => {
        const last = i === kids.length - 1;
        // 子が1つだけのディレクトリは連結して1行に潰す
        let label = kid.name;
        let cur = kid;
        while (cur.children.size === 1 && !cur.note && !cur.stat && !cur.status) {
          cur = [...cur.children.values()][0];
          label += "/" + cur.name;
        }
        const isDir = cur.children.size > 0;
        const row = el("div", "viz-tree-row" + (cur.status ? " is-" + cur.status : ""));

        const nameCell = el("span", "viz-tree-name");
        nameCell.append(el("span", "viz-tree-prefix", prefix + (last ? "└─ " : "├─ ")));
        const parts = label.split("/");
        const leaf = parts.pop();
        if (parts.length) nameCell.append(el("span", "viz-tree-dir", parts.join("/") + "/"));
        nameCell.append(el("span", isDir ? "viz-tree-dir" : "viz-tree-leaf", leaf + (isDir ? "/" : "")));

        const statCell = el("span", "viz-tree-stat");
        if (cur.stat) {
          for (const tok of cur.stat.split(/\s+/)) {
            statCell.append(el("span", tok.startsWith("+") ? "add" : "del", tok), document.createTextNode(" "));
          }
        }

        row.append(nameCell, statCell, el("span", "viz-tree-note", cur.note || ""));
        out.append(row);

        if (isDir) walk(cur, prefix + (last ? "   " : "│  "));
      });
    };

    walk(root, "");
    return out;
  }

  function enhanceTree(pre) {
    const entries = pre.textContent.split("\n").map(parseTreeLine).filter(Boolean);
    if (!entries.length) return;
    pre.replaceWith(renderTree(buildTree(entries)));
  }

  // ---------------------------------------------------------------- seq

  function enhanceSeq(node) {
    const raw = node.dataset.actors || "";
    const actors = (raw.includes("|") ? raw.split("|") : raw.split(",")).map((s) => s.trim()).filter(Boolean);
    if (actors.length < 2) return;
    const center = (i) => ((i + 0.5) * 100) / actors.length;

    const root = el("div", "viz-seq-root");
    const head = el("div", "viz-seq-actors");
    actors.forEach((a) => head.append(el("div", "viz-seq-actor", a)));
    root.append(head);

    const body = el("div", "viz-seq-body");
    actors.forEach((_, i) => {
      const life = el("div", "viz-seq-lifeline");
      life.style.left = center(i) + "%";
      body.append(life);
    });

    for (const src of [...node.children]) {
      const color = COLORS[src.dataset.color] || "";

      if (src.dataset.note != null) {
        body.append(el("div", "viz-seq-note " + color, src.dataset.note));
        continue;
      }
      const from = actors.indexOf(src.dataset.from);
      const to = actors.indexOf(src.dataset.to);
      if (from < 0 || to < 0) continue;

      const kind = src.dataset.kind || "";
      const self = from === to;
      const msg = el("div", "viz-seq-msg " + color + (kind === "return" ? " is-dashed" : "") + (self ? " is-self" : ""));
      const label = el("span", "label", src.textContent.trim());
      const line = el("div", "line");
      const headMark = el("div", "head " + (self || to > from ? "r" : "l"));

      if (self) {
        line.style.left = center(from) + "%";
        line.style.width = "40px";
        label.style.left = `calc(${center(from)}% + 52px)`;
        headMark.style.left = `calc(${center(from)}% + 34px)`;
        headMark.style.top = "35px";
        headMark.className = "head l";
      } else {
        const lo = Math.min(center(from), center(to));
        const hi = Math.max(center(from), center(to));
        line.style.left = lo + "%";
        line.style.width = hi - lo + "%";
        label.style.left = (lo + hi) / 2 + "%";
        headMark.style.left = to > from ? `calc(${hi}% - 7px)` : lo + "%";
      }
      msg.append(label, line, headMark);
      body.append(msg);
    }

    root.append(body);
    node.replaceWith(root);
  }

  // ---------------------------------------------------------------- links

  const SVGNS = "http://www.w3.org/2000/svg";
  const svgEl = (tag, cls) => {
    const n = document.createElementNS(SVGNS, tag);
    if (cls) n.setAttribute("class", cls);
    return n;
  };

  // 矩形の内側の点 p から向き d に進んで縁に出る点。直線（斜めも）の端はここで決まる
  function exitPoint(r, p, d) {
    const tx = d[0] ? ((d[0] > 0 ? r.x + r.w : r.x) - p[0]) / d[0] : Infinity;
    const ty = d[1] ? ((d[1] > 0 ? r.y + r.h : r.y) - p[1]) / d[1] : Infinity;
    const t = Math.max(0, Math.min(tx, ty));
    return [p[0] + d[0] * t, p[1] + d[1] * t];
  }

  // 直交ルートと曲線をどの向きで結ぶか。中心の比較ではなく矩形の隙間で決めるので、
  // 幅の違う箱が上下に並んでいても自分の内側を横切らない。h: 左右の辺を使う、fwd: 右または下へ向かう
  function routeAxis(a, b) {
    const gapX = Math.max(b.x - (a.x + a.w), a.x - (b.x + b.w));
    const gapY = Math.max(b.y - (a.y + a.h), a.y - (b.y + b.h));
    const dx = b.x + b.w / 2 - (a.x + a.w / 2);
    const dy = b.y + b.h / 2 - (a.y + a.h / 2);
    const h = gapX > 0 || gapY > 0 ? gapX >= gapY : Math.abs(dx) >= Math.abs(dy);
    return { h, fwd: h ? dx >= 0 : dy >= 0 };
  }

  // 辺に沿った座標の範囲。h のとき辺は左右なので y、そうでなければ x
  const sideRange = (r, h) => (h ? [r.y, r.y + r.h] : [r.x, r.x + r.w]);
  const sideCenter = (r, h) => (h ? r.y + r.h / 2 : r.x + r.w / 2);

  // 同じ辺を使う線の出入り口を決める（link.ua / link.ub に辺沿いの座標、link.k に束の中の順位）。
  // 複数本が集まる辺では等間隔に散らし、相手の位置順に並べて交差を避ける。
  // 1本だけの辺は相手の出入り口に揃えて、揃えられるなら真っ直ぐな線にする
  function placeAnchors(links) {
    const groups = new Map();
    for (const l of links) {
      if (!l.route) continue;
      for (const end of ["a", "b"]) {
        const key = l.key[end];
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push({ link: l, end });
      }
    }
    const own = (e) => (e.end === "a" ? e.link.a : e.link.b);
    const other = (e) => (e.end === "a" ? e.link.b : e.link.a);

    const singles = [];
    for (const ends of groups.values()) {
      if (ends.length === 1) {
        singles.push(ends[0]);
        continue;
      }
      const h = ends[0].link.route.h;
      const [lo, hi] = sideRange(own(ends[0]), h);
      const mine = sideCenter(own(ends[0]), h);
      // 束の中心は、相手と重なる範囲の中央（重ならない相手は自分の中央）の平均。
      // そこから固定間隔で散らすと、高さの違う箱どうしでも両端の出入り口が揃って線が真っ直ぐになる
      const aligned = ends.map((e) => {
        const [olo, ohi] = sideRange(other(e), h);
        const ilo = Math.max(lo, olo);
        const ihi = Math.min(hi, ohi);
        return ilo < ihi ? (ilo + ihi) / 2 : mine;
      });
      const center = aligned.reduce((s, v) => s + v, 0) / aligned.length;
      ends.sort((p, q) => sideCenter(other(p), h) - sideCenter(other(q), h));
      ends.forEach((e, i) => {
        const u = center + (i - (ends.length - 1) / 2) * 16;
        e.link["u" + e.end] = Math.min(hi - 6, Math.max(lo + 6, u));
      });
      // 遠い相手ほど手前で曲がると、束の中で線が交差しない（同じ距離なら同じ深さで対称に）。
      // 同じ距離で同じ向きに進む線どうしは、進む向きの後ろ側にある線を奥で曲げて重ねない
      const dist = (e) => Math.round(Math.abs(sideCenter(other(e), h) - mine));
      const ranks = [...new Set(ends.map(dist))].sort((p, q) => q - p);
      for (const e of ends) {
        if (e.end !== "a" && e.link.k != null) continue;
        const ties = ends.filter((t) => dist(t) === dist(e));
        const ahead = Math.sign(sideCenter(other(e), h) - mine);
        e.link.k = ranks.indexOf(dist(e)) - (ranks.length - 1) / 2 - ahead * (ties.indexOf(e) - (ties.length - 1) / 2) * 0.5;
      }
    }
    for (const e of singles) {
      const l = e.link;
      const h = l.route.h;
      const [lo, hi] = sideRange(own(e), h);
      const [olo, ohi] = sideRange(other(e), h);
      const inset = Math.min(12, (hi - lo) / 4);
      const target = l["u" + (e.end === "a" ? "b" : "a")];
      if (target != null && target >= lo + inset && target <= hi - inset) {
        l["u" + e.end] = target;
      } else {
        const ilo = Math.max(lo, olo);
        const ihi = Math.min(hi, ohi);
        l["u" + e.end] = ilo < ihi ? (ilo + ihi) / 2 : (lo + hi) / 2;
      }
    }

    // 同じ2箱を結ぶ直線は中心線に垂直な向きへ等間隔にずらす（link.o）。
    // ずらす向きは箱の名前順で決めるので、往復でも同じ側に揃って平行になる
    const pairs = new Map();
    for (const l of links) {
      if (l.route) continue;
      const key = [l.from, l.to].sort().join("|");
      if (!pairs.has(key)) pairs.set(key, []);
      pairs.get(key).push(l);
    }
    for (const ls of pairs.values()) {
      if (ls.length < 2) continue;
      ls.forEach((l, i) => (l.o = (i - (ls.length - 1) / 2) * 16 * (l.from < l.to ? 1 : -1)));
    }
  }

  function linkPath(l) {
    const { shape, a, b, route } = l;
    if (route) {
      const { h, fwd } = route;
      const p1 = h ? [fwd ? a.x + a.w : a.x, l.ua] : [l.ua, fwd ? a.y + a.h : a.y];
      const p2 = h ? [fwd ? b.x : b.x + b.w, l.ub] : [l.ub, fwd ? b.y : b.y + b.h];
      const i = h ? 0 : 1;
      if (shape === "elbow") {
        const lo = Math.min(p1[i], p2[i]);
        const hi = Math.max(p1[i], p2[i]);
        // 束の中では曲がる位置をずらして、横に走る線どうしが重ならないようにする
        const m = Math.min(hi - 4, Math.max(lo + 4, (lo + hi) / 2 + (fwd ? 1 : -1) * (l.k || 0) * 10));
        return h ? `M${p1} H${m} V${p2[1]} H${p2[0]}` : `M${p1} V${m} H${p2[0]} V${p2[1]}`;
      }
      const k = 0.45 * Math.abs(p2[i] - p1[i]);
      const dir = fwd ? 1 : -1;
      const c1 = h ? [p1[0] + dir * k, p1[1]] : [p1[0], p1[1] + dir * k];
      const c2 = h ? [p2[0] - dir * k, p2[1]] : [p2[0], p2[1] - dir * k];
      return `M${p1} C${c1} ${c2} ${p2}`;
    }
    const ca = [a.x + a.w / 2, a.y + a.h / 2];
    const cb = [b.x + b.w / 2, b.y + b.h / 2];
    const len = Math.hypot(cb[0] - ca[0], cb[1] - ca[1]) || 1;
    const d = [(cb[0] - ca[0]) / len, (cb[1] - ca[1]) / len];
    const o = l.o || 0;
    const pa = [ca[0] - d[1] * o, ca[1] + d[0] * o];
    const pb = [cb[0] - d[1] * o, cb[1] + d[0] * o];
    return `M${exitPoint(a, pa, d)} L${exitPoint(b, pb, [-d[0], -d[1]])}`;
  }

  // path の端の向きに合わせた三角。marker より色の扱いが素直
  function arrowHead(path, atEnd) {
    const total = path.getTotalLength();
    const tip = path.getPointAtLength(atEnd ? total : 0);
    const back = path.getPointAtLength(atEnd ? Math.max(0, total - 6) : Math.min(total, 6));
    const ang = Math.atan2(tip.y - back.y, tip.x - back.x);
    const cos = Math.cos(ang);
    const sin = Math.sin(ang);
    const head = svgEl("path", "viz-link-head");
    head.setAttribute(
      "d",
      `M${tip.x},${tip.y}` +
        ` L${tip.x - 8 * cos + 4 * sin},${tip.y - 8 * sin - 4 * cos}` +
        ` L${tip.x - 8 * cos - 4 * sin},${tip.y - 8 * sin + 4 * cos} Z`,
    );
    return head;
  }

  const overlaps = (a, b) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;

  // 候補は線の中央付近から探す。文字の縁取りと余白も衝突判定に含める。
  function labelPosition(size, path, bounds, obstacles) {
    const length = path.getTotalLength();
    for (const fraction of [0.5, 0.35, 0.65, 0.2, 0.8]) {
      const at = length * fraction;
      const p = path.getPointAtLength(at);
      const before = path.getPointAtLength(Math.max(0, at - 3));
      const after = path.getPointAtLength(Math.min(length, at + 3));
      const horizontal = Math.abs(after.x - before.x) >= Math.abs(after.y - before.y);
      const above = { x: p.x - size.w / 2, y: p.y - size.h - 5, ...size };
      const below = { x: p.x - size.w / 2, y: p.y + 5, ...size };
      const right = { x: p.x + 5, y: p.y - size.h / 2, ...size };
      const left = { x: p.x - size.w - 5, y: p.y - size.h / 2, ...size };
      for (const rect of horizontal ? [above, below] : [right, left]) {
        if (rect.x < 0 || rect.y < 0 || rect.x + rect.w > bounds.w || rect.y + rect.h > bounds.h) continue;
        if (!obstacles.some((obstacle) => overlaps(rect, obstacle))) return rect;
      }
    }
    return null;
  }

  // 曲線も短い区間の矩形に分け、ラベルが線や矢印を隠すのを避ける。
  function pathObstacles(path) {
    const length = path.getTotalLength();
    const count = Math.max(1, Math.ceil(length / 4));
    const boxes = [];
    let previous = path.getPointAtLength(0);
    for (let i = 1; i <= count; i++) {
      const next = path.getPointAtLength(length * i / count);
      boxes.push({ x: Math.min(previous.x, next.x) - 1, y: Math.min(previous.y, next.y) - 1,
        w: Math.abs(next.x - previous.x) + 2, h: Math.abs(next.y - previous.y) + 2 });
      previous = next;
    }
    return boxes;
  }

  function placeLinkLabels(svg, links, bounds, obstacles, nodes, legend) {
    let overflow = 0;
    links.forEach((link, index) => {
      const text = link.decl.textContent.trim();
      if (!text) return;
      const label = svgEl("text", "viz-link-label " + (COLORS[link.decl.dataset.color] || ""));
      svg.append(label);
      const place = (value) => {
        label.textContent = value;
        label.setAttribute("x", 0);
        label.setAttribute("y", 0);
        const box = label.getBBox();
        const rect = labelPosition({ w: box.width + 8, h: box.height + 8 }, link.path, bounds, obstacles);
        if (!rect) return false;
        label.setAttribute("x", rect.x + 4 - box.x);
        label.setAttribute("y", rect.y + 4 - box.y);
        obstacles.push(rect);
        return true;
      };
      if (place(text)) return;

      const number = `[${index + 1}]`;
      if (!place(number)) {
        label.remove();
        overflow++;
      }
      const nodeName = (id) => {
        const node = nodes.get(id);
        return node.getAttribute("aria-label") || node.textContent.trim().replace(/\s+/g, " ") || id;
      };
      const row = el("li");
      row.append(el("span", "viz-link-key " + (COLORS[link.decl.dataset.color] || ""), number));
      row.append(el("span", null, `${nodeName(link.from)} ${link.decl.dataset.both != null ? "↔" : "→"} ${nodeName(link.to)}：${text}`));
      legend.append(row);
    });
    return overflow;
  }

  function drawLinks(root, legend) {
    let svg = root.querySelector(":scope > .viz-links-svg");
    if (!svg) {
      svg = svgEl("svg", "viz-links-svg");
      root.append(svg);
    }
    svg.textContent = "";

    const base = root.getBoundingClientRect();
    const rectOf = (node) => {
      const r = node.getBoundingClientRect();
      return { x: r.left - base.left, y: r.top - base.top, w: r.width, h: r.height };
    };
    const nodes = new Map();
    root.querySelectorAll("[data-node]").forEach((n) => nodes.set(n.dataset.node, n));

    const links = [];
    for (const decl of root.querySelectorAll(".viz-link")) {
      const na = nodes.get(decl.dataset.from);
      const nb = nodes.get(decl.dataset.to);
      if (!na || !nb) continue;
      const shape = decl.dataset.shape;
      const l = { decl, shape, from: decl.dataset.from, to: decl.dataset.to, a: rectOf(na), b: rectOf(nb) };
      if (shape === "elbow" || shape === "curve") {
        l.route = routeAxis(l.a, l.b);
        const { h, fwd } = l.route;
        const sides = h ? ["left", "right"] : ["top", "bottom"];
        l.key = { a: decl.dataset.from + "|" + sides[fwd ? 1 : 0], b: decl.dataset.to + "|" + sides[fwd ? 0 : 1] };
      }
      links.push(l);
    }
    placeAnchors(links);

    const obstacles = [...nodes.values()].map(rectOf);
    root.querySelectorAll(".frame-label").forEach((node) => obstacles.push(rectOf(node)));

    for (const l of links) {
      const { decl } = l;
      const g = svgEl("g", COLORS[decl.dataset.color] || "");
      const path = svgEl("path", "viz-link-path" + (decl.dataset.dashed != null ? " is-dashed" : ""));
      path.setAttribute("d", linkPath(l));
      g.append(path);
      svg.append(g);  // 長さの計測は文書に入ってからでないとできない

      g.append(arrowHead(path, true));
      if (decl.dataset.both != null) g.append(arrowHead(path, false));
      l.path = path;
      obstacles.push(...pathObstacles(path));
      g.querySelectorAll(".viz-link-head").forEach((head) => obstacles.push(rectOf(head)));
    }
    legend.replaceChildren();
    root.dataset.labelOverflow = String(placeLinkLabels(svg, links, { w: base.width, h: base.height }, obstacles, nodes, legend));
    legend.hidden = !legend.childElementCount;
  }

  function enhanceLinks(root) {
    const legend = el("ul", "viz-links-legend");
    legend.setAttribute("aria-label", "接続線の説明");
    legend.hidden = true;
    root.after(legend);
    const draw = () => drawLinks(root, legend);
    draw();
    if (typeof ResizeObserver === "function") {
      const ro = new ResizeObserver(draw);
      ro.observe(root);
      root.querySelectorAll("[data-node]").forEach((n) => ro.observe(n));
    }
    window.addEventListener("resize", draw);
    root.addEventListener("toggle", draw, true);
    if (document.fonts) document.fonts.ready.then(draw);
  }

  // ---------------------------------------------------------------- toc

  function buildToc(nav) {
    const levels = nav.dataset.levels === "2" ? "h2" : "h2, h3";
    const heads = [...document.querySelectorAll(levels)].filter((h) => !nav.contains(h));
    if (!heads.length) return;

    const links = heads.map((h, i) => {
      if (!h.id) h.id = "sec-" + (i + 1);
      const a = el("a", h.tagName === "H3" ? "lv3" : "lv2", h.textContent.trim());
      a.href = "#" + h.id;
      nav.append(a);
      return a;
    });

    const seen = new Set();
    const mark = () => {
      const first = heads.findIndex((h) => seen.has(h.id));
      links.forEach((a, i) => a.classList.toggle("is-current", i === (first < 0 ? -1 : first)));
    };
    const io = new IntersectionObserver(
      (es) => {
        for (const e of es) e.isIntersecting ? seen.add(e.target.id) : seen.delete(e.target.id);
        mark();
      },
      { rootMargin: "0px 0px -70% 0px" },
    );
    heads.forEach((h) => io.observe(h));
  }

  // ----------------------------------------------------------------

  // review.js は描画後にコメントの対象と引用を読み取る。
  window.vizReady = (async () => {
    if (document.readyState === "loading") {
      await new Promise((resolve) => document.addEventListener("DOMContentLoaded", resolve, { once: true }));
    }
    await enhanceMarkdown();
    await Promise.all([enhanceMermaid(), enhanceCode()]);
    document.querySelectorAll("pre.viz-diff").forEach(enhanceDiff);
    document.querySelectorAll("pre.viz-tree").forEach(enhanceTree);
    document.querySelectorAll(".viz-seq").forEach(enhanceSeq);
    document.querySelectorAll(".viz-links").forEach(enhanceLinks);
    document.querySelectorAll(".viz-toc").forEach(buildToc);
  })();
})();
