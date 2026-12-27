// theme.js — theme toggle, persistence, nav active state, one-time line-art draw-in, embeds.
// The saved theme is first applied by the inline script in each page's <head>.
(function () {
  "use strict";

  var KEY = "theme";
  var root = document.documentElement;
  var toggle = document.querySelector("[data-theme-toggle]");

  // Storage can throw when the browser blocks it; the toggle still works for the visit.
  function save(theme) {
    try {
      localStorage.setItem(KEY, theme);
    } catch (e) {}
  }

  function isLight() {
    return root.getAttribute("data-theme") === "light";
  }

  function apply(theme) {
    if (theme === "light") {
      root.setAttribute("data-theme", "light");
    } else {
      root.removeAttribute("data-theme");
    }
    if (toggle) toggle.setAttribute("aria-pressed", String(isLight()));
  }

  apply(isLight() ? "light" : "dark");

  if (toggle) {
    toggle.addEventListener("click", function () {
      var next = isLight() ? "dark" : "light";
      apply(next);
      save(next);
    });
  }

  // Keep other open tabs in step.
  window.addEventListener("storage", function (event) {
    if (event.key === KEY) apply(event.newValue);
  });

  // Pages restored by the back button skip the head script, so re-read the theme.
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) return;
    try {
      apply(localStorage.getItem(KEY));
    } catch (e) {}
  });

  // Stream and chat frames. They need a real web address, so from disk the note stays instead.
  if (/^https?:$/.test(location.protocol)) {
    document.querySelectorAll("iframe[data-src]").forEach(function (frame) {
      var src = frame.getAttribute("data-src");
      // Twitch only plays on a page that names its own host.
      if (frame.hasAttribute("data-parent")) src += "&parent=" + location.hostname;
      frame.src = src;
      frame.hidden = false;
    });
  }

  // Line art draws itself in once, the first time it scrolls into view.
  // Without this script, or with reduced motion, the art is simply already drawn.
  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!still && "IntersectionObserver" in window) {
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        observer.unobserve(entry.target);
        entry.target.classList.remove("is-waiting");
        entry.target.classList.add("is-drawing");
      });
    });
    document.querySelectorAll(".draw").forEach(function (art) {
      art.classList.add("is-waiting");
      observer.observe(art);
    });
  }

  // Nav: match on file name, with or without .html, so it works from disk and on a host.
  function pageName(path) {
    return path.split("/").pop().replace(/\.html$/, "") || "index";
  }

  var nav = document.querySelector(".nav");
  if (!nav) return;

  var links = Array.prototype.slice.call(nav.querySelectorAll("a"));
  var here = pageName(location.pathname);
  var current = links.filter(function (link) {
    return pageName(link.pathname) === here;
  })[0];
  if (!current) return;

  links.forEach(function (link) {
    link.removeAttribute("aria-current");
  });
  current.setAttribute("aria-current", "page");

  // In the narrow scroll strip, bring the active item into view.
  var overshoot = current.getBoundingClientRect().right - nav.getBoundingClientRect().right;
  if (overshoot > 0) nav.scrollLeft += overshoot + 4;
})();
