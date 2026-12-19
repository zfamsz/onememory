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
