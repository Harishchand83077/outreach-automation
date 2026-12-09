// What the Interview Room knows (ADR-105): cited passages about roles and companies.
//
// This is the part a general chat model does not have. Every passage is something you read and
// saved with the address it came from; there is no crawler behind this form. Long text is cut into
// passages, emails and phone numbers are removed, and LinkedIn addresses are refused. Only the
// workspace owner can change it; everyone can see what is held.

import { useState } from "react";

import { deleteJson, getJson, postJson } from "./api";
import { Field, TextArea, useLoad } from "./ui";

const KIND_LABELS = {
  question: "A question candidates report",
  process: "How the loop runs",
  role_expectation: "What the role is judged on",
  company_insight: "About the company",
  review: "A candidate's account",
  answer_pattern: "How strong answers are built",
};

const words = (value) => String(value ?? "").replace(/_/g, " ");

export function coverageLine(byRole) {
  return Object.entries(byRole ?? {}).map(([family, kinds]) => ({
    family,
    total: Object.values(kinds).reduce((sum, n) => sum + n, 0),
    kinds,
  }));
}

export default function InterviewKnowledge({ isOwner, onToast }) {
  const [data, load] = useLoad(() => getJson("/interview-knowledge/coverage"));
  const [form, setForm] = useState({
    kind: "question",
    role_family: "",
    company_domain: "",
    source_url: "",
    text: "",
  });
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [batch, setBatch] = useState("");
  const [confirming, setConfirming] = useState(null);

  const set = (key) => (event) => setForm((f) => ({ ...f, [key]: event.target.value }));
  const families = data?.role_families ?? [];
  const family = form.role_family || families[0] || "";

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const out = await postJson("/interview-knowledge", {
        json: {
          items: [
            {
              kind: form.kind,
              role_family: family,
              text: form.text,
              source_url: form.source_url,
              company_domain: form.company_domain || null,
            },
          ],
        },
      });
      setResult(out);
      if (out.added) {
        onToast?.(`Saved ${out.added} passage${out.added === 1 ? "" : "s"}.`);
        setForm((f) => ({ ...f, text: "" }));
        load.reload();
      }
    } catch (e) {
      setError(e?.message || "That could not be saved.");
    } finally {
      setBusy(false);
    }
  }

  async function removeCompany(domain) {
    if (confirming !== domain) {
      setConfirming(domain);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const out = await deleteJson(`/interview-knowledge?company_domain=${encodeURIComponent(domain)}`);
      onToast?.(`Removed ${out?.removed ?? 0} passages for ${domain}.`);
      load.reload();
    } catch (e) {
      setError(e?.message || "That could not be removed.");
    } finally {
      setConfirming(null);
      setBusy(false);
    }
  }

  async function importBatch(event) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const out = await postJson("/interview-knowledge", { json: JSON.parse(batch) });
      setResult(out);
      onToast?.(`Saved ${out.added} passage${out.added === 1 ? "" : "s"}.`);
      setBatch("");
      load.reload();
    } catch (e) {
      setError(e instanceof SyntaxError ? "That is not valid JSON." : e?.message || "Not saved.");
    } finally {
      setBusy(false);
    }
  }

  const rows = coverageLine(data?.by_role);
  return (
    <section className="card" style={{ marginBottom: 18 }}>
      <h3>What the Interview Room knows</h3>
      <p className="muted">
        {data?.total
          ? `${data.total} cited passages. Each is used in a prep pack only for the company and role it belongs to.`
          : "Nothing saved yet. Passages you save here shape prep packs and the questions you are asked."}
      </p>
      {rows.length ? (
        <ul>
          {rows.map((row) => (
            <li key={row.family}>
              <strong>{words(row.family)}</strong>: {row.total} (
              {Object.entries(row.kinds)
                .map(([kind, n]) => `${n} ${words(kind)}`)
                .join(", ")}
              )
            </li>
          ))}
        </ul>
      ) : null}
      {data?.companies?.length ? (
        <ul className="muted">
          {data.companies.map((c) => (
            <li key={c.domain}>
              {c.domain} ({c.passages})
              {isOwner ? (
                <button
                  type="button"
                  className="btn"
                  style={{ marginLeft: 8 }}
                  disabled={busy}
                  onClick={() => removeCompany(c.domain)}
                >
                  {confirming === c.domain ? "Click again to remove all" : "Remove"}
                </button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
      {isOwner ? (
        <form onSubmit={save}>
          <div className="field">
            <label htmlFor="kb-kind">Kind</label>
            <select id="kb-kind" value={form.kind} onChange={set("kind")}>
              {Object.entries(KIND_LABELS).map(([value, text]) => (
                <option key={value} value={value}>
                  {text}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="kb-family">Role family</label>
            <select id="kb-family" value={family} onChange={set("role_family")}>
              {families.map((value) => (
                <option key={value} value={value}>
                  {words(value)}
                </option>
              ))}
            </select>
          </div>
          <Field
            label="Company domain"
            value={form.company_domain}
            onChange={set("company_domain")}
            hint="Leave empty for knowledge about the role in general."
          />
          <Field
            label="Where you read it"
            value={form.source_url}
            onChange={set("source_url")}
            hint="The full web address. Required: nothing is saved without it."
            required
          />
          <TextArea
            label="The text"
            value={form.text}
            onChange={set("text")}
            rows={5}
            hint="Paste what you read. Long text is split into passages."
          />
          {error ? <p className="error">{error}</p> : null}
          {result?.refused?.length ? (
            <ul className="error">
              {result.refused.map((r) => (
                <li key={r.text}>{r.reason}</li>
              ))}
            </ul>
          ) : null}
          <button type="submit" disabled={busy || !family || !form.text.trim() || !form.source_url}>
            Save to the knowledge base
          </button>
        </form>
      ) : (
        <p className="muted">Only the workspace owner can add to this.</p>
      )}
      {isOwner ? (
        <form onSubmit={importBatch} style={{ marginTop: 14 }}>
          <TextArea
            label="Import a batch"
            value={batch}
            onChange={(e) => setBatch(e.target.value)}
            rows={4}
            hint='JSON like {"items": [{"kind", "role_family", "text", "source_url"}]}, up to 100. Each item is checked on its own.'
          />
          <button type="submit" disabled={busy || !batch.trim()}>
            Import batch
          </button>
        </form>
      ) : null}
    </section>
  );
}
