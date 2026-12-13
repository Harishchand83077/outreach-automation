// Earned autonomy (ADR-113): a campaign whose record is clean may offer to approve its own first
// emails. Only the owner can say yes, anyone with admin can take it back. Off until then.

import { getJson, postJson } from "./api";
import { useLoad } from "./ui";

export default function Autonomy({ mayOwn, mayAdminister, onError, onToast }) {
  const [d, { reload }] = useLoad(() => getJson("/autonomy"), []);
  if (!d || d.campaigns.length === 0) return null;
  const act = (path, msg) =>
    postJson(path)
      .then(() => { onToast?.(msg); reload(); })
      .catch((e) => onError?.(e));
  const shown = d.campaigns.filter((c) => c.state !== "none" || c.stats.approvals > 0);
  if (shown.length === 0) return null;
  return (
    <section>
      <div className="card">
        <h2 style={{ marginTop: 0 }}>Auto-approval</h2>
        {d.granted > 0 ? (
          <p data-testid="autonomy-banner">
            <strong>{d.granted} campaign(s) are approving their own first emails.</strong>{" "}
            {mayAdminister ? (
              <button className="btn" onClick={() => act("/autonomy/revoke-all", "All auto-approval switched off.")}>
                Revoke all
              </button>
            ) : null}
          </p>
        ) : null}
        <p style={{ color: "var(--text-muted)" }}>{d.note}</p>
        {shown.map((c) => (
          <div key={c.campaign_id} className="card" style={{ marginBottom: 8 }}>
            <strong>{c.campaign}</strong>{" "}
            <span className="badge">{c.state === "none" ? "not yet" : c.state}</span>
            <div className="hint">
              {c.stats.approvals} approved
              {c.stats.median_edit !== null && c.stats.median_edit !== undefined
                ? `, median edit ${Math.round(c.stats.median_edit * 100)}%`
                : ""}
            </div>
            {c.reasons.map((r) => <div key={r} className="hint">{r}</div>)}
            {c.revoked_reason ? <div className="hint">Switched off: {c.revoked_reason}</div> : null}
            {c.state === "granted" && mayAdminister ? (
              <button className="btn" onClick={() => act(`/autonomy/${c.campaign_id}/revoke`, "Switched off.")}>
                Switch off
              </button>
            ) : null}
            {c.state !== "granted" && c.eligible && mayOwn ? (
              <button
                className="btn"
                data-variant="primary"
                onClick={() => act(`/autonomy/${c.campaign_id}/grant`, "Auto-approval is on for this campaign.")}
              >
                Turn on for this campaign
              </button>
            ) : null}
          </div>
        ))}
      </div>
    </section>
  );
}
