/* The film plays once when it is seen, then stays still. Everything else on the page stands still. */
"use strict";
const $ = s => document.querySelector(s);
const film = $("#film");
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const seen = new IntersectionObserver(([e]) => { if (e.isIntersecting) { seen.disconnect(); film.play().catch(() => 0); } }, { threshold: .5 });
  seen.observe(film);
}
document.querySelectorAll("input[name=look]").forEach(i => i.addEventListener("change", () => {
  for (const [id, s] of [["small", "on"], ["open", "open"]]) $("#" + id).src = `img/bar-${i.value}-${s}.png`;
}));
const button = $("#copy");
if (navigator.clipboard) button.hidden = false;
button.addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("#commands").textContent); button.textContent = "Copied"; }
  catch { getSelection().selectAllChildren($("#commands")); button.textContent = "Press Ctrl+C"; }
  setTimeout(() => button.textContent = "Copy", 2000);
});
