// The room behind every screen: a live WebGL field that bends around the cursor.
//
// One fixed layer, mounted once at the root, so it never remounts when the route changes and the
// motion does not restart. It decorates and nothing else: it is `aria-hidden`, takes no pointer
// events, reads no data, and every screen above it carries its own meaning.
//
// What it does: a domain-warped noise field (three palette colours, slowly flowing) is drawn by a
// fragment shader. The cursor pulls the field toward it with a soft swirl, a click sends a ring
// through it, and scrolling nudges it, so the page feels like one surface rather than a sheet.
//
// Cost control, because a background must never be what makes the app feel slow:
// - the shader renders at roughly a third of the screen's pixels (it is blurry by design and the
//   browser scales it up for free) and the loop stops while the tab is hidden;
// - under `prefers-reduced-motion` it draws one still frame and never animates or follows;
// - with no WebGL it falls back to a quarter-size 2D canvas of drifting blobs;
// - the cursor light and the tilt/spotlight on cards (interact.js) are CSS-variable writes.

import { useEffect, useRef } from "react";

import { installInteractions } from "./interact";

const VERT = `attribute vec2 p; void main(){ gl_Position = vec4(p, 0.0, 1.0); }`;

const FRAG = `
precision mediump float;
uniform vec2 uRes;
uniform float uTime;
uniform vec2 uMouse;      // 0..1, y up, already smoothed
uniform vec3 uClick;      // x, y (0..1), seconds since the click
uniform float uScroll;
uniform float uLight;     // 0 dark, 1 light
uniform float uCalm;      // 1 = reduced motion

float hash(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p){
  vec2 i = floor(p), f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x),
             mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}
float fbm(vec2 p){
  float v = 0.0, a = 0.5;
  for (int i = 0; i < 4; i++){ v += a * noise(p); p = p * 2.02 + 7.3; a *= 0.5; }
  return v;
}

void main(){
  vec2 frag = gl_FragCoord.xy / uRes;
  float aspect = uRes.x / uRes.y;
  vec2 uv = vec2(frag.x * aspect, frag.y);
  float t = uTime * 0.045 * (1.0 - 0.9 * uCalm);

  // the cursor drags the field toward itself and swirls it a little
  vec2 m = vec2(uMouse.x * aspect, uMouse.y);
  vec2 d = uv - m;
  float dist = length(d);
  float pull = exp(-dist * dist * 7.0);
  vec2 swirl = vec2(-d.y, d.x) * pull * 0.9;
  uv += swirl - d * pull * 0.25;

  // a click sends a ring outwards
  vec2 c = vec2(uClick.x * aspect, uClick.y);
  float age = uClick.z;
  float ring = 0.0;
  if (age < 2.5) {
    float r = length(uv - c);
    float front = age * 0.55;
    ring = exp(-pow((r - front) * 11.0, 2.0)) * (1.0 - age / 2.5);
    uv += normalize(uv - c + 0.0001) * ring * 0.05;
  }

  vec2 p = uv * 1.55 + vec2(0.0, uScroll * 0.0004);
  vec2 q = vec2(fbm(p + t), fbm(p + vec2(5.2, 1.3) - t));
  vec2 r2 = vec2(fbm(p + 3.2 * q + vec2(1.7, 9.2) + t * 1.3),
                 fbm(p + 3.2 * q + vec2(8.3, 2.8) - t * 1.1));
  float f = fbm(p + 3.4 * r2);

  vec3 blue   = vec3(0.31, 0.55, 1.00);
  vec3 violet = vec3(0.63, 0.42, 1.00);
  vec3 teal   = vec3(0.18, 0.82, 0.77);
  vec3 coral  = vec3(1.00, 0.55, 0.47);

  vec3 col = mix(blue, violet, clamp(f * 1.6, 0.0, 1.0));
  col = mix(col, teal, clamp(length(q) * 0.9 - 0.25, 0.0, 1.0) * 0.8);
  col = mix(col, coral, clamp(r2.x * r2.y * 2.2 - 0.45, 0.0, 1.0) * 0.5);

  float body = smoothstep(0.18, 0.95, f) * (0.5 + 0.5 * length(q));
  float glow = pull * 0.35 + ring * 0.7;

  vec3 darkBase = vec3(0.035, 0.043, 0.059);
  vec3 lightBase = vec3(0.965, 0.969, 0.976);
  vec3 outc;
  if (uLight < 0.5) {
    outc = darkBase + col * (body * 0.42 + glow * 0.5);
  } else {
    outc = mix(lightBase, mix(lightBase, col, 0.75), body * 0.36 + glow * 0.35);
  }

  // soft vignette keeps the edges calm so content always reads
  vec2 vv = frag - 0.5;
  float vig = 1.0 - dot(vv, vv) * 0.55;
  outc = mix(uLight < 0.5 ? darkBase : lightBase, outc, clamp(vig, 0.0, 1.0));
  gl_FragColor = vec4(outc, 1.0);
}
`;

const BLOBS = [
  { rgb: [79, 140, 255], r: 0.55, fx: 0.00011, fy: 0.00008, px: 0.0, py: 1.3 },
  { rgb: [160, 107, 255], r: 0.5, fx: 0.00008, fy: 0.00012, px: 2.1, py: 0.4 },
  { rgb: [47, 208, 196], r: 0.42, fx: 0.00013, fy: 0.00009, px: 4.0, py: 2.6 },
];

function isLight() {
  const chosen = document.documentElement.getAttribute("data-theme");
  if (chosen) return chosen === "light";
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ?? false;
}

function compile(gl, type, source) {
  const shader = gl.createShader(type);
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) return null;
  return shader;
}

