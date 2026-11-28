// The job-hunt cockpit (ADR-089): the whole hunt on one screen, everything directly manipulable.
//
// A 3D galaxy of every job, a live pipeline you drag cards through, tilt cards with a fit gauge,
// and a slide-over with the pack. **Nothing here sends anything or spends a credit**: dragging a
// card changes where it sits in your own pipeline (the same status route the Opportunities screen
// uses), and the slide-over is the free, read-only pack.
//
// Hooks: every component declares all of its hooks before any early return (a hook after a return
// blanked the whole dashboard once; tests/unit/test_dashboard_hooks_precede_early_returns.py).

import { Suspense, lazy, useEffect, useMemo, useRef, useState } from "react";
import {
  AnimatePresence,
  animate,
  motion,
  useMotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
} from "framer-motion";

import { postJson } from "./api";
import { Pack } from "./Shortlist";
import { useLoad } from "./useLoad";
import "./cockpit.css";

const Galaxy = lazy(() => import("./Galaxy"));

const COLUMNS = [
  { id: "shortlist", label: "Shortlist", hint: "Cleared your threshold", color: "#4f8cff" },
  {
    id: "prep",
    label: "Preparing",
    hint: "Tailor, find people",
    color: "#a06bff",
    statuses: ["saved", "preparing", "ready"],
    drop: "preparing",
  },
  {
    id: "applied",
    label: "Applied",
    hint: "Waiting to hear",
    color: "#2fd0c4",
    statuses: ["applied"],
    drop: "applied",
  },
  {
    id: "talking",
    label: "In conversation",
    hint: "Replies and interviews",
    color: "#ffb340",
    statuses: ["in_conversation", "interviewing"],
    drop: "in_conversation",
  },
  {
    id: "offer",
    label: "Offer",
    hint: "You did it",
    color: "#4ade80",
    statuses: ["offer"],
    drop: "offer",
  },
];

function columnOf(status) {
  return COLUMNS.find((column) => column.statuses?.includes(status))?.id ?? null;
}

/** A number that counts up to its value instead of appearing. */
function Counter({ value }) {
  const reduced = useReducedMotion();
  const node = useRef(null);
  useEffect(() => {
    if (!node.current) return undefined;
    if (reduced) {
      node.current.textContent = String(value);
      return undefined;
    }
    const controls = animate(Number(node.current.textContent) || 0, value, {
      duration: 0.9,
      ease: "easeOut",
      onUpdate: (v) => {
        if (node.current) node.current.textContent = String(Math.round(v));
      },
    });
    return () => controls.stop();
  }, [value, reduced]);
  return <span ref={node}>0</span>;
}

/** A radial gauge that sweeps to the score. Colour runs from amber to green with the score. */
function FitGauge({ score, size = 46 }) {
  const reduced = useReducedMotion();
  const pct = Math.round(Math.max(0, Math.min(1, score)) * 100);
  const radius = (size - 8) / 2;
  const hue = 40 + (pct / 100) * 100;
  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      role="img"
      aria-label={`Fit ${pct} percent`}
    >
      <circle cx={size / 2} cy={size / 2} r={radius} className="gauge-track" />
      <motion.circle
        cx={size / 2}
        cy={size / 2}
        r={radius}
        className="gauge-arc"
        stroke={`hsl(${hue} 85% 58%)`}
        transform={`rotate(-90 ${size / 2} ${size / 2})`}
        initial={{ pathLength: reduced ? score : 0 }}
        animate={{ pathLength: score }}
        transition={{ duration: reduced ? 0 : 1.1, ease: "easeOut" }}
      />
      <text x="50%" y="50%" dy="0.35em" textAnchor="middle" className="gauge-text">
        {pct}
      </text>
    </svg>
  );
}

