// Pointer interactions for every screen, installed once by Backdrop and driven by event delegation,
// so no screen has to opt in and none re-renders because the pointer moved.
//
// - spotlight: a light that follows the cursor across cards, stat tiles, rows and panels
//   (`--px` / `--py` on the element under the pointer, read by polish.css);
// - tilt: tiles marked `data-interactive`, and stat tiles, lean toward the pointer (`--rx` / `--ry`);
// - magnetic: primary buttons lean a few pixels toward the pointer (`--tx` / `--ty`);
// - ripple: a click on a button sends a ring from the click point.
//
// All of it writes CSS variables or appends one short-lived span, and all of it is skipped when the
// person prefers reduced motion. Nothing here reads or changes application state.

const SPOT = ".card, .stat, .list-row, .triage-item, .nba-card, .hero-card, .hero-points li, .table-wrap, .lead-row, .mode-option, .empty, .chart, .check-row";
const TILT = "[data-interactive], .stat, .cp-stat, .mode-option";
const MAGNET = ".btn[data-variant='primary']";

export function installInteractions(reduce) {
  let raf = 0;
  let last = null;
  const touched = new Set();

  const apply = () => {
    raf = 0;
    if (!last) return;
    const { target, x, y } = last;
    if (!(target instanceof Element)) return;

    const spot = target.closest(SPOT);
    if (spot) {
      const r = spot.getBoundingClientRect();
      spot.style.setProperty("--px", `${x - r.left}px`);
      spot.style.setProperty("--py", `${y - r.top}px`);
      touched.add(spot);
    }

    if (reduce?.matches) return;

    const tilt = target.closest(TILT);
    if (tilt) {
      const r = tilt.getBoundingClientRect();
      const nx = (x - r.left) / r.width - 0.5;
      const ny = (y - r.top) / r.height - 0.5;
      tilt.style.setProperty("--ry", `${(nx * 7).toFixed(2)}deg`);
      tilt.style.setProperty("--rx", `${(-ny * 7).toFixed(2)}deg`);
      touched.add(tilt);
    }

    const magnet = target.closest(MAGNET);
    if (magnet) {
      const r = magnet.getBoundingClientRect();
      const nx = (x - (r.left + r.width / 2)) / r.width;
      const ny = (y - (r.top + r.height / 2)) / r.height;
      magnet.style.setProperty("--tx", `${(nx * 8).toFixed(1)}px`);
      magnet.style.setProperty("--ty", `${(ny * 6).toFixed(1)}px`);
      touched.add(magnet);
    }
  };

  const move = (e) => {
    last = { target: e.target, x: e.clientX, y: e.clientY };
    if (!raf) raf = requestAnimationFrame(apply);
  };

  // When the pointer leaves an element, put its lean back to rest.
  const leave = (e) => {
    const from = e.target;
    if (!(from instanceof Element)) return;
    for (const el of [...touched]) {
      if (el.contains(e.relatedTarget)) continue;
      if (el === from || from.contains(el) || el.contains(from)) {
        el.style.removeProperty("--rx");
        el.style.removeProperty("--ry");
        el.style.removeProperty("--tx");
        el.style.removeProperty("--ty");
        touched.delete(el);
      }
    }
  };

  const press = (e) => {
    if (reduce?.matches) return;
    const btn = e.target instanceof Element ? e.target.closest(".btn") : null;
    if (!btn || btn.disabled) return;
    const r = btn.getBoundingClientRect();
    const dot = document.createElement("span");
    dot.className = "ripple";
    dot.style.left = `${e.clientX - r.left}px`;
    dot.style.top = `${e.clientY - r.top}px`;
    btn.appendChild(dot);
    setTimeout(() => dot.remove(), 650);
  };

  window.addEventListener("pointermove", move, { passive: true });
  document.addEventListener("pointerout", leave, { passive: true });
  document.addEventListener("pointerdown", press, { passive: true });
  return () => {
    cancelAnimationFrame(raf);
    window.removeEventListener("pointermove", move);
    document.removeEventListener("pointerout", leave);
    document.removeEventListener("pointerdown", press);
  };
}
