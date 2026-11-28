import { useState } from "react";
import { motion } from "framer-motion";

import { FitGauge } from "./FitGauge";
import { Empty, PageHeader, Skeleton, useLoad } from "./ui";
import { getJson, postJson } from "./api";
import "./cockpit.css";

//: One colour per stage, shared with the Cockpit's lanes.
const STAGE_COLOR = {
  saved: "#4f8cff",
  preparing: "#a06bff",
  ready: "#8f7bff",
  applied: "#2fd0c4",
  in_conversation: "#ffb340",
  interviewing: "#ff8a4c",
  offer: "#4ade80",
  closed: "#7a8494",
};

const STATUSES = [
  "saved",
  "preparing",
  "ready",
  "applied",
  "in_conversation",
  "interviewing",
  "offer",
  "closed",
];

const STATUS_LABEL = {
  saved: "Saved",
  preparing: "Preparing",
  ready: "Ready",
  applied: "Applied",
  in_conversation: "In conversation",
  interviewing: "Interviewing",
  offer: "Offer",
  closed: "Closed",
};

function statusTone(s) {
  if (s === "closed") return "var(--text-muted)";
  if (s === "offer") return "var(--brand)";
  if (s === "interviewing" || s === "in_conversation") return "#2ea043";
  return "inherit";
}

function OpportunityCard({ opp, onClick, index = 0 }) {
  return (
    <motion.li
      className="job-card opp-card"
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: Math.min(index, 8) * 0.04, type: "spring", stiffness: 380, damping: 30 }}
      whileHover={{ y: -3 }}
    >
      <div
        className="job-card-face"
        style={{ "--stage": STAGE_COLOR[opp.status] ?? STAGE_COLOR.saved }}
        role="button"
        tabIndex={0}
        aria-label={`Open ${opp.title}`}
        onClick={() => onClick(opp)}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            onClick(opp);
          }
        }}
      >
        <div className="job-card-body">
          <div className="job-card-text">
            <strong>{opp.title}</strong>
            <span>{opp.company_domain || STATUS_LABEL[opp.status] || opp.status}</span>
          </div>
          {opp.fit_score != null ? <FitGauge score={opp.fit_score} /> : null}
        </div>
      </div>
    </motion.li>
  );
}

