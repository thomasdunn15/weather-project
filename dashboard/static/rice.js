// SKIN MOTION. Display only: it never changes a
// number, an order or a request. Reduced motion turns all of it off except the
// launcher and number keys.
"use strict";
(() => {
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const $ = (t, p, parent) => Object.assign(parent.appendChild(document.createElement(t)), p);
  const tabs = () => [...document.querySelectorAll(".tabbar button")];

  // ---- wind: slow streamlines, decoration only, capped at 30fps ----
  const sky = document.getElementById("sky"), g = sky.getContext("2d");
  let W, H, pts = [], last = 0;
  const spawn = () => ({ x: Math.random() * W, y: Math.random() * H, life: 60 + Math.random() * 160 });
  function size() { W = sky.width = innerWidth; H = sky.height = innerHeight; pts = Array.from({ length: Math.min(420, W / 3) }, spawn); }
  function frame(t) {
    requestAnimationFrame(frame);
    if (document.hidden || still.matches || t - last < 32) return;
    last = t;
    g.globalCompositeOperation = "destination-out"; g.fillStyle = "rgba(0,0,0,.05)"; g.fillRect(0, 0, W, H);
    g.globalCompositeOperation = "source-over"; g.strokeStyle = "rgba(150,175,215,.26)"; g.lineWidth = 1; g.beginPath();
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i], a = Math.sin(p.x / 310 + t / 21000) + Math.cos(p.y / 230 - t / 17000) + .6 * Math.sin((p.x + p.y) / 480);
      g.moveTo(p.x, p.y); p.x += Math.cos(a) * 1.5 + .5; p.y += Math.sin(a) * 1.5; g.lineTo(p.x, p.y);
      if (--p.life < 0 || p.x < 0 || p.x > W || p.y < 0 || p.y > H) pts[i] = spawn();
    }
    g.stroke();
  }
  size(); addEventListener("resize", size); requestAnimationFrame(frame);

  // ---- panel edges catch the light near the pointer ----
  addEventListener("pointermove", e => {
    if (still.matches || e.pointerType === "touch") return;
    document.querySelectorAll("main section:not([hidden]) :is(.panel,.desk-block,.desk-sum,.hero)").forEach(p => {
      const r = p.getBoundingClientRect();
      p.style.setProperty("--mx", e.clientX - r.left + "px"); p.style.setProperty("--my", e.clientY - r.top + "px");
    });
  }, { passive: true });

  // ---- the line under the open tab slides to it ----
  const bar = document.querySelector(".tabbar"), ink = $("i", { id: "tab-ink" }, bar);
  ink.setAttribute("aria-hidden", "true");
  function moveInk() { const b = bar.querySelector(".on"); if (b) ink.style.transform = `translateX(${b.offsetLeft + 12}px) scaleX(${b.offsetWidth - 24})`; }
  moveInk(); addEventListener("resize", moveInk); if (document.fonts) document.fonts.ready.then(moveInk);

  // ---- windows open on a new workspace; changed money flashes ----
  const seen = new Map();
  function enter(sec) {
    sec.classList.add("enter");
    clearTimeout(sec._t); sec._t = setTimeout(() => sec.classList.remove("enter"), 1900);
  }
  function settle() {
    const sec = document.querySelector("main section:not([hidden])");
    if (!sec || sec.querySelector(".loading")) return;
    if (!sec._open) { sec._open = true; enter(sec); }
    sec.querySelectorAll(".panel,.desk-block,.desk-sum,.hero,.desk-row").forEach((e, i) => e.style.setProperty("--i", Math.min(i, 9)));
    sec.querySelectorAll(".desk-sum .big, .desk-sum .val").forEach((e, i) => {
      const k = sec.id + i, v = parseFloat(e.textContent.replace("−", "-").replace(/[^0-9.-]/g, "")), was = seen.get(k);
      if (was != null && v !== was && !Number.isNaN(v) && !still.matches) {
        const text = e.textContent;
        e.replaceChildren(); e.setAttribute("aria-label", text); e.classList.add("roll", v > was ? "tick-up" : "tick-down");
        [...text].forEach((c, d) => $("span", { textContent: c }, e).style.setProperty("--d", d));
        setTimeout(() => { if (e.isConnected) { e.textContent = text; e.removeAttribute("aria-label"); e.classList.remove("roll", "tick-up", "tick-down"); } }, 1500);
      }
      seen.set(k, v);
    });
  }
  new MutationObserver(ms => { if (ms.some(m => !m.target.closest(".roll, .big, .val"))) settle(); }).observe(document.querySelector("main"), { childList: true, subtree: true });

  const go = switchTab;
  window.switchTab = name => {
    const ids = tabs().map(b => b.id), from = ids.findIndex(id => document.getElementById(id).classList.contains("on"));
    document.documentElement.style.setProperty("--dir", ids.indexOf("tab-" + name) < from ? -1 : 1);
    go(name);
    scrollTo(0, 0);
    document.getElementById("tab-" + name)?.classList.contains("on") ? moveInk() : setTimeout(moveInk, 60);
    const sec = document.getElementById("section-" + name);
    if (sec && !sec.querySelector(".loading")) { sec._open = true; enter(sec); }
  };

  // ---- launcher: / or Ctrl+K, and 1-7 to jump ----
  const run = $("dialog", { id: "run" }, document.body);
  run.setAttribute("aria-label", "Jump to a page");
  run.innerHTML = `<input aria-label="Page name" placeholder="Go to a page" autocomplete="off"><div></div>`;
  const inp = run.querySelector("input"), list = run.querySelector("div");
  let sel = 0;
  const hits = () => tabs().filter(b => b.textContent.toLowerCase().includes(inp.value.toLowerCase()));
  const pick = b => { run.close(); if (b) switchTab(b.id.slice(4)); };
  function draw() {
    const h = hits(); sel = Math.max(0, Math.min(sel, h.length - 1)); list.replaceChildren();
    h.forEach((b, i) => $("button", { type: "button", textContent: b.textContent, className: i === sel ? "sel" : "", onclick: () => pick(b) }, list));
  }
  const open = () => { if (run.open) return; inp.value = ""; sel = 0; draw(); run.showModal(); };
  document.getElementById("run-btn").onclick = open;
  inp.oninput = () => { sel = 0; draw(); };
  inp.onkeydown = e => {
    if (e.key === "Enter") { e.preventDefault(); pick(hits()[sel]); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); sel += e.key === "ArrowDown" ? 1 : -1; draw(); }
  };
  run.onclick = e => { if (e.target === run) run.close(); };
  addEventListener("keydown", e => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); return open(); }
    if (e.ctrlKey || e.metaKey || e.altKey || run.open || e.target.closest("input, select, textarea")) return;
    if (e.key === "/") { e.preventDefault(); open(); }
    else if (/^[1-7]$/.test(e.key) && tabs()[e.key - 1]) switchTab(tabs()[e.key - 1].id.slice(4));
  });
})();
