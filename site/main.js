"use strict";

// --- кнопки скачивания: ссылки на файлы последнего релиза

const RELEASE_API = "https://api.github.com/repos/SagDeap/vesper/releases/latest";
const CACHE_KEY = "vesper-release";
const CACHE_TTL = 30 * 60 * 1000; // у API лимит 60 запросов в час с одного IP

const ASSETS = {
  setup: { match: /^VesperSetup-.*\.exe$/i, sub: "Установщик" },
  portable: { match: /-portable\.exe$/i, sub: "Без установки" },
};

function readCache() {
  try {
    const saved = JSON.parse(localStorage.getItem(CACHE_KEY));
    if (saved && Date.now() - saved.at < CACHE_TTL) return saved.release;
  } catch (e) { /* хранилище недоступно - просто спросим API */ }
  return null;
}

function writeCache(release) {
  try {
    localStorage.setItem(CACHE_KEY, JSON.stringify({ at: Date.now(), release }));
  } catch (e) { /* не страшно */ }
}

async function fetchRelease() {
  const cached = readCache();
  if (cached) return cached;
  const resp = await fetch(RELEASE_API, { headers: { Accept: "application/vnd.github+json" } });
  if (!resp.ok) throw new Error(`GitHub API: ${resp.status}`);
  const data = await resp.json();
  // храним только нужное
  const release = {
    tag: data.tag_name,
    published: data.published_at,
    assets: (data.assets || []).map((a) => ({ name: a.name, size: a.size, url: a.browser_download_url })),
  };
  writeCache(release);
  return release;
}

function formatSize(bytes) {
  return `${Math.round(bytes / 1048576)} МБ`;
}

function formatDate(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const opts = { day: "numeric", month: "long" };
  if (date.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
  return date.toLocaleDateString("ru-RU", opts);
}

async function initDownloads() {
  let release;
  try {
    release = await fetchRelease();
  } catch (e) {
    return; // кнопки так и ведут на страницу релиза на GitHub
  }
  const found = {};
  for (const [kind, spec] of Object.entries(ASSETS)) {
    const asset = release.assets.find((a) => spec.match.test(a.name));
    if (!asset) continue;
    found[kind] = asset;
    document.querySelectorAll(`[data-asset="${kind}"]`).forEach((link) => {
      link.href = asset.url;
      link.setAttribute("download", "");
    });
    document.querySelectorAll(`[data-sub="${kind}"]`).forEach((el) => {
      el.textContent = `${spec.sub}, ${formatSize(asset.size)}`;
    });
  }
  // файлы к релизу прикрепляются через несколько минут после публикации
  if (!found.setup) return;
  const version = String(release.tag || "").replace(/^v/, "");
  const date = formatDate(release.published);
  const meta = document.querySelector("[data-release]");
  if (meta && version) {
    meta.textContent = `Версия ${version}${date ? ` от ${date}` : ""}. Windows 10 и 11, 64 бит.`;
  }
}

function initPlatformNote() {
  const note = document.querySelector(".not-windows");
  if (!note) return;
  const ua = navigator.userAgent;
  if (/Windows/i.test(ua)) return;
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(ua)) {
    note.textContent = "Vesper работает на компьютере с Windows. Откройте эту страницу на ПК, чтобы скачать.";
  } else {
    note.textContent = "Vesper пока работает только на Windows 10 и 11.";
  }
  note.hidden = false;
}

// --- демо: склад делится по очереди, нехватка закрывается крафтом 3 к 1

const RESERVE = 27; // штук ступенью ниже
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

function allocate(targets, stock, alchemy) {
  let left = stock;
  let reserve = RESERVE;
  const rows = targets.map((t) => {
    const fromStock = Math.min(left, t.need);
    left -= fromStock;
    let crafted = 0;
    if (alchemy) {
      crafted = Math.min(t.need - fromStock, Math.floor(reserve / 3));
      reserve -= crafted * 3;
    }
    return { ...t, fromStock, crafted, missing: t.need - fromStock - crafted };
  });
  return { rows, left, crafts: rows.reduce((s, r) => s + r.crafted, 0) };
}