function PipelineBoard({ opps, onSelect }) {
  const cols = STATUSES.filter((s) => s !== "closed");
  return (
    <div className="opp-board">
      {cols.map((s) => {
        const items = opps.filter((o) => o.status === s);
        return (
          <div key={s} className="lane" style={{ "--stage": STAGE_COLOR[s] }}>
            <header className="lane-head">
              <span className="lane-dot" />
              <strong>{STATUS_LABEL[s]}</strong>
              <span className="lane-count">{items.length}</span>
            </header>
            <ul className="lane-list">
              {items.map((o, i) => (
                <OpportunityCard key={o.id} opp={o} index={i} onClick={onSelect} />
              ))}
              {items.length === 0 ? <li className="lane-empty">Nothing here</li> : null}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

function OppDetail({ opp, onClose, onRefresh }) {
  const [events, evtLoad] = useLoad(() => getJson(`/opportunities/${opp.id}/events`), [opp.id]);
  const [tasks, taskLoad] = useLoad(() => getJson(`/opportunities/${opp.id}/tasks`), [opp.id]);
  const [newTask, setNewTask] = useState("");
  const [moving, setMoving] = useState(false);
  const [closingReason, setClosingReason] = useState("");

  async function addTask(e) {
    e.preventDefault();
    if (!newTask.trim()) return;
    await postJson(`/opportunities/${opp.id}/tasks`, { json: { title: newTask } });
    setNewTask("");
    taskLoad.reload();
  }

  async function move(toStatus) {
    setMoving(true);
    try {
      const body = { to_status: toStatus };
      if (toStatus === "closed") body.closed_reason = closingReason || "withdrawn";
      await postJson(`/opportunities/${opp.id}/status`, { json: body });
      onRefresh();
      onClose();
    } finally {
      setMoving(false);
    }
  }

  return (
    <div style={{ padding: 16 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <div>
          <div style={{ fontWeight: 700, fontSize: 16 }}>{opp.title}</div>
          {opp.company_domain && (
            <div style={{ fontSize: 13, color: "var(--text-muted)" }}>{opp.company_domain}</div>
          )}
          <div style={{ fontSize: 12, marginTop: 2, color: statusTone(opp.status) }}>
            {STATUS_LABEL[opp.status] ?? opp.status}
          </div>
        </div>
        <button className="btn btn-ghost" onClick={onClose}>Close</button>
      </div>

      <section style={{ marginBottom: 16 }}>
        <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>Move to</div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
          {STATUSES.filter((s) => s !== opp.status && s !== "closed").map((s) => (
            <button
              key={s}
              className="btn btn-secondary"
              style={{ fontSize: 12 }}
              disabled={moving}
              onClick={() => move(s)}
            >
              {STATUS_LABEL[s]}
            </button>
          ))}
          {opp.status !== "closed" && (
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              <select
                value={closingReason}
                onChange={(e) => setClosingReason(e.target.value)}
                style={{ fontSize: 12 }}
              >
                <option value="">Reason…</option>
                {["rejected","withdrawn","job_closed","skipped","no_response","offer_accepted","offer_declined"].map((r) => (
                  <option key={r} value={r}>{r.replace(/_/g, " ")}</option>
                ))}
              </select>
              <button
                className="btn btn-secondary"
                style={{ fontSize: 12 }}
                disabled={moving || !closingReason}
                onClick={() => move("closed")}
              >
                Close
              </button>
            </div>
          )}
        </div>
      </section>

      <section style={{ marginBottom: 16 }}>
        <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>Tasks</div>
        {taskLoad.loading ? <Skeleton rows={2} /> : (
          <>
            {(tasks?.tasks ?? []).map((t) => (
              <div key={t.id} style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 4 }}>
                <input
                  type="checkbox"
                  checked={t.status === "done"}
                  onChange={async () => {
                    await postJson(`/tasks/${t.id}`, {
                      json: { task_status: t.status === "done" ? "pending" : "done" },
                    });
                    taskLoad.reload();
                  }}
                />
                <span style={{ fontSize: 13, textDecoration: t.status === "done" ? "line-through" : "none" }}>
                  {t.title}
                </span>
              </div>
            ))}
            <form onSubmit={addTask} style={{ display: "flex", gap: 6, marginTop: 6 }}>
              <input
                className="input"
                style={{ flex: 1, fontSize: 13 }}
                placeholder="Add a task…"
                value={newTask}
                onChange={(e) => setNewTask(e.target.value)}
              />
              <button className="btn btn-secondary" type="submit" style={{ fontSize: 12 }}>Add</button>
            </form>
          </>
        )}
      </section>

      <section>
        <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>Timeline</div>
        {evtLoad.loading ? <Skeleton rows={3} /> : (
          (events?.events ?? []).length === 0
            ? <div style={{ fontSize: 13, color: "var(--text-muted)" }}>No events yet.</div>
            : (events?.events ?? []).map((ev) => (
                <div key={ev.id} style={{ fontSize: 12, marginBottom: 6, color: "var(--text-muted)" }}>
                  <span style={{ color: "inherit", marginRight: 6 }}>
                    {new Date(ev.occurred_at).toLocaleDateString()}
                  </span>
                  {ev.event_kind.replace("opportunity.", "")}
                  {ev.from_status && ev.to_status && (
                    <span> · {STATUS_LABEL[ev.from_status]} → {STATUS_LABEL[ev.to_status]}</span>
                  )}
                </div>
              ))
        )}
      </section>
    </div>
  );
}

export default function Opportunities() {
  const [opps, load] = useLoad(() => getJson("/opportunities"));
  const [view, setView] = useState("board"); // board | list
  const [selected, setSelected] = useState(null);

  function refresh() {
    load.reload();
    setSelected(null);
  }

  const list = opps?.opportunities ?? [];

  return (
    <div style={{ padding: "0 16px" }}>
      <PageHeader
        eyebrow="Job hunt"
        title="Opportunities"
        actions={
          <div className="segmented" role="tablist">
            {["board", "list"].map((id) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={view === id}
                className="segmented-item"
                onClick={() => setView(id)}
              >
                {view === id ? (
                  <motion.span
                    layoutId="opp-view"
                    className="segmented-pill"
                    transition={{ type: "spring", stiffness: 420, damping: 34 }}
                  />
                ) : null}
                <span className="segmented-label">{id === "board" ? "Board" : "List"}</span>
              </button>
            ))}
          </div>
        }
      >
        Every job you are pursuing, by stage. Open one to see its timeline, tasks and notes.
      </PageHeader>

      {load.loading ? (
        <Skeleton rows={4} />
      ) : selected ? (
        <OppDetail
          opp={selected}
          onClose={() => setSelected(null)}
          onRefresh={refresh}
        />
      ) : list.length === 0 ? (
        <Empty title="No opportunities yet">Save a job post from Job hunt or the extension to start tracking it.</Empty>
      ) : view === "board" ? (
        <PipelineBoard opps={list} onSelect={setSelected} />
      ) : (
        <ul className="opp-list">
          {list.map((o, i) => (
            <OpportunityCard key={o.id} opp={o} index={i} onClick={setSelected} />
          ))}
        </ul>
      )}
    </div>
  );
}