/** A card that tilts toward the pointer, with a glare that follows it, and can be dragged. */
function JobCard({ card, onOpen, onDragState, onDrop }) {
  const reduced = useReducedMotion();
  const rx = useMotionValue(0);
  const ry = useMotionValue(0);
  const sx = useSpring(rx, { stiffness: 220, damping: 18 });
  const sy = useSpring(ry, { stiffness: 220, damping: 18 });
  const glareX = useMotionValue(50);
  const glareY = useMotionValue(50);
  const glare = useTransform(
    [glareX, glareY],
    ([x, y]) => `radial-gradient(circle at ${x}% ${y}%, rgba(255,255,255,0.22), transparent 55%)`,
  );
  const dragging = useRef(false);

  const track = (event) => {
    if (reduced || dragging.current) return;
    const box = event.currentTarget.getBoundingClientRect();
    const px = (event.clientX - box.left) / box.width;
    const py = (event.clientY - box.top) / box.height;
    ry.set((px - 0.5) * 14);
    rx.set((0.5 - py) * 14);
    glareX.set(px * 100);
    glareY.set(py * 100);
  };
  const rest = () => {
    rx.set(0);
    ry.set(0);
  };

  return (
    <motion.li
      layout
      layoutId={card.key}
      className="job-card"
      style={{ perspective: 800 }}
      initial={{ opacity: 0, y: 14, scale: 0.96 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, scale: 0.9 }}
      transition={{ type: "spring", stiffness: 380, damping: 30 }}
      drag
      dragSnapToOrigin
      dragElastic={0.18}
      whileDrag={{ scale: 1.06, rotate: 2, zIndex: 50, cursor: "grabbing" }}
      onDragStart={() => {
        dragging.current = true;
        rest();
      }}
      onDrag={(event) => onDragState(event.clientX, event.clientY)}
      onDragEnd={(event) => {
        dragging.current = false;
        onDrop(card, event.clientX, event.clientY);
      }}
    >
      <motion.div
        className="job-card-face"
        style={{ rotateX: sx, rotateY: sy, transformStyle: "preserve-3d", "--stage": card.color }}
        onPointerMove={track}
        onPointerLeave={rest}
        onClick={() => onOpen(card)}
        tabIndex={0}
        role="button"
        aria-label={`Open ${card.title}`}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            onOpen(card);
          }
        }}
      >
        <motion.span className="job-card-glare" style={{ background: glare }} aria-hidden="true" />
        <div className="job-card-body">
          <div className="job-card-text">
            <strong>{card.title}</strong>
            <span>{card.company || "company not recorded"}</span>
          </div>
          {card.score != null ? <FitGauge score={card.score} /> : null}
        </div>
      </motion.div>
    </motion.li>
  );
}