function initDemo() {
  const demo = document.getElementById("demo");
  if (!demo) return;
  const list = document.getElementById("demo-list");
  const slider = document.getElementById("demo-stock");
  const out = document.getElementById("demo-stock-out");
  const alchemy = document.getElementById("demo-alchemy");
  const sum = {
    craft: document.getElementById("demo-craft"),
    farm: document.getElementById("demo-farm"),
    left: document.getElementById("demo-left"),
  };

  const targets = [...list.children].map((li) => {
    const t = { name: li.dataset.name, need: Number(li.dataset.need), el: li };
    li.innerHTML = `
      <span class="row-n" aria-hidden="true"></span>
      <div class="row-main">
        <div class="row-top"><span class="row-name">${t.name}</span><span class="row-need">нужно ${t.need}</span></div>
        <div class="bar" aria-hidden="true"><i class="bar-stock"></i><i class="bar-craft"></i><i class="bar-miss"></i></div>
      </div>
      <div class="row-status"></div>
      <button class="row-up" type="button" aria-label="Поднять выше: ${t.name}">
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M6 14l6-6 6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
      </button>`;
    li.querySelector(".row-up").addEventListener("click", () => moveUp(t));
    return t;
  });
  let order = targets.slice();

  function moveUp(t) {
    const i = order.indexOf(t);
    if (i <= 0) return;
    // FLIP: запоминаем, где строки были, переставляем и плавно доезжаем
    const before = new Map(order.map((x) => [x, x.el.getBoundingClientRect().top]));
    order.splice(i, 1);
    order.splice(i - 1, 0, t);
    order.forEach((x) => list.appendChild(x.el));
    render();
    if (!reduceMotion.matches) {
      order.forEach((x) => {
        const dy = before.get(x) - x.el.getBoundingClientRect().top;
        if (!dy) return;
        x.el.animate([{ transform: `translateY(${dy}px)` }, { transform: "none" }],
          { duration: 320, easing: "cubic-bezier(0.3, 0.7, 0.2, 1)" });
      });
    }
    // фокус остаётся на кнопке той же строки, если она ещё видна
    const btn = t.el.querySelector(".row-up");
    if (order.indexOf(t) > 0) btn.focus();
    else order[1].el.querySelector(".row-up").focus();
  }

  function render() {
    const stock = Number(slider.value);
    out.textContent = stock;
    slider.style.setProperty("--fill", `${(stock / Number(slider.max)) * 100}%`);
    demo.classList.toggle("no-alchemy", !alchemy.checked);

    const res = allocate(order, stock, alchemy.checked);
    res.rows.forEach((r, i) => {
      const el = r.el;
      el.querySelector(".row-n").textContent = i + 1;
      el.querySelector(".row-up").hidden = i === 0;
      const pct = (n) => `${(n / r.need) * 100}%`;
      el.querySelector(".bar-stock").style.width = pct(r.fromStock);
      el.querySelector(".bar-craft").style.width = pct(r.crafted);
      el.querySelector(".bar-miss").style.width = pct(r.missing);
      el.classList.toggle("is-done", r.missing === 0);

      const parts = [];
      if (r.missing === 0 && r.crafted === 0) parts.push('<span class="ok">✓ всё есть</span>');
      else if (r.missing === 0) parts.push('<span class="ok">✓</span>');
      if (r.crafted) parts.push(`<span class="craft">+${r.crafted}</span>`);
      if (r.missing) parts.push(`<span class="miss">-${r.missing}</span>`);
      el.querySelector(".row-status").innerHTML = parts.join("");
    });

    const farm = res.rows.reduce((s, r) => s + r.missing, 0);
    sum.craft.textContent = res.crafts ? `+${res.crafts}` : "0";
    sum.farm.textContent = farm;
    sum.farm.classList.toggle("is-zero", farm === 0);
    sum.left.textContent = res.left;
  }

  slider.addEventListener("input", render);
  alchemy.addEventListener("change", render);
  render();
}

// --- вкладки со скриншотами

function initTabs() {
  const tabs = [...document.querySelectorAll('.tab[role="tab"]')];
  if (!tabs.length) return;
  const panel = document.getElementById("screen-panel");
  const img = document.getElementById("screen-img");
  const link = document.getElementById("screen-link");
  const caption = document.getElementById("screen-caption");
  let shown = tabs.find((t) => t.getAttribute("aria-selected") === "true").dataset.shot;
  const loaded = () => img.classList.remove("is-loading");
  img.addEventListener("load", loaded);
  img.addEventListener("error", loaded);

  function select(tab, focus) {
    tabs.forEach((t) => {
      const on = t === tab;
      t.setAttribute("aria-selected", String(on));
      t.tabIndex = on ? 0 : -1;
    });
    panel.setAttribute("aria-labelledby", tab.id);
    const name = tab.dataset.shot;
    if (name !== shown) {
      shown = name;
      img.classList.add("is-loading");
      img.srcset = `img/${name}-800.webp 800w, img/${name}.webp 1400w`;
      img.src = `img/${name}.webp`;
      link.href = `img/${name}.webp`;
    }
    img.alt = tab.dataset.alt;
    caption.textContent = tab.dataset.caption;
    if (focus) tab.focus();
  }

  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => select(tab, false));
    tab.addEventListener("keydown", (e) => {
      let next = null;
      if (e.key === "ArrowRight") next = tabs[(i + 1) % tabs.length];
      else if (e.key === "ArrowLeft") next = tabs[(i - 1 + tabs.length) % tabs.length];
      else if (e.key === "Home") next = tabs[0];
      else if (e.key === "End") next = tabs[tabs.length - 1];
      if (next) {
        e.preventDefault();
        select(next, true);
      }
    });
  });

  // остальные скриншоты подгружаем заранее, чтобы вкладки переключались без задержки
  const preload = () => tabs.forEach((t) => {
    const pre = new Image();
    pre.src = `img/${t.dataset.shot}${window.innerWidth < 700 ? "-800" : ""}.webp`;
  });
  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        preload();
        io.disconnect();
      }
    }, { rootMargin: "400px" });
    io.observe(panel);
  }
}

initDownloads();
initPlatformNote();
initDemo();
initTabs();
