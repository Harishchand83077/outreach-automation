// What the system is doing to itself, and the two controls an operator actually needs.
//
// `/admin/alerts`, `/admin/dead-jobs`, `/admin/jobs/{id}/requeue`, `/admin/worker` and
// `/admin/usage` existed for three phases with no screen, and the cost of that is recorded in
// this repository: **three dead reply-drafting jobs were recovered by hand with SQL against
// production** after a deploy, because the only way to see them was a query and the only way to
// retry one was an UPDATE. A dead job nobody can requeue from a screen is a dead job somebody
// eventually fixes with psql.
//
// Two things on this screen are deliberately not here:
//
//   * **No way to raise the send mode.** That is owner-only and lives in Settings (ADR-010),
//     because a guard that answers differently depending on which screen you are on is a guard
//     nobody can reason about.
//   * **No "resume everything" button.** ADR-034's automatic pause may only ever restrict;
//     resuming is a person's decision, taken per mailbox, where they can see why it stopped.

import { useCallback, useEffect, useState } from "react";

import { getJson, postJson } from "./api";
import Fuel from "./Fuel";
import { useLoad } from "./useLoad";
import { Empty, Icons, PageHeader, SkeletonList } from "./ui";

function Loading({ failed, data, what }) {
  if (failed) return <p className="muted">Could not load {what}.</p>;
  if (!data) return <SkeletonList count={2} rows={2} />;
  return null;
}

