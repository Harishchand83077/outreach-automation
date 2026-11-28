// The job galaxy: every job as a glowing node around a core (ADR-089).
//
// three.js is loaded only on the Cockpit (React.lazy), so no other screen pays for it. Each node is
// sized by its fit score and coloured by its stage. Drag to spin it (with inertia), hover for a
// label, click to open the job. With no WebGL, or when the person prefers reduced motion, the
// scene is still drawn but never spins by itself; with no WebGL at all it renders nothing and the
// board beneath carries the same information.

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";

const STAGE_COLOR = {
  shortlist: 0x4f8cff,
  prep: 0xa06bff,
  applied: 0x2fd0c4,
  talking: 0xffb340,
  offer: 0x4ade80,
};

/** Evenly spaced points on a sphere, so nodes never pile up however many there are. */
function onSphere(index, count, radius) {
  const y = count === 1 ? 0 : 1 - (index / (count - 1)) * 2;
  const ring = Math.sqrt(Math.max(0, 1 - y * y));
  const theta = Math.PI * (3 - Math.sqrt(5)) * index;
  return new THREE.Vector3(Math.cos(theta) * ring * radius, y * radius, Math.sin(theta) * ring * radius);
}

export default function Galaxy({ nodes, onSelect, reducedMotion }) {
  const mount = useRef(null);
  const latest = useRef({ nodes, onSelect });
  const [hover, setHover] = useState(null);

  useEffect(() => {
    latest.current = { nodes, onSelect };
  });

  useEffect(() => {
    const host = mount.current;
    if (!host) return undefined;

    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      return undefined; // no WebGL: the board below says the same thing
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    host.appendChild(renderer.domElement);
    renderer.domElement.style.display = "block";

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
    camera.position.set(0, 0, 8.2);

    scene.add(new THREE.AmbientLight(0xffffff, 0.55));
    const key = new THREE.PointLight(0x9dc0ff, 28, 30);
    key.position.set(4, 3, 6);
    scene.add(key);

    const world = new THREE.Group();
    scene.add(world);

    // The core: a slow wireframe icosahedron around a bright centre.
    const core = new THREE.Mesh(
      new THREE.IcosahedronGeometry(0.62, 1),
      new THREE.MeshBasicMaterial({ color: 0x6c9fff, wireframe: true, transparent: true, opacity: 0.7 }),
    );
    world.add(core);
    const heart = new THREE.Mesh(
      new THREE.SphereGeometry(0.26, 24, 24),
      new THREE.MeshBasicMaterial({ color: 0xcfe0ff }),
    );
    world.add(heart);

    // Distant stars, so the empty space has depth when the world turns.
    const starCount = 520;
    const starPos = new Float32Array(starCount * 3);
    for (let i = 0; i < starCount; i += 1) {
      const r = 9 + Math.random() * 14;
      const a = Math.random() * Math.PI * 2;
      const b = Math.acos(2 * Math.random() - 1);
      starPos[i * 3] = r * Math.sin(b) * Math.cos(a);
      starPos[i * 3 + 1] = r * Math.sin(b) * Math.sin(a);
      starPos[i * 3 + 2] = r * Math.cos(b);
    }
    const stars = new THREE.Points(
      new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(starPos, 3)),
      new THREE.PointsMaterial({ color: 0xaecbff, size: 0.045, transparent: true, opacity: 0.7 }),
    );
    scene.add(stars);

    // The jobs.
    const list = latest.current.nodes;
    const picks = [];
    const linePoints = [];
    list.forEach((node, index) => {
      const position = onSphere(index, list.length, 2.9 + (index % 3) * 0.25);
      const size = 0.13 + Math.max(0, Math.min(1, node.score ?? 0.4)) * 0.2;
      const color = STAGE_COLOR[node.col] ?? 0x888888;
      const dot = new THREE.Mesh(
        new THREE.SphereGeometry(size, 20, 20),
        new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.9, roughness: 0.35 }),
      );
      dot.position.copy(position);
      dot.userData = node;
      const halo = new THREE.Mesh(
        new THREE.SphereGeometry(size * 2.3, 16, 16),
        new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.12, depthWrite: false }),
      );
      dot.add(halo);
      world.add(dot);
      picks.push(dot);
      linePoints.push(new THREE.Vector3(), position.clone());
    });
    if (linePoints.length) {
      world.add(
        new THREE.LineSegments(
          new THREE.BufferGeometry().setFromPoints(linePoints),
          new THREE.LineBasicMaterial({ color: 0x4f8cff, transparent: true, opacity: 0.12 }),
        ),
      );
    }

    // Size follows the box it lives in.
    const resize = () => {
      const { clientWidth: w, clientHeight: h } = host;
      if (!w || !h) return;
      renderer.setSize(w, h, false);
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(host);

    // Spin by dragging, with inertia; hover and click via a raycaster.
    const ray = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let dragging = false;
    let moved = 0;
    let last = { x: 0, y: 0 };
    let velocity = { x: 0, y: 0.0016 };
    let hovered = null;

    const toNdc = (event) => {
      const box = renderer.domElement.getBoundingClientRect();
      pointer.set(
        ((event.clientX - box.left) / box.width) * 2 - 1,
        -((event.clientY - box.top) / box.height) * 2 + 1,
      );
      return box;
    };
    const down = (event) => {
      dragging = true;
      moved = 0;
      last = { x: event.clientX, y: event.clientY };
      renderer.domElement.setPointerCapture?.(event.pointerId);
    };
    const move = (event) => {
      const box = toNdc(event);
      if (dragging) {
        const dx = event.clientX - last.x;
        const dy = event.clientY - last.y;
        moved += Math.abs(dx) + Math.abs(dy);
        velocity = { x: dy * 0.004, y: dx * 0.004 };
        world.rotation.y += velocity.y;
        world.rotation.x = Math.max(-1.1, Math.min(1.1, world.rotation.x + velocity.x));
        last = { x: event.clientX, y: event.clientY };
        return;
      }
      ray.setFromCamera(pointer, camera);
      const hit = ray.intersectObjects(picks, false)[0]?.object ?? null;
      if (hit !== hovered) {
        hovered = hit;
        renderer.domElement.style.cursor = hit ? "pointer" : "grab";
        setHover(
          hit ? { ...hit.userData, x: event.clientX - box.left, y: event.clientY - box.top } : null,
        );
      } else if (hit) {
        setHover({ ...hit.userData, x: event.clientX - box.left, y: event.clientY - box.top });
      }
    };
    const up = (event) => {
      dragging = false;
      if (moved < 5) {
        toNdc(event);
        ray.setFromCamera(pointer, camera);
        const hit = ray.intersectObjects(picks, false)[0]?.object;
        if (hit) latest.current.onSelect?.(hit.userData);
      }
    };
    const leave = () => {
      hovered = null;
      setHover(null);
    };
    renderer.domElement.style.cursor = "grab";
    renderer.domElement.style.touchAction = "none";
    renderer.domElement.addEventListener("pointerdown", down);
    renderer.domElement.addEventListener("pointermove", move);
    renderer.domElement.addEventListener("pointerup", up);
    renderer.domElement.addEventListener("pointerleave", leave);

    let frame = 0;
    let running = true;
    const startedAt = performance.now();
    const tick = () => {
      if (!running) return;
      const t = (performance.now() - startedAt) / 1000;
      if (!dragging) {
        // Inertia decays toward a gentle idle spin (none at all when motion is reduced).
        const idle = reducedMotion ? 0 : 0.0016;
        velocity.y += (idle - velocity.y) * 0.04;
        velocity.x *= 0.94;
        world.rotation.y += velocity.y;
        world.rotation.x = Math.max(-1.1, Math.min(1.1, world.rotation.x + velocity.x));
      }
      if (!reducedMotion) {
        core.rotation.x = t * 0.35;
        core.rotation.y = t * 0.5;
        heart.scale.setScalar(1 + Math.sin(t * 1.6) * 0.08);
        stars.rotation.y = t * 0.01;
        for (const dot of picks) {
          dot.scale.setScalar(dot === hovered ? 1.45 : 1 + Math.sin(t * 1.4 + dot.position.x) * 0.05);
        }
      }
      renderer.render(scene, camera);
      frame = requestAnimationFrame(tick);
    };
    tick();

    return () => {
      running = false;
      cancelAnimationFrame(frame);
      observer.disconnect();
      renderer.domElement.removeEventListener("pointerdown", down);
      renderer.domElement.removeEventListener("pointermove", move);
      renderer.domElement.removeEventListener("pointerup", up);
      renderer.domElement.removeEventListener("pointerleave", leave);
      scene.traverse((object) => {
        object.geometry?.dispose?.();
        const material = object.material;
        if (Array.isArray(material)) material.forEach((m) => m.dispose());
        else material?.dispose?.();
      });
      renderer.dispose();
      host.removeChild(renderer.domElement);
    };
    // The scene is rebuilt only when the set of jobs changes, not on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nodes.map((n) => `${n.key}:${n.col}`).join("|"), reducedMotion]);

  return (
    <div className="galaxy" ref={mount} aria-label="Your jobs as a 3D map. Drag to rotate.">
      {hover ? (
        <div className="galaxy-tip" style={{ left: hover.x + 14, top: hover.y + 14 }}>
          <strong>{hover.label}</strong>
          <span>
            {hover.company || ""}
            {hover.score != null ? ` / fit ${Math.round(hover.score * 100)}%` : ""}
          </span>
        </div>
      ) : null}
    </div>
  );
}
