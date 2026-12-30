// The theme follows the system until the visitor picks the other one; picking the theme of the system again forgets the choice.
(function () {
  var system = matchMedia("(prefers-color-scheme: dark)"), chosen = null, original = new Map();
  try { chosen = localStorage.getItem("theme"); } catch (e) {}
  if (chosen !== "light" && chosen !== "dark") chosen = null;
  function shown() { return chosen || (system.matches ? "dark" : "light"); }
  // The media query of a style rule, a picture or a meta element, answered by the choice instead of the system.
  function answer(owner, media, put) {
    if (!original.has(owner)) original.set(owner, media);
    media = original.get(owner);
    if (!/prefers-color-scheme/.test(media)) return;
    put(!chosen ? media : media.replace(/\(prefers-color-scheme:\s*(\w+)\)/g, function (all, theme) {
      return theme === chosen ? "(min-width: 0px)" : "(max-width: 0px)";
    }));
  }
  function paint() {
    document.documentElement.style.colorScheme = chosen || "";
    [].forEach.call(document.styleSheets, function (sheet) {
      [].forEach.call(sheet.cssRules, function (rule) {
        if (rule.media) answer(rule, rule.media.mediaText, function (media) { rule.media.mediaText = media; });
      });
    });
    document.querySelectorAll("source[media], meta[media]").forEach(function (element) {
      answer(element, element.media, function (media) { if (element.media !== media) element.media = media; });
    });
  }
  paint();
  document.addEventListener("DOMContentLoaded", function () {
    paint();
    var button = document.querySelector(".theme");
    function name() { button.title = button.innerText.trim(); }
    button.addEventListener("mouseenter", name);
    button.addEventListener("click", function () {
      var next = shown() === "dark" ? "light" : "dark";
      chosen = next === (system.matches ? "dark" : "light") ? null : next;
      try { if (chosen) localStorage.setItem("theme", chosen); else localStorage.removeItem("theme"); } catch (e) {}
      paint();
      name();
    });
  });
})();
