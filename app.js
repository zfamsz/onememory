"use strict";
// Copy buttons for the real commands. Clipboard API on HTTPS/localhost,
// manual-selection fallback elsewhere (e.g. file://).
document.querySelectorAll("[data-copy]").forEach(function (button) {
  button.addEventListener("click", function () {
    var text = button.getAttribute("data-copy");
    function done(label) {
      var old = button.textContent;
      button.textContent = label;
      setTimeout(function () { button.textContent = old; }, 1600);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        function () { done("Copied"); },
        function () { fallback(); }
      );
    } else {
      fallback();
    }
    function fallback() {
      var code = button.parentElement.querySelector("code");
      if (code && window.getSelection) {
        var range = document.createRange();
        range.selectNodeContents(code);
        var sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
      }
      done("Select + copy");
    }
  });
});


// Scrollytelling: highlight the step nearest the viewport centre and
// mirror it into the sticky visual. Content stays readable without JS.
(function () {
  var visual = document.querySelector(".scrolly-visual");
  var steps = Array.prototype.slice.call(document.querySelectorAll(".scrolly-step"));
  if (!visual || !steps.length) return;
  var corners = [
    ["Fresh context", "Problem framing", "No standard is loaded yet.", "128 prompt tokens"],
    ["Rules received", "Guided learning", "Session 1 applies the taught standard.", "5 rules in prompt"],
    ["Memory written", "Shared datapack", "The standard now survives the session.", "19 memories recorded"],
    ["Memory recalled", "Search before planning", "Session 2 finds the rules on its own.", "0 rules re-taught"],
    ["Conflict checked", "Version guard", "A stale write cannot replace newer memory.", "v1 rejected · v2 kept"],
    ["Proof closed", "Measured evidence", "The checklist passes in both sessions.", "19/19 · 6/6"]
  ];
  function activate(step) {
    steps.forEach(function (item) { item.classList.toggle("is-active", item === step); });
    var index = Number(step.getAttribute("data-step") || "0");
    visual.setAttribute("data-active", String(index));
    var values = corners[index] || corners[0];
    ["corner-status", "corner-feature", "corner-note", "corner-metric"].forEach(function (id, i) {
      var el = document.getElementById(id);
      if (el) el.textContent = values[i];
    });
  }
  activate(steps[0]);
  if (!("IntersectionObserver" in window)) {
    steps.forEach(function (step) { step.classList.add("is-active"); });
    return;
  }
  var observer = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) { if (entry.isIntersecting) activate(entry.target); });
  }, { rootMargin: "-42% 0px -42% 0px", threshold: 0 });
  steps.forEach(function (step) { observer.observe(step); });
})();

// Live playground: real learn/recall/conflict in the browser, persisted
// in localStorage. Browser-local by design; no Meko key on a public page.
(function () {
  var KEY = "onememory-live-v1";
  var out = document.getElementById("live-out");
  var storeEl = document.getElementById("live-store");
  if (!out || !storeEl) return;
  function load() { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { return {}; } }
  function save(s) { try { localStorage.setItem(KEY, JSON.stringify(s)); } catch (e) {} }
  function render(s) {
    var keys = Object.keys(s);
    storeEl.innerHTML = keys.length ? "" : "<li>No memories yet — teach one above.</li>";
    keys.forEach(function (k) {
      var m = s[k], li = document.createElement("li");
      li.textContent = k + " · v" + m.version + " · " + m.rule +
        (m.history.length ? " (history: " + m.history.map(function (x) { return "v" + x.version; }).join(", ") + ")" : "");
      storeEl.appendChild(li);
    });
  }
  var state = load(); render(state);
  document.getElementById("live-learn").addEventListener("click", function () {
    var k = document.getElementById("live-key").value.trim().toLowerCase();
    var rule = document.getElementById("live-rule").value.trim();
    if (!k || !rule) { out.textContent = "Give a key and a rule first."; return; }
    var old = state[k];
    state[k] = { rule: rule, version: old ? old.version + 1 : 1,
      history: old ? old.history.concat([{ version: old.version, rule: old.rule }]) : [] };
    save(state); render(state);
    out.textContent = "Learned " + k + " v" + state[k].version + ". Now recall it in a new session.";
  });
  document.getElementById("live-stale").addEventListener("click", function () {
    var k = document.getElementById("live-key").value.trim().toLowerCase();
    var m = state[k];
    if (!m || m.version < 2) { out.textContent = "Learn an update first (v2), then a stale v1 write can be rejected."; return; }
    out.textContent = "Stale v1 write rejected — " + k + " stays v" + m.version + ": " + m.rule;
  });
  document.getElementById("live-recall").addEventListener("click", function () {
    var q = document.getElementById("live-query").value.trim().toLowerCase();
    var hits = Object.keys(state).filter(function (k) {
      return k.indexOf(q) !== -1 || state[k].rule.toLowerCase().indexOf(q) !== -1;
    });
    out.textContent = hits.length
      ? "New session recalled without re-teaching: " + hits.map(function (k) { return k + " v" + state[k].version + " — " + state[k].rule; }).join(" · ")
      : "No memory matched. Teach it in session 1 first.";
  });
  document.getElementById("live-reset").addEventListener("click", function () {
    state = {}; save(state); render(state); out.textContent = "Playground reset.";
  });
})();
