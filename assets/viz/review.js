/*
 * review.js — review-map の操作部品。読み手の判断とコメントを localStorage に持ち、
 * 引用付き Markdown にしてクリップボードへ出す。
 *
 * 使う属性・要素:
 *   <body data-review-key="..." data-review-title="...">   保存キーと Markdown の見出し
 *   #jlist                       判断の一覧。<a href="#ID"> の後ろに verdict の状態を出す
 *   .jitem[data-jid=ID]          判断欄。中に .jtitle / .verdict button[data-v=ok|fix|ask] / .vnote
 *   #additem                     読み手が項目を足すボタン
 *   tr[data-claim="主張"]        「裏取り」ボタンを付ける行（根拠が弱い・未確認）
 *   input[data-req=N]            要求のチェック。外すと #rtable tr[data-req=N] が消える
 *   [data-anchor=ID]             コメントを付けられる要素（tr なら最後の td に付く）
 *   #progress #progress2 #csum #cver #creq #copyfb   進捗と結論
 */
(async function () {
  if (document.readyState === "loading") {
    await new Promise(resolve => document.addEventListener("DOMContentLoaded", resolve, { once: true }));
  }
  await window.vizReady;
  const body = document.body;
  const KEY = "review-map:" + (body.dataset.reviewKey || location.pathname);
  const TITLE = body.dataset.reviewTitle || document.title;
  const load = () => { try { return JSON.parse(localStorage.getItem(KEY) || "{}"); } catch { return {}; } };
  const save = (s) => { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch {} };
  const state = Object.assign({ verdicts: {}, comments: [], own: [], verify: {}, dropReq: {} }, load());
  const label = { ok: "OK", fix: "直す", ask: "質問" };
  const $ = (id) => document.getElementById(id);
  const setText = (id, t) => { const el = $(id); if (el) el.textContent = t; };

  // ---- 読み手が足す項目
  $("additem")?.addEventListener("click", () => {
    const t = prompt("判断項目"); if (!t) return;
    state.own.push({ id: "U" + (state.own.length + 1), text: t }); save(state); location.reload();
  });
  (state.own || []).forEach(o => {
    const li = document.createElement("li"); li.className = "jitem"; li.dataset.jid = o.id; li.dataset.anchor = o.id; li.style.listStyle = "none";
    li.innerHTML = `<div class="flex items-center gap-2"><span class="kind kind-decide">自分</span><span class="jtitle"></span></div><div class="mt-1 flex items-center gap-2"><div class="verdict flex gap-1"><button data-v="ok">OK</button><button data-v="fix">直す</button><button data-v="ask">質問</button></div><input class="vnote" placeholder="一言（任意）"></div>`;
    li.querySelector(".jtitle").textContent = o.id + " " + o.text;
    $("jlist")?.appendChild(li);
  });

  // ---- verdict
  const items = [...document.querySelectorAll(".jitem[data-jid]")];
  const titleOf = it => (it.querySelector(".jtitle") || it).textContent.replace(/\s+/g, " ").trim();
  function paintItem(it) {
    const id = it.dataset.jid, v = state.verdicts[id] || {};
    it.classList.remove("v-ok", "v-fix", "v-ask");
    if (v.v) it.classList.add("v-" + v.v);
    it.querySelectorAll(".verdict button").forEach(b => b.classList.toggle("on", b.dataset.v === v.v));
    const note = it.querySelector(".vnote"); if (note && note.value !== (v.note || "")) note.value = v.note || "";
    const link = document.querySelector(`#jlist a[href="#${id}"]`);
    if (link) {
      let st = link.nextElementSibling;
      if (!st || !st.classList.contains("st")) { st = document.createElement("span"); st.className = "st"; link.after(st); }
      st.textContent = v.v ? "— " + label[v.v] + (v.note ? "（" + v.note + "）" : "") : "";
    }
  }
  function paintSummary() {
    const done = items.filter(it => state.verdicts[it.dataset.jid]?.v).length;
    setText("progress", `判断 ${done} / ${items.length}`);
    setText("progress2", `${done}/${items.length}`);
    const cs = $("csum"); if (cs) cs.innerHTML = items.map(it => { const v = state.verdicts[it.dataset.jid] || {}; return `<div>${titleOf(it)}: <strong>${v.v ? label[v.v] : "未"}</strong>${v.note ? " — " + v.note : ""}</div>`; }).join("");
    const vs = Object.values(state.verify).filter(Boolean);
    setText("cver", vs.length ? vs.join(" / ") : "なし");
    const rs = Object.keys(state.dropReq).filter(k => state.dropReq[k]);
    setText("creq", rs.length ? rs.map(r => "要求 " + r).join("、") + " を落として単純化" : "なし");
  }
  items.forEach(it => {
    it.querySelectorAll(".verdict button").forEach(b => b.addEventListener("click", () => {
      const id = it.dataset.jid, cur = state.verdicts[id] || {};
      cur.v = cur.v === b.dataset.v ? undefined : b.dataset.v;
      state.verdicts[id] = cur; save(state); paintItem(it); paintSummary();
    }));
    it.querySelector(".vnote")?.addEventListener("input", (e) => {
      state.verdicts[it.dataset.jid] = Object.assign(state.verdicts[it.dataset.jid] || {}, { note: e.target.value }); save(state); paintItem(it); paintSummary();
    });
    paintItem(it);
  });

  // ---- 裏取り
  document.querySelectorAll("tr[data-claim]").forEach(tr => {
    const key = tr.dataset.anchor || tr.dataset.claim;
    const b = document.createElement("button"); b.className = "vbtn"; b.style.marginLeft = ".25rem"; b.textContent = "裏取り";
    const paint = () => b.classList.toggle("on", !!state.verify[key]);
    b.addEventListener("click", () => { state.verify[key] = state.verify[key] ? "" : tr.dataset.claim; save(state); paint(); paintSummary(); });
    tr.lastElementChild.appendChild(document.createTextNode(" ")); tr.lastElementChild.appendChild(b); paint();
  });

  // ---- 要求のトグル
  document.querySelectorAll("input[data-req]").forEach(cb => {
    const r = cb.dataset.req;
    const paint = () => { cb.checked = !state.dropReq[r]; document.querySelectorAll(`#rtable tr[data-req="${r}"]`).forEach(tr => tr.classList.toggle("off", !!state.dropReq[r])); };
    cb.addEventListener("change", () => { state.dropReq[r] = !cb.checked; save(state); paint(); paintSummary(); });
    paint();
  });

  // ---- コメント
  const host = (el) => el.tagName === "TR" ? el.lastElementChild : el;
  const quoteOf = (el) => { const t = (el.querySelector("p, td:first-child, summary, .jtitle") || el).textContent.replace(/\s+/g, " ").trim(); return t.length > 90 ? t.slice(0, 90) + "…" : t; };
  function renderComments(el) {
    el.querySelectorAll(".cmt").forEach(n => n.remove());
    state.comments.filter(c => c.anchor === el.dataset.anchor).forEach(c => {
      const d = document.createElement("div"); d.className = "cmt mt-2";
      d.innerHTML = `<div class="q">あなた</div><div></div>`; d.lastElementChild.textContent = c.text;
      host(el).appendChild(d);
    });
  }
  document.querySelectorAll("[data-anchor]").forEach(el => {
    const b = document.createElement("span"); b.className = "cbtn"; b.textContent = "＋ コメント";
    host(el).appendChild(b);
    if (el.tagName === "TR") el.lastElementChild.style.position = "relative";
    b.addEventListener("click", (e) => {
      e.stopPropagation();
      if (el.querySelector(".cbox")) return;
      const box = document.createElement("div"); box.className = "cbox mt-2 space-y-1";
      box.innerHTML = `<textarea rows="2" placeholder="ここは xxx ではないですか？"></textarea><div class="flex gap-2"><button class="rounded bg-neutral-800 px-2 py-0.5 text-[11.5px] text-white">送る</button><button class="rounded border px-2 py-0.5 text-[11.5px]">やめる</button></div>`;
      host(el).appendChild(box);
      const ta = box.querySelector("textarea"); ta.focus();
      box.querySelectorAll("button")[1].onclick = () => box.remove();
      box.querySelectorAll("button")[0].onclick = () => {
        const text = ta.value.trim(); if (!text) return;
        state.comments.push({ anchor: el.dataset.anchor, quote: quoteOf(el), text, ts: Date.now() });
        save(state); box.remove(); renderComments(el);
      };
    });
    renderComments(el);
  });

  // ---- Markdown にしてコピー
  $("copyfb")?.addEventListener("click", async () => {
    const lines = ["## " + TITLE + " レビュー", "", "### 判断"];
    items.forEach(it => { const v = state.verdicts[it.dataset.jid] || {}; lines.push(`- ${titleOf(it)}: **${v.v ? label[v.v] : "未"}**${v.note ? " — " + v.note : ""}`); });
    const vs = Object.values(state.verify).filter(Boolean);
    if (vs.length) { lines.push("", "### 裏取り依頼"); vs.forEach(v => lines.push(`- ${v}`)); }
    const rs = Object.keys(state.dropReq).filter(k => state.dropReq[k]);
    if (rs.length) { lines.push("", "### 単純化", `- 要求 ${rs.join("、")} を落とす。それのために増えたものを消す`); }
    if (state.comments.length) { lines.push("", "### コメント"); state.comments.forEach(c => lines.push("", `> ${c.quote}  (${c.anchor})`, "", c.text)); }
    try { await navigator.clipboard.writeText(lines.join("\n")); } catch {}
    const el = $("copyfb"); const old = el.textContent; el.textContent = "コピーした"; setTimeout(() => el.textContent = old, 1200);
  });

  paintSummary();
})();
