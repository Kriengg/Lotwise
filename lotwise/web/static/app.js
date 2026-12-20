// Print button only. Kept in a file (not inline) so the page can use a strict CSP.
document.addEventListener("DOMContentLoaded", () => {
  for (const el of document.querySelectorAll('[data-action="print"]')) {
    el.addEventListener("click", () => window.print());
  }
});
