// Light / dark switch. Loaded in <head> so the saved choice applies before the page draws.
// With no saved choice the page follows the computer's setting.
(function () {
  "use strict";
  var KEY = "fb.theme";
  var root = document.documentElement;
  function saved() { try { return localStorage.getItem(KEY); } catch (e) { return null; } }
  function current() {
    var theme = root.getAttribute("data-theme");
    if (theme) return theme;
    return window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  var choice = saved();
  if (choice === "light" || choice === "dark") root.setAttribute("data-theme", choice);

  function label(button) {
    var dark = current() === "dark";
    button.setAttribute("aria-pressed", String(dark));
    button.setAttribute("title", dark ? "Switch to light mode" : "Switch to dark mode");
    button.querySelector(".theme-text").textContent = dark ? "Light" : "Dark";
  }
  document.addEventListener("DOMContentLoaded", function () {
    var button = document.getElementById("theme-toggle");
    if (!button) return;
    label(button);
    button.addEventListener("click", function () {
      var next = current() === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem(KEY, next); } catch (e) { /* remembered for this visit only */ }
      label(button);
    });
    if (window.matchMedia) {
      matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function () { label(button); });
    }
  });
})();