export default function Operations({ onError, onToast }) {
  const worker = useLoad("/admin/worker", onError);
  const alerts = useLoad("/admin/alerts", onError);
  // What the system closed because its cause cleared (ADR-098): a history, not a to-do list.
  const closed = useLoad("/admin/alerts?resolved=true&limit=50", onError);
  const dead = useLoad("/admin/dead-jobs", onError);
  const lessons = useLoad("/admin/lessons", onError);
  const [busy, setBusy] = useState(false);
  const usage = useLoad("/admin/usage", onError);

  const unacked = (alerts.data?.alerts || []).filter((row) => !row.acked_at);

  // **Grouped by kind, because one problem was being shown as fifty.** Found by opening the
  // deployed screen: a single expired Gmail connection had raised `mailbox_grant_expiring`
  // every hour for two days, and the list rendered all fifty rows. The cool-down is working
  // exactly as designed -- one per hour, per mailbox, since the mailbox id is part of the kind
  // -- so the fault is entirely in the screen, which turned a thing to fix into a wall to
  // scroll. A count and the first and latest times say the same thing in one row.
  const grouped = Object.values(
    unacked.reduce((into, row) => {
      const group = (into[row.kind] ||= { kind: row.kind, rows: [] });
      group.rows.push(row);
      return into;
    }, {}),
  )
    .map((group) => {
      const byTime = [...group.rows].sort(
        (a, b) => new Date(a.created_at) - new Date(b.created_at),
      );
      return {
        ...group,
        count: byTime.length,
        first: byTime[0],
        latest: byTime[byTime.length - 1],
      };
    })
    .sort(
      (a, b) => new Date(b.latest.created_at) - new Date(a.latest.created_at),
    );

  return (
    <>
      <PageHeader icon={Icons.pulse} eyebrow="Controls" title={<>Operations</>}>
        Whether the worker is alive, what it has complained about, and what it
        gave up on. Point an external monitor at <code>/ready</code> rather than
        at this screen — <code>/health</code> answers from the API&apos;s own
        memory and cannot see another process.
      </PageHeader>

      <section className="card">
        <h2>Worker</h2>
        <Loading {...worker} what="the worker status" />
        {worker.data ? (
          <>
            <p>
              <span className="badge">
                {worker.data.running ? "running" : "not running"}
              </span>{" "}
              {worker.data.worker_id ? (
                <code>{worker.data.worker_id}</code>
              ) : null}
            </p>
            <p className="hint">
              {worker.data.detail ||
                `Last heartbeat ${worker.data.seen_seconds_ago}s ago, started ${new Date(
                  worker.data.started_at,
                ).toLocaleString()}.`}
            </p>
            {worker.data.running ? null : (
              <p className="muted">
                Nothing is being researched, drafted or sent while this is
                false, and from outside the symptom is simply that leads stop
                moving.
              </p>
            )}
          </>
        ) : null}
      </section>

      <section className="card">
        <h2>
          Alerts{" "}
          {unacked.length ? (
            <span className="badge">{unacked.length} new</span>
          ) : null}
        </h2>
        <p className="hint">
          One hour&apos;s cool-down per kind, and acknowledging re-arms it. A
          mailbox id is part of the kind, so the first mailbox paused does not
          silence every other one. An alert closes by itself when its cause
          clears (a renewed Gmail connection, a worker task cycling again), and
          then moves to the history below.
        </p>
        <Loading {...alerts} what="the alerts" />
        {alerts.data ? (
          grouped.length === 0 ? (
            <Empty icon={Icons.inbox} title="Nothing has raised an alert">
              Which is the expected state. The table is the record and the
              webhook is only the nudge, so an alert is never lost because a
              push failed.
            </Empty>
          ) : (
            <ul className="list">
              {grouped.map((group) => (
                <li key={group.kind} className="list-row">
                  <div>
                    <strong>{group.kind}</strong>{" "}
                    <span className="badge">{group.latest.severity}</span>
                    <span className="badge">{group.latest.scope}</span>
                    {group.count > 1 ? (
                      <span className="badge">{group.count} times</span>
                    ) : null}
                    <div>{group.latest.message}</div>
                    <p className="hint">
                      {group.count > 1
                        ? `First ${new Date(group.first.created_at).toLocaleString()}, latest ${new Date(
                            group.latest.created_at,
                          ).toLocaleString()}`
                        : new Date(group.latest.created_at).toLocaleString()}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="btn"
                    onClick={() =>
                      // Every row in the group, because acknowledging the newest and leaving
                      // forty-nine identical ones behind is the problem rather than the fix.
                      Promise.all(
                        group.rows.map((row) =>
                          postJson(`/admin/alerts/${row.id}/ack`, { json: {} }),
                        ),
                      )
                        .then(() => {
                          onToast(
                            "Acknowledged, and that kind can alert again.",
                          );
                          alerts.reload();
                        })
                        .catch(onError)
                    }
                  >
                    {group.count > 1
                      ? `Acknowledge all ${group.count}`
                      : "Acknowledge"}
                  </button>
                </li>
              ))}
            </ul>
          )
        ) : null}
      </section>

      {closed.data?.alerts?.length ? (
        <section className="card">
          <h2>Closed by themselves</h2>
          <p className="hint">
            These cleared on their own. They are kept as a record, not a task.
          </p>
          <ul className="list">
            {/* One row per kind, with how many times it was raised: the same condition raised
                ten times over a month is one story, not ten rows. */}
            {Object.values(
              closed.data.alerts.reduce((groups, row) => {
                const group = groups[row.kind] ?? { latest: row, count: 0 };
                group.count += 1;
                if (row.resolved_at > group.latest.resolved_at) group.latest = row;
                groups[row.kind] = group;
                return groups;
              }, {}),
            ).map(({ latest, count }) => (
              <li key={latest.kind} className="list-row">
                <div>
                  <strong>{latest.kind}</strong>{" "}
                  <span className="badge">{latest.severity}</span>
                  {count > 1 ? <span className="badge">{count} times</span> : null}
                  <div>{latest.message}</div>
                  <p className="hint">
                    {latest.resolved_reason} Closed{" "}
                    {new Date(latest.resolved_at).toLocaleString()}.
                  </p>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="card">
        <h2>What reviewers keep changing</h2>
        <p className="hint">{lessons.data?.note || ""}</p>
        <Loading {...lessons} what="the lessons" />
        {lessons.data ? (
          lessons.data.proposed.length === 0 ? (
            <Empty icon={Icons.sparkle} title="Nothing to decide">
              A pattern has to appear on at least three separate drafts before
              it is proposed. Once is a Tuesday.
            </Empty>
          ) : (
            <ul className="list">
              {lessons.data.proposed.map((row) => (
                <li key={row.id} className="list-row">
                  <div>
                    <strong>{row.detail}</strong>{" "}
                    <span className="pill" data-tone="brand">
                      {row.occurrences} drafts
                    </span>
                    {/* The line it would add to the prompt, shown before it is approved rather
                        than after: approving a summary of a change is not the same as
                        approving the instruction the change becomes. */}
                    <p className="hint">Would add: “{row.instruction}”</p>
                  </div>
                  <div className="btn-row">
                    <button
                      type="button"
                      className="btn"
                      data-variant="brand"
                      disabled={busy}
                      onClick={() => {
                        setBusy(true);
                        postJson(`/admin/lessons/${row.id}`, {
                          json: { approve: true },
                        })
                          .then((body) => {
                            onToast(body.note, "success");
                            lessons.reload();
                          })
                          .catch(onError)
                          .finally(() => setBusy(false));
                      }}
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      className="btn"
                      disabled={busy}
                      onClick={() => {
                        setBusy(true);
                        postJson(`/admin/lessons/${row.id}`, {
                          json: { approve: false },
                        })
                          .then((body) => {
                            onToast(body.note);
                            lessons.reload();
                          })
                          .catch(onError)
                          .finally(() => setBusy(false));
                      }}
                    >
                      Dismiss
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )
        ) : null}
        <div className="btn-row">
          <button
            type="button"
            className="btn"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              postJson("/admin/lessons/recompute")
                .then((body) => {
                  onToast(body.note);
                  lessons.reload();
                })
                .catch(onError)
                .finally(() => setBusy(false));
            }}
          >
            Look again at recent edits
          </button>
        </div>
        {lessons.data?.approved?.length ? (
          <p className="hint" style={{ marginTop: 12 }}>
            <strong>{lessons.data.approved.length} in use.</strong> These are
            advice about how to write; every draft still has to resolve every
            claim it makes to evidence.
          </p>
        ) : null}

        <h2 style={{ marginTop: 28 }}>Dead jobs</h2>
        <p className="hint">
          A job that used up its attempts. Requeueing resets them, because those
          retries were spent on a different version of the code — which is the
          usual reason a job here is worth another go.
        </p>
        <Loading {...dead} what="the dead jobs" />
        {dead.data ? (
          dead.data.jobs.length === 0 ? (
            <Empty icon={Icons.inbox} title="No dead jobs">
              Nothing has given up.
            </Empty>
          ) : (
            <ul className="list">
              {dead.data.jobs.map((job) => (
                <li key={job.id} className="list-row">
                  <div>
                    <strong>{job.kind}</strong>{" "}
                    <span className="badge">{job.attempts} attempts</span>
                    <p className="hint">
                      {job.last_error || "No error recorded."}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="btn"
                    onClick={() =>
                      postJson(`/admin/jobs/${job.id}/requeue`, { json: {} })
                        .then(() => {
                          onToast("Requeued with its attempts reset.");
                          dead.reload();
                        })
                        .catch(onError)
                    }
                  >
                    Requeue
                  </button>
                </li>
              ))}
            </ul>
          )
        ) : null}
      </section>

      <section className="card">
        <h2>Model usage today</h2>
        <p className="hint">
          Per entry in the chain. The free tiers are the real ceiling on this
          system, which is why a search or a draft falling back to the next
          entry is normal rather than a fault.
        </p>
        <Loading {...usage} what="the model usage" />
        {usage.data ? (
          usage.data.today.length === 0 ? (
            <Empty icon={Icons.inbox} title="No model calls today">
              Research and drafting have not run yet today.
            </Empty>
          ) : (
            <ul className="list">
              {usage.data.today.map((row) => (
                <li key={row.entry} className="list-row">
                  <div>
                    <strong>{row.entry}</strong>
                    <Fuel row={row} resetsInHours={usage.data.resets_in_hours} />
                  </div>
                </li>
              ))}
            </ul>
          )
        ) : null}
      </section>
    </>
  );
}