/** Start the shader. Returns a stop function, or null when WebGL is not available. */
function startShader(el, reduce) {
  const gl = el.getContext("webgl", { antialias: false, alpha: false, powerPreference: "low-power" });
  if (!gl) return null;
  const vs = compile(gl, gl.VERTEX_SHADER, VERT);
  const fs = compile(gl, gl.FRAGMENT_SHADER, FRAG);
  if (!vs || !fs) return null;
  const program = gl.createProgram();
  gl.attachShader(program, vs);
  gl.attachShader(program, fs);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);

  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(program, "p");
  gl.enableVertexAttribArray(loc);
  gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);

  const u = (name) => gl.getUniformLocation(program, name);
  const U = {
    res: u("uRes"), time: u("uTime"), mouse: u("uMouse"), click: u("uClick"),
    scroll: u("uScroll"), light: u("uLight"), calm: u("uCalm"),
  };

  let w = 0;
  let h = 0;
  let raf = 0;
  let light = isLight();
  let frame = 0;
  const target = { x: 0.7, y: 0.65 };
  const mouse = { x: 0.7, y: 0.65 };
  const click = { x: 0.5, y: 0.5, at: -100 };

  const resize = () => {
    const scale = 0.26;
    w = Math.max(240, Math.round(window.innerWidth * scale));
    h = Math.max(160, Math.round(window.innerHeight * scale));
    el.width = w;
    el.height = h;
    gl.viewport(0, 0, w, h);
  };

  const draw = (now) => {
    frame += 1;
    if (frame % 45 === 0) light = isLight();
    mouse.x += (target.x - mouse.x) * 0.06;
    mouse.y += (target.y - mouse.y) * 0.06;
    gl.uniform2f(U.res, w, h);
    gl.uniform1f(U.time, now / 1000 + 12);
    gl.uniform2f(U.mouse, mouse.x, mouse.y);
    gl.uniform3f(U.click, click.x, click.y, (now - click.at) / 1000);
    gl.uniform1f(U.scroll, window.scrollY);
    gl.uniform1f(U.light, light ? 1 : 0);
    gl.uniform1f(U.calm, reduce?.matches ? 1 : 0);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };

  // 30 frames a second is plenty for a slow field and halves the work.
  let lastDraw = 0;
  const loop = (now) => {
    raf = requestAnimationFrame(loop);
    if (now - lastDraw < 32) return;
    lastDraw = now;
    draw(now);
  };
  const start = () => {
    cancelAnimationFrame(raf);
    if (reduce?.matches || document.hidden) {
      draw(9000);
      return;
    }
    raf = requestAnimationFrame(loop);
  };

  const move = (e) => {
    if (reduce?.matches) return;
    target.x = e.clientX / window.innerWidth;
    target.y = 1 - e.clientY / window.innerHeight;
  };
  const press = (e) => {
    if (reduce?.matches) return;
    click.x = e.clientX / window.innerWidth;
    click.y = 1 - e.clientY / window.innerHeight;
    click.at = performance.now();
  };

  resize();
  start();
  window.addEventListener("resize", resize);
  document.addEventListener("visibilitychange", start);
  reduce?.addEventListener?.("change", start);
  window.addEventListener("pointermove", move, { passive: true });
  window.addEventListener("pointerdown", press, { passive: true });

  return () => {
    cancelAnimationFrame(raf);
    window.removeEventListener("resize", resize);
    document.removeEventListener("visibilitychange", start);
    reduce?.removeEventListener?.("change", start);
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerdown", press);
    gl.getExtension("WEBGL_lose_context")?.loseContext();
  };
}

/** The fallback: a few blurred blobs on a quarter-size 2D canvas. */
function startBlobs(el, reduce) {
  const ctx = el.getContext("2d");
  if (!ctx) return () => {};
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
    for (const b of BLOBS) {
      const x = w * (0.5 + 0.42 * Math.sin(t * b.fx + b.px));
      const y = h * (0.5 + 0.42 * Math.cos(t * b.fy + b.py));
      const g = ctx.createRadialGradient(x, y, 0, x, y, Math.max(w, h) * b.r);
      const [r, gr, bl] = b.rgb;
      g.addColorStop(0, `rgba(${r},${gr},${bl},${light ? 0.2 : 0.3})`);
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
      draw(9000);
      return;
    }
    raf = requestAnimationFrame(loop);
  };
  resize();
  start();
  window.addEventListener("resize", resize);
  document.addEventListener("visibilitychange", start);
  return () => {
    cancelAnimationFrame(raf);
    window.removeEventListener("resize", resize);
    document.removeEventListener("visibilitychange", start);
  };
}

export default function Backdrop() {
  const shader = useRef(null);
  const fallback = useRef(null);
  const host = useRef(null);

  useEffect(() => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    let stop = null;
    if (shader.current) stop = startShader(shader.current, reduce);
    if (!stop && fallback.current) {
      shader.current.style.display = "none";
      fallback.current.style.display = "block";
      stop = startBlobs(fallback.current, reduce);
    }

    // The cursor light, plus tilt / spotlight / ripple on the cards (interact.js).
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
    const removeInteractions = installInteractions(reduce);

    return () => {
      stop?.();
      removeInteractions();
      window.removeEventListener("pointermove", move);
    };
  }, []);

  return (
    <div className="backdrop" ref={host} aria-hidden="true">
      <canvas className="backdrop-aurora" ref={shader} />
      <canvas className="backdrop-aurora" ref={fallback} style={{ display: "none", filter: "blur(36px) saturate(1.25)" }} />
      <div className="backdrop-grid" />
      <div className="backdrop-spot" />
      <div className="backdrop-grain" />
    </div>
  );
}