function Drawer({ card, campaign, onClose, onError, onToast, onChanged }) {
  useEffect(() => {
    if (!card) return undefined;
    const onKey = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [card, onClose]);

  return (
    <AnimatePresence>
      {card ? (
        <>
          <motion.div
            key="scrim"
            className="cp-drawer-scrim"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.aside
            key="panel"
            className="cp-drawer"
            role="dialog"
            aria-label={card.title}
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", stiffness: 320, damping: 34 }}
          >
            <header className="cp-drawer-head">
              <div>
                <h2>{card.title}</h2>
                <span className="muted">{card.company}</span>
              </div>
              <button type="button" className="secondary" onClick={onClose}>
                Close
              </button>
            </header>
            {card.jobPostId ? (
              <Pack
                jobPostId={card.jobPostId}
                campaign={campaign}
                onError={onError}
                onToast={onToast}
                onChanged={onChanged}
              />
            ) : (
              <p className="muted">This opportunity is not tied to a saved posting.</p>
            )}
          </motion.aside>
        </>
      ) : null}
    </AnimatePresence>
  );
}

export default function Cockpit({ campaign, onError, onToast }) {
  const reduced = useReducedMotion();
  const shortlist = useLoad("/shortlist", onError);
  const opportunities = useLoad("/opportunities", onError);
  const [moved, setMoved] = useState({});
  const [overColumn, setOverColumn] = useState(null);
  const [open, setOpen] = useState(null);

  const cards = useMemo(() => {
    const color = (id) => COLUMNS.find((column) => column.id === id)?.color;
    const fromOpps = (opportunities.data?.opportunities ?? [])
      .filter((row) => row.status !== "closed")
      .map((row) => {
        const col = columnOf(row.status);
        return {
          key: `o:${row.id}`,
          kind: "opp",
          oppId: row.id,
          jobPostId: row.job_post_id,
          title: row.title,
          company: row.company_domain,
          domain: row.company_domain,
          score: row.fit_score ?? null,
          label: row.title,
          col,
          color: color(col),
        };
      })
      .filter((row) => row.col);
    const fromList = (shortlist.data?.shortlist ?? []).map((row) => ({
      key: `p:${row.job_post_id}`,
      kind: "post",
      jobPostId: row.job_post_id,
      title: row.title,
      company: row.company_domain || row.board_slug,
      domain: row.company_domain,
      score: row.score,
      label: row.title,
      col: "shortlist",
      color: color("shortlist"),
    }));
    return [...fromList, ...fromOpps].map((card) => {
      const col = moved[card.key] ?? card.col;
      return { ...card, col, color: color(col) };
    });
  }, [shortlist.data, opportunities.data, moved]);

  const byColumn = (id) => cards.filter((card) => card.col === id);
  const columnAt = (x, y) => {
    for (const element of document.elementsFromPoint(x, y)) {
      const id = element.closest?.("[data-column]")?.getAttribute("data-column");
      if (id) return id;
    }
    return null;
  };

  const refresh = () => {
    shortlist.reload();
    opportunities.reload();
  };

  const move = async (card, to) => {
    const target = COLUMNS.find((column) => column.id === to);
    if (!target || card.col === to) return;
    if (to === "shortlist") {
      onToast?.("Shortlist is filled by your fit scores; cards cannot be dragged back into it.");
      return;
    }
    setMoved((now) => ({ ...now, [card.key]: to }));
    try {
      if (card.kind === "post") {
        const created = await postJson("/opportunities", {
          json: { title: card.title, job_post_id: card.jobPostId, company_domain: card.domain },
        });
        // A new opportunity starts as "saved", which is already in Preparing.
        if (target.drop !== "preparing") {
          await postJson(`/opportunities/${created.opportunity.id}/status`, {
            json: { to_status: target.drop },
          });
        }
      } else {
        await postJson(`/opportunities/${card.oppId}/status`, { json: { to_status: target.drop } });
      }
      onToast?.(`Moved to ${target.label}.`);
    } catch (error) {
      // The server's reason (an illegal move, say) is shown, and the card returns where it was.
      onError?.(error);
    } finally {
      setMoved((now) => {
        const next = { ...now };
        delete next[card.key];
        return next;
      });
      refresh();
    }
  };

  const total = cards.length;
  const shortlisted = byColumn("shortlist");
  const avgFit = shortlisted.length
    ? Math.round((shortlisted.reduce((sum, card) => sum + (card.score ?? 0), 0) / shortlisted.length) * 100)
    : 0;
  const loaded = shortlist.asked && opportunities.asked;

  return (
    <div className="cockpit">
      <div className="aurora" aria-hidden="true" />

      <section className="cp-hero">
        <div className="cp-hero-copy">
          <p className="cp-eyebrow">Job hunt</p>
          <h1>Your hunt, at a glance</h1>
          <p className="muted">
            Every job is a node: bigger is a better fit, colour is the stage. Drag the map to spin
            it, click a node to open it, and drag cards below to move them along.
          </p>
          <div className="cp-stat-row">
            <div className="cp-stat">
              <b>
                <Counter value={total} />
              </b>
              <span>in play</span>
            </div>
            <div className="cp-stat">
              <b>
                <Counter value={shortlisted.length} />
              </b>
              <span>to review</span>
            </div>
            <div className="cp-stat">
              <b>
                <Counter value={byColumn("applied").length + byColumn("talking").length} />
              </b>
              <span>out there</span>
            </div>
            <div className="cp-stat">
              <b>
                <Counter value={avgFit} />%
              </b>
              <span>avg fit</span>
            </div>
          </div>
        </div>
        <div className="cp-hero-scene">
          <Suspense fallback={<div className="scene-loading" />}>
            <Galaxy nodes={cards} onSelect={setOpen} reducedMotion={Boolean(reduced)} />
          </Suspense>
        </div>
      </section>

      <section className="board" aria-label="Pipeline">
        {COLUMNS.map((column) => {
          const items = byColumn(column.id);
          return (
            <motion.div
              key={column.id}
              data-column={column.id}
              className={`lane${overColumn === column.id ? " lane-over" : ""}`}
              style={{ "--stage": column.color }}
              animate={{ scale: overColumn === column.id ? 1.015 : 1 }}
              transition={{ type: "spring", stiffness: 300, damping: 24 }}
            >
              <header className="lane-head">
                <span className="lane-dot" />
                <strong>{column.label}</strong>
                <span className="lane-count">{items.length}</span>
              </header>
              <p className="lane-hint">{column.hint}</p>
              <ul className="lane-list">
                <AnimatePresence>
                  {items.map((card) => (
                    <JobCard
                      key={card.key}
                      card={card}
                      onOpen={setOpen}
                      onDragState={(x, y) => {
                        const next = columnAt(x, y);
                        setOverColumn((now) => (now === next ? now : next));
                      }}
                      onDrop={(dropped, x, y) => {
                        const to = columnAt(x, y);
                        setOverColumn(null);
                        if (to) void move(dropped, to);
                      }}
                    />
                  ))}
                </AnimatePresence>
                {loaded && items.length === 0 ? (
                  <li className="lane-empty">
                    {column.id === "shortlist"
                      ? "Save a job with its text and confirm some facts; matches land here."
                      : "Drop a card here"}
                  </li>
                ) : null}
              </ul>
            </motion.div>
          );
        })}
      </section>

      <Drawer
        card={open}
        campaign={campaign}
        onClose={() => setOpen(null)}
        onError={onError}
        onToast={onToast}
        onChanged={() => {
          setOpen(null);
          refresh();
        }}
      />
    </div>
  );
}
