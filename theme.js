// Light / dark switch. The page's first script (in <head>, before any paint) sets <html data-theme> from the
// stored choice or the device; this file owns the button and keeps the page in step afterwards.
// With no stored choice the page follows the device, also when the device changes while the page is open.
// Storage may be blocked: then the switch works for this visit and nothing is remembered.
(function () {
  const KEY = "theme";
  const root = document.documentElement;
  const device = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;

  function stored() {
    try {
      const v = localStorage.getItem(KEY);
      return v === "light" || v === "dark" ? v : null;
    } catch { return null; }
  }
  const current = () => (root.getAttribute("data-theme") === "light" ? "light" : "dark");

  // The button names what a press does. The key sits in data-i18n-attr, so a language change re-reads it.
  function label() {
    const btn = document.getElementById("theme-toggle");
    if (!btn || typeof t !== "function") return;
    const key = current() === "light" ? "themeToDark" : "themeToLight";
    btn.setAttribute("data-i18n-attr", `aria-label:${key},title:${key}`);
    btn.setAttribute("aria-label", t(key));
    btn.setAttribute("title", t(key));
  }

  function apply(theme) {
    const changed = theme !== current();
    root.setAttribute("data-theme", theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    // the page's own background: gold and silver pages have different ones
    if (meta) meta.setAttribute("content", getComputedStyle(root).getPropertyValue("--ink").trim());
    label();
    if (changed) document.dispatchEvent(new Event("themechange")); // the charts are canvas: app.js redraws them
  }

  let picked = stored(); // kept here too, so a blocked storage does not let the device undo a choice
  document.getElementById("theme-toggle")?.addEventListener("click", () => {
    picked = current() === "light" ? "dark" : "light";
    try { localStorage.setItem(KEY, picked); } catch {}
    apply(picked);
  });
  device?.addEventListener?.("change", (e) => { if (!picked) apply(e.matches ? "light" : "dark"); });
  window.addEventListener("storage", (e) => { // the choice made in another tab
    if (e.key !== KEY) return;
    picked = stored();
    apply(picked || (device?.matches ? "light" : "dark"));
  });
  new MutationObserver(label).observe(root, { attributeFilter: ["lang"] }); // both pages set <html lang>
  label();
})();
