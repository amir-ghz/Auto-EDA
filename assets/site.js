(function () {
  "use strict";
  var root = document.documentElement;
  var body = document.body;

  // Theme toggle (dark is the default; the choice persists)
  var themeBtn = document.getElementById("themeBtn");
  function isDark() { return root.getAttribute("data-theme") !== "light"; }
  function syncTheme() {
    if (!themeBtn) return;
    themeBtn.setAttribute("aria-label", isDark() ? "Switch to light theme" : "Switch to dark theme");
    themeBtn.setAttribute("title", isDark() ? "Light theme" : "Dark theme");
  }
  syncTheme();
  if (themeBtn) themeBtn.addEventListener("click", function () {
    var next = isDark() ? "light" : "dark";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("auto_eda_theme", next); } catch (e) {}
    syncTheme();
  });

  // Mobile navigation drawer
  var menuBtn = document.getElementById("menuBtn");
  var sidebar = document.getElementById("sidebar");
  var scrim = document.getElementById("scrim");
  function setNav(open) {
    body.classList.toggle("nav-open", open);
    if (menuBtn) {
      menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
      menuBtn.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
    }
    if (open && sidebar) {
      var act = sidebar.querySelector(".nav-link.active") || sidebar.querySelector("a");
      if (act) act.focus({ preventScroll: true });
    }
  }
  if (menuBtn) menuBtn.addEventListener("click", function () { setNav(!body.classList.contains("nav-open")); });
  if (scrim) scrim.addEventListener("click", function () { setNav(false); });
  if (sidebar) sidebar.querySelectorAll("a").forEach(function (a) { a.addEventListener("click", function () { setNav(false); }); });
  if (sidebar) {
    var act = sidebar.querySelector(".nav-link.active");
    if (act && act.scrollIntoView && window.innerWidth > 960) act.scrollIntoView({ block: "center" });
  }

  // Copy buttons
  document.querySelectorAll(".copy-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var code = btn.closest(".code-wrap").querySelector("code").innerText;
      var done = function () {
        btn.textContent = "Copied";
        setTimeout(function () { btn.textContent = "Copy"; }, 1400);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(code).then(done, function () {});
      } else {
        var ta = document.createElement("textarea");
        ta.value = code; document.body.appendChild(ta); ta.select();
        try { document.execCommand("copy"); done(); } catch (e) {}
        ta.remove();
      }
    });
  });

  // Hard-rules table filter (filters the table that follows the filter box)
  var ruleFilter = document.getElementById("ruleFilterInput");
  if (ruleFilter) {
    var bar = ruleFilter.closest(".filter-bar");
    var wrap = bar && bar.nextElementSibling;
    var rows = wrap ? wrap.querySelectorAll("tbody tr") : [];
    var count = document.getElementById("ruleFilterCount");
    var apply = function () {
      var q = ruleFilter.value.trim().toLowerCase();
      var shown = 0;
      rows.forEach(function (tr) {
        var hit = !q || tr.innerText.toLowerCase().indexOf(q) !== -1;
        tr.style.display = hit ? "" : "none";
        if (hit) shown++;
      });
      if (count) count.textContent = shown + " of " + rows.length + " rows";
    };
    ruleFilter.addEventListener("input", apply);
    apply();
  }

  // "On this page" scroll spy
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll(".toc a"));
  if (tocLinks.length && "IntersectionObserver" in window) {
    var map = {};
    tocLinks.forEach(function (a) { map[decodeURIComponent(a.getAttribute("href").slice(1))] = a; });
    var visible = {};
    var obs = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { visible[en.target.id] = en.isIntersecting; });
      var heads = Object.keys(map).map(function (id) { return document.getElementById(id); }).filter(Boolean);
      var current = null;
      for (var i = 0; i < heads.length; i++) {
        if (heads[i].getBoundingClientRect().top < 140) current = heads[i].id;
      }
      if (!current && heads.length) current = heads[0].id;
      tocLinks.forEach(function (a) { a.classList.remove("active"); });
      if (current && map[current]) map[current].classList.add("active");
    }, { rootMargin: "-60px 0px -70% 0px", threshold: [0, 1] });
    Object.keys(map).forEach(function (id) { var el = document.getElementById(id); if (el) obs.observe(el); });
  }

  // Glossary tooltips (styled; falls back to the native title attribute without JS)
  var gl = document.querySelectorAll("a.gloss");
  if (gl.length) {
    var tip = document.createElement("div");
    tip.className = "gloss-tip"; tip.id = "glossTip"; tip.setAttribute("role", "tooltip");
    document.body.appendChild(tip);
    gl.forEach(function (a) {
      var ab = a.querySelector("abbr");
      if (!ab) return;
      var text = ab.getAttribute("title");
      var show = function () {
        ab.removeAttribute("title");
        tip.textContent = text;
        tip.classList.add("show");
        a.setAttribute("aria-describedby", "glossTip");
        var r = a.getBoundingClientRect();
        var tw = tip.offsetWidth, th = tip.offsetHeight;
        var left = Math.max(8, Math.min(r.left, window.innerWidth - tw - 8));
        var top = r.bottom + 8;
        if (top + th > window.innerHeight - 8) top = r.top - th - 8;
        tip.style.left = (left + window.scrollX) + "px";
        tip.style.top = (top + window.scrollY) + "px";
      };
      var hide = function () {
        ab.setAttribute("title", text);
        tip.classList.remove("show");
        a.removeAttribute("aria-describedby");
      };
      a.addEventListener("mouseenter", show);
      a.addEventListener("mouseleave", hide);
      a.addEventListener("focus", show);
      a.addEventListener("blur", hide);
    });
  }

  // Search (/ or Ctrl+K)
  var modal = document.getElementById("searchBackdrop");
  var input = document.getElementById("searchInput");
  var list = document.getElementById("searchResults");
  var openBtn = document.getElementById("searchOpenBtn");
  var indexData = null, sel = -1, lastFocus = null;
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function ensureIndex() {
    if (indexData) return Promise.resolve(indexData);
    return fetch(body.dataset.root + "assets/search_index.json").then(function (r) { return r.json(); })
      .then(function (d) { indexData = d; return d; });
  }
  function score(item, terms) {
    var t = item.title.toLowerCase(), s = 0;
    for (var i = 0; i < terms.length; i++) {
      if (t === terms[i]) s += 40;
      else if (t.indexOf(terms[i]) === 0) s += 20;
      else if (t.indexOf(terms[i]) !== -1) s += 10;
    }
    if (item.section === "Glossary") s += 2;
    return s;
  }
  function renderResults(q) {
    ensureIndex().then(function (data) {
      var terms = q.toLowerCase().split(/\s+/).filter(Boolean);
      var matches;
      if (!terms.length) {
        matches = data.filter(function (it) { return it.top; });
      } else {
        matches = data.filter(function (it) {
          var hay = (it.title + " " + it.section + " " + it.body).toLowerCase();
          return terms.every(function (t) { return hay.indexOf(t) !== -1; });
        }).map(function (it) { return [score(it, terms), it]; })
          .sort(function (a, b) { return b[0] - a[0]; }).map(function (x) { return x[1]; });
      }
      matches = matches.slice(0, 20);
      sel = matches.length ? 0 : -1;
      list.innerHTML = matches.map(function (m, i) {
        return '<li><a href="' + esc(body.dataset.root + m.url) + '"' + (i === 0 ? ' class="sel"' : "") + '>' +
          '<div class="sr-sec">' + esc(m.section) + '</div><div class="sr-title">' + esc(m.title) + '</div>' +
          (m.snippet ? '<div class="sr-snip">' + esc(m.snippet) + '</div>' : "") + '</a></li>';
      }).join("") || '<li class="sr-empty">No results. Try an error code such as PDN-0179, or a term such as DRC.</li>';
    });
  }
  function moveSel(d) {
    var items = list.querySelectorAll("a");
    if (!items.length) return;
    if (sel >= 0 && items[sel]) items[sel].classList.remove("sel");
    sel = (sel + d + items.length) % items.length;
    items[sel].classList.add("sel");
    items[sel].scrollIntoView({ block: "nearest" });
  }
  function openSearch() {
    if (!modal) return;
    lastFocus = document.activeElement;
    modal.classList.add("open");
    input.value = "";
    input.focus();
    renderResults("");
  }
  function closeSearch() {
    if (!modal) return;
    modal.classList.remove("open");
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  if (openBtn) openBtn.addEventListener("click", openSearch);
  if (modal) modal.addEventListener("click", function (e) { if (e.target === modal) closeSearch(); });
  if (input) {
    input.addEventListener("input", function () { renderResults(input.value); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); moveSel(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); moveSel(-1); }
      else if (e.key === "Enter") {
        var items = list.querySelectorAll("a");
        if (sel >= 0 && items[sel]) { e.preventDefault(); window.location.href = items[sel].href; closeSearch(); }
      }
    });
  }
  window.addEventListener("keydown", function (e) {
    var tag = (document.activeElement && document.activeElement.tagName) || "";
    var typing = tag === "INPUT" || tag === "TEXTAREA" || (document.activeElement && document.activeElement.isContentEditable);
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openSearch(); }
    else if (e.key === "/" && !typing) { e.preventDefault(); openSearch(); }
    else if (e.key === "Escape") {
      if (modal && modal.classList.contains("open")) closeSearch();
      else if (body.classList.contains("nav-open")) { setNav(false); if (menuBtn) menuBtn.focus(); }
    }
  });
})();
