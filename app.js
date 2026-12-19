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
