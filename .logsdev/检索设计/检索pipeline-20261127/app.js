/* ============================================================
   dox_agent · 检索链路审计 — analyzer lab + page behaviour
   The old analyzer is a faithful port of src/retrieval.py
   `_query_terms` + src/knowledge.py `tokens`.
   The new analyzer is a browser demo (FMM over a mined domain
   lexicon); production will use jieba + the same lexicon.
   ============================================================ */

(function () {
  "use strict";

  const D = window.__DATA__ || { lex: {}, aliases: {}, frames: [], presets: [], table: [] };
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  /* ---------- current analyzer (faithful port) ---------- */

  const OLD_STOP = new Set([
    "的是", "是什么", "什么", "哪些", "哪个", "如何", "怎么", "怎样", "可以", "是否", "以及", "并且",
    "或者", "因为", "所以", "进行", "相关", "情况", "问题", "方面", "领域", "一个", "一种", "当前",
    "目前", "主要", "可能", "需要", "通过", "对于", "关于", "基于", "研究", "分析", "报告", "项目",
    "成果", "进展", "趋势", "介绍", "说明", "总结", "本库", "整体", "走向", "分布", "归类", "类型",
    "置信度", "推断",
  ]);

  function oldTokens(text) {
    const parts = (text || "").toLowerCase().match(/[a-z0-9_]+|[\u4e00-\u9fff]+/g) || [];
    const out = [];
    for (const part of parts) {
      if (/^[\u4e00-\u9fff]+$/.test(part)) {
        if (part.length === 1) out.push(part);
        else for (let i = 0; i < part.length - 1; i += 1) out.push(part.slice(i, i + 2));
      } else {
        out.push(part);
      }
    }
    return out;
  }

  function oldTerms(q) {
    const seen = new Set();
    const out = [];
    for (const term of oldTokens(q)) {
      if (term.length < 2 || OLD_STOP.has(term) || seen.has(term)) continue;
      seen.add(term);
      out.push(term);
    }
    return out;
  }

  /* ---------- proposed analyzer (demo) ---------- */

  const MAX_WORD = 8;
  // Single characters that never carry a topic on their own: pronouns, particles, auxiliaries.
  const FILLER = new Set("的了着过与和及或并且就都也而吗呢吧啊呀哦嗯是在有为对把被从向于以这那哪些什么如何怎样怎我你他她它们其此该本每各某另请让使令叫给替因所则便即乃却反倒竟然虽然但可否无会能应该需须要想愿敢肯得必定许准再又还只才已正将里到上下中内外前后".split(""));

  function segment(q) {
    const out = [];
    let i = 0;
    while (i < q.length) {
      const ch = q[i];
      if (/[A-Za-z0-9_]/.test(ch)) {
        let j = i;
        while (j < q.length && /[A-Za-z0-9_]/.test(q[j])) j += 1;
        out.push({ text: q.slice(i, j).toLowerCase(), start: i, end: j, latin: true });
        i = j;
        continue;
      }
      if (/[\u4e00-\u9fff]/.test(ch)) {
        let best = "";
        for (let L = Math.min(MAX_WORD, q.length - i); L >= 2; L -= 1) {
          const piece = q.slice(i, i + L);
          if (D.lex[piece]) { best = piece; break; }
        }
        if (best) {
          out.push({ text: best, start: i, end: i + best.length });
          i += best.length;
        } else {
          out.push({ text: ch, start: i, end: i + 1, single: true });
          i += 1;
        }
      } else {
        i += 1;
      }
    }
    return out;
  }

  function stripFrames(text) {
    let out = text;
    let changed = true;
    while (changed) {
      changed = false;
      for (const f of D.frames) {
        if (f.length >= 2 && out.includes(f)) { out = out.split(f).join(""); changed = true; }
      }
    }
    return out;
  }

  function analyze(q) {
    const seg = segment(q);
    const frames = [];
    const units = [];
    const unknown = [];
    let run = [];
    const flush = () => {
      if (run.length >= 2) {
        const text = run.map((s) => s.text).join("");
        const item = { text, start: run[0].start, end: run[run.length - 1].end };
        if (D.frames.includes(text)) frames.push(item);
        else {
          const rest = stripFrames(text);
          if (rest.length >= 2) unknown.push({ ...item, text: rest });
        }
      }
      run = [];
    };
    for (const s of seg) {
      if (s.latin) {
        flush();
        if (s.text.length >= 2) units.push({ ...s, type: "latin" });
        continue;
      }
      if (s.single) { if (!FILLER.has(s.text)) run.push(s); continue; }
      flush();
      if (D.frames.includes(s.text)) { frames.push(s); continue; }
      units.push({ ...s, type: D.lex[s.text] ? (s.text.length >= 3 ? "phrase" : "word") : "unknown" });
    }
    flush();
    for (const u of units) u.aliases = D.aliases[u.text] || [];
    return { seg, frames, units, unknown };
  }

  function termKind(term, q, seg) {
    const at = q.indexOf(term);
    if (at < 0) return "junk";
    const span = seg.find((s) => s.start <= at && at + term.length <= s.end);
    if (!span) return "junk";
    if (span.text === term) return "word";
    return "frag";
  }

  /* ---------- render helpers ---------- */

  function chip(text, cls, title) {
    const el = document.createElement("span");
    el.className = "chip " + (cls || "");
    el.textContent = text;
    if (title) el.title = title;
    return el;
  }

  function renderLab() {
    const input = $("#q");
    if (!input) return;
    const q = input.value.trim();
    const oldWrap = $("#oldChips");
    const newWrap = $("#newChips");
    const oldCount = $("#oldCount");
    const newCount = $("#newCount");
    const oldFoot = $("#oldFoot");
    const newFoot = $("#newFoot");
    const verdict = $("#verdict");
    const note = $("#presetNote");

    oldWrap.innerHTML = "";
    newWrap.innerHTML = "";

    if (!q) {
      oldFoot.innerHTML = "输入一个问题，或点上面的真实问法。";
      newFoot.innerHTML = "建议层会给出「内容单元 + 别名扩展」，并标出被剥离的疑问壳。";
      oldCount.textContent = "0 词项";
      newCount.textContent = "0 单元";
      verdict.innerHTML = "<b>等待输入。</b>";
      note.hidden = true;
      return;
    }

    const seg = segment(q);
    const terms = oldTerms(q);
    const kinds = terms.map((t) => termKind(t, q, seg));

    terms.forEach((t, i) => {
      const k = kinds[i];
      const cls = k === "junk" ? "junk" : k === "frag" ? "frag" : "word";
      const tip = k === "junk" ? "跨词边界：不是一个词" : k === "frag" ? "词内片段：只是更长词的一部分" : "完整词";
      oldWrap.appendChild(chip(t, cls, tip));
    });
    const junk = oldWrap.querySelectorAll(".chip.junk").length;
    const frag = oldWrap.querySelectorAll(".chip.frag").length;
    const words = oldWrap.querySelectorAll(".chip.word").length;
    oldCount.textContent = terms.length + " 词项";
    oldFoot.innerHTML = terms.length
      ? `<b>${terms.length}</b> 个词项，<span class="warn">${junk}</span> 个跨词边界、<b>${frag}</b> 个词内片段、<b>${words}</b> 个完整词。<br>覆盖率判定只会在这堆碎片里挑。`
      : "没有留下任何词项：现行实现会走 direct 路径。";

    const a = analyze(q);
    a.units.forEach((u) => {
      newWrap.appendChild(chip(u.text, u.type === "phrase" ? "phrase" : u.type === "word" ? "word" : u.type === "latin" ? "latin" : "frag", u.type === "unknown" ? "词典未收录：会作为未知串标记" : u.type));
      (u.aliases || []).forEach((al) => newWrap.appendChild(chip("+" + al, "exp", "别名扩展（只来自词典，不自由生成）")));
    });
    if (a.frames.length) {
      const sep = document.createElement("span");
      sep.className = "chip-sep";
      sep.textContent = "剥离";
      newWrap.appendChild(sep);
      a.frames.forEach((s) => newWrap.appendChild(chip(s.text, "frame", "疑问壳/泛词，被剥离")));
    }
    a.unknown.forEach((u) => newWrap.appendChild(chip(u.text, "frag", "词典未收录的连续汉字串")));

    const aliasCount = a.units.reduce((n, u) => n + (u.aliases ? u.aliases.length : 0), 0);
    newCount.textContent = a.units.length + " 单元";
    newFoot.innerHTML = a.units.length
      ? `<b>${a.units.length}</b> 个内容单元${aliasCount ? `，<b>${aliasCount}</b> 个别名扩展` : ""}；疑问壳与功能词已剥离。<br>每个单元都是词或短语，可作为覆盖率的分母。`
      : "没有识别出内容单元：需要补词典或让用户补充主题。";

    const oldBad = junk + frag;
    verdict.innerHTML = `现行 <b>${terms.length}</b> 词项，其中 <span class="bad">${oldBad}</span> 个不是完整词` +
      `（${junk} 个跨词边界 + ${frag} 个词内片段）；` +
      `建议 <b>${a.units.length}</b> 个内容单元${aliasCount ? ` + <span class="good">${aliasCount}</span> 个别名` : ""}。` +
      (terms.length && a.units.length && oldBad >= terms.length * 0.5 ? " 噪声占了多数。" : "");

    const preset = D.presets.find((p) => p.q === q);
    if (preset && preset.note) {
      note.hidden = false;
      note.innerHTML = `<b>真实跑数（医疗库 517 篇）：</b>${preset.note}`;
    } else {
      note.hidden = true;
    }
  }

  /* ---------- bars ---------- */

  function animateBars() {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    $$(".bar-fill").forEach((el) => {
      const w = el.dataset.w || "0";
      if (reduce) { el.style.width = w + "%"; return; }
      requestAnimationFrame(() => { el.style.width = w + "%"; });
    });
  }

  /* ---------- theme ---------- */

  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("dox-audit-theme", theme); } catch (e) { /* ignore */ }
    const btn = $("#themeBtn");
    if (btn) btn.textContent = theme === "dark" ? "☀ 亮色" : "◐ 暗色";
  }

  /* ---------- nav / progress ---------- */

  function setupScroll() {
    const bar = $("#progress");
    const links = $$(".rail nav a");
    const sections = links.map((a) => document.querySelector(a.getAttribute("href"))).filter(Boolean);
    const onScroll = () => {
      const h = document.documentElement;
      const max = h.scrollHeight - h.clientHeight;
      const pct = max > 0 ? (h.scrollTop / max) * 100 : 0;
      if (bar) bar.style.width = pct.toFixed(2) + "%";
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();

    if ("IntersectionObserver" in window) {
      const io = new IntersectionObserver((entries) => {
        entries.forEach((e) => {
          if (!e.isIntersecting) return;
          const id = "#" + e.target.id;
          links.forEach((a) => a.classList.toggle("is-active", a.getAttribute("href") === id));
        });
      }, { rootMargin: "-20% 0px -65% 0px", threshold: 0 });
      sections.forEach((s) => io.observe(s));
    }

    if ("IntersectionObserver" in window) {
      const once = new IntersectionObserver((entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) { animateBars(); once.disconnect(); }
        });
      }, { threshold: 0.15 });
      const fig = $("#bars");
      if (fig) once.observe(fig);
    } else {
      animateBars();
    }
  }

  /* ---------- boot ---------- */

  document.addEventListener("DOMContentLoaded", () => {
    let stored = null;
    try { stored = localStorage.getItem("dox-audit-theme"); } catch (e) { /* ignore */ }
    setTheme(stored === "dark" ? "dark" : "light");
    $("#themeBtn").addEventListener("click", () => {
      setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
    });

    const input = $("#q");
    const go = $("#go");
    const run = () => renderLab();
    go.addEventListener("click", run);
    input.addEventListener("input", () => {
      $("#presetNote").hidden = true;
      $$(".preset").forEach((p) => p.classList.remove("is-on"));
      window.clearTimeout(input._t);
      input._t = window.setTimeout(run, 120);
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); run(); }
    });

    $$(".preset").forEach((btn) => {
      btn.addEventListener("click", () => {
        $$(".preset").forEach((p) => p.classList.remove("is-on"));
        btn.classList.add("is-on");
        input.value = btn.dataset.q;
        run();
      });
    });

    if (D.presets.length) {
      input.value = D.presets[0].q;
      $(".preset").classList.add("is-on");
    }
    renderLab();
    setupScroll();
  });
})();
