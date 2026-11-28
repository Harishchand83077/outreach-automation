// Today: what is due, with a satisfying way to finish it (ADR-090).
//
// Tasks slide away on completion with a drawn check, and a ring fills as the day's list empties.
// Completing a task is the same single request as before; nothing here sends anything.

import { useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";

import { Empty, PageHeader, Skeleton, useLoad } from "./ui";
import { getJson, postJson } from "./api";

function Ring({ done, total }) {
  const reduced = useReducedMotion();
  const fraction = total ? done / total : 0;
  return (
    <div className="today-ring" role="img" aria-label={`${done} of ${total} done`}>
      <svg width="76" height="76" viewBox="0 0 76 76">
        <circle cx="38" cy="38" r="32" className="today-ring-track" />
        <motion.circle
          cx="38"
          cy="38"
          r="32"
          className="today-ring-arc"
          transform="rotate(-90 38 38)"
          initial={false}
          animate={{ pathLength: fraction }}
          transition={{ duration: reduced ? 0 : 0.7, ease: "easeOut" }}
        />
      </svg>
      <span>
        {done}/{total}
      </span>
    </div>
  );
}

function Check({ checked }) {
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
      <circle cx="11" cy="11" r="10" className="today-box" />
      <motion.path
        d="M6 11.5l3.2 3.2L16 7.8"
        className="today-tick"
        initial={false}
        animate={{ pathLength: checked ? 1 : 0, opacity: checked ? 1 : 0 }}
        transition={{ duration: 0.25 }}
      />
    </svg>
  );
}

export default function Today() {
  const [data, load] = useLoad(() => getJson("/opportunities/today"));
  const [finishing, setFinishing] = useState({});
  const [doneCount, setDoneCount] = useState(0);

  async function markDone(task) {
    setFinishing((now) => ({ ...now, [task.id]: true }));
    try {
      await postJson(`/tasks/${task.id}`, { json: { task_status: "done" } });
      // Let the check draw before the card leaves.
      setTimeout(() => {
        setDoneCount((n) => n + 1);
        load.reload();
      }, 320);
    } catch {
      setFinishing((now) => ({ ...now, [task.id]: false }));
    }
  }

  const tasks = data?.tasks ?? [];
  const pending = tasks.filter((t) => t.status === "pending");
  const total = pending.length + doneCount;

  return (
    <div className="today">
      <PageHeader
        eyebrow="Today"
        title="What is due"
        actions={total > 0 ? <Ring done={doneCount} total={total} /> : null}
      >
        Tasks from your opportunities show up here the day they fall due.
      </PageHeader>
      {load.loading ? (
        <Skeleton rows={3} />
      ) : pending.length === 0 ? (
        <Empty title={doneCount ? "All done for today" : "Nothing due today"}>
          {doneCount
            ? "Nice. New tasks appear when an opportunity needs a follow-up."
            : "Tasks from your opportunities appear here when they are due."}
        </Empty>
      ) : (
        <ul className="today-list">
          <AnimatePresence initial={false}>
            {pending.map((t) => (
              <motion.li
                key={t.id}
                layout
                className="card today-card"
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, x: 90, scale: 0.96 }}
                transition={{ type: "spring", stiffness: 340, damping: 30 }}
              >
                <button
                  type="button"
                  className="today-check"
                  aria-label={`Mark done: ${t.title}`}
                  onClick={() => markDone(t)}
                  disabled={Boolean(finishing[t.id])}
                >
                  <Check checked={Boolean(finishing[t.id])} />
                </button>
                <div className="today-text">
                  <strong>{t.title}</strong>
                  {t.due_at ? (
                    <span className="muted">Due {new Date(t.due_at).toLocaleDateString()}</span>
                  ) : null}
                </div>
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
      )}
    </div>
  );
}
