// The room behind every screen: a slow aurora, a dot grid and a light that follows the cursor.
//
// One fixed layer, mounted once at the root, so it never remounts when the route changes and the
// motion does not restart. It decorates and nothing else: it is `aria-hidden`, takes no pointer
// events, reads no data, and every screen above it carries its own meaning.
//
// Cost control, because a background must never be what makes the app feel slow:
// - the aurora is drawn on a canvas a quarter of the screen's size (it is blurry by design, the
//   browser scales it up for free);
// - the loop stops while the tab is hidden and when the person prefers reduced motion, which
//   gets one still frame instead;
// - the cursor light is a CSS variable update, throttled to one per animation frame.

import { useEffect, useRef } from "react";

// Hues as [r, g, b]. Blue is the product accent; the others only ever appear blurred together.
const BLOBS = [
  { rgb: [79, 140, 255], r: 0.55, fx: 0.00011, fy: 0.00008, px: 0.0, py: 1.3 },
  { rgb: [160, 107, 255], r: 0.5, fx: 0.00008, fy: 0.00012, px: 2.1, py: 0.4 },
  { rgb: [47, 208, 196], r: 0.42, fx: 0.00013, fy: 0.00009, px: 4.0, py: 2.6 },
  { rgb: [255, 140, 120], r: 0.3, fx: 0.00007, fy: 0.00011, px: 5.2, py: 3.7 },
];

function isLight() {
  const root = document.documentElement;
  const chosen = root.getAttribute("data-theme");
  if (chosen) return chosen === "light";
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ?? false;
}

export default function Backdrop() {
  const canvas = useRef(null);
  const host = useRef(null);

  useEffect(() => {
    const el = canvas.current;
    const ctx = el?.getContext("2d");
    if (!el || !ctx) return undefined;

    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    let w = 0;
    let h = 0;
    let raf = 0;
    let light = isLight();
    let frame = 0;

    const resize = () => {
      w = Math.max(160, Math.round(window.innerWidth / 4));
      h = Math.max(120, Math.round(window.innerHeight / 4));
      el.width = w;
      el.height = h;
    };

    const draw = (t) => {
      frame += 1;
      if (frame % 45 === 0) light = isLight();
      ctx.clearRect(0, 0, w, h);
      ctx.globalCompositeOperation = light ? "source-over" : "lighter";
      const strength = light ? 0.2 : 0.3;
      for (const b of BLOBS) {
        const x = w * (0.5 + 0.42 * Math.sin(t * b.fx + b.px));
        const y = h * (0.5 + 0.42 * Math.cos(t * b.fy + b.py));
        const radius = Math.max(w, h) * b.r;
        const g = ctx.createRadialGradient(x, y, 0, x, y, radius);
        const [r, gr, bl] = b.rgb;
        g.addColorStop(0, `rgba(${r},${gr},${bl},${strength})`);
        g.addColorStop(1, `rgba(${r},${gr},${bl},0)`);
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, w, h);
      }
    };

    const loop = (t) => {
      draw(t);
      raf = requestAnimationFrame(loop);
    };

    const start = () => {
      cancelAnimationFrame(raf);
      if (reduce?.matches || document.hidden) {
        draw(9000); // one still frame
        return;
      }
      raf = requestAnimationFrame(loop);
    };

    resize();
    start();
    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", start);
    reduce?.addEventListener?.("change", start);

    // The cursor light: one CSS-variable write per frame, no React state, no re-render.
    let pending = false;
    let mx = 0;
    let my = 0;
    const move = (e) => {
      mx = e.clientX;
      my = e.clientY;
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => {
        pending = false;
        host.current?.style.setProperty("--mx", `${mx}px`);
        host.current?.style.setProperty("--my", `${my}px`);
      });
    };
    window.addEventListener("pointermove", move, { passive: true });

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      document.removeEventListener("visibilitychange", start);
      reduce?.removeEventListener?.("change", start);
      window.removeEventListener("pointermove", move);
    };
  }, []);

  return (
    <div className="backdrop" ref={host} aria-hidden="true">
      <canvas className="backdrop-aurora" ref={canvas} />
      <div className="backdrop-grid" />
      <div className="backdrop-spot" />
      <div className="backdrop-grain" />
    </div>
  );
}
