// What this role pays (ADR-122): a band from postings you saved and benchmarks you paste.
//
// Nothing is estimated and nothing is converted. Every number comes from a range somebody wrote
// down, and the evidence is listed under the band so it can be checked. Free to run: no model, no
// network, nothing stored.

import { useState } from "react";

import { postJson } from "./api";

const lakh = (n) => (n == null ? "-" : `${(n / 100000).toFixed(1)} L`);
const show = (n, cur) => (cur === "INR" ? lakh(n) : Math.round(n).toLocaleString());

/** "12-18 https://source" per line, in lakhs a year. Lines without a source are ignored by the API. */
function parseBenchmarks(text) {
  return text
    .split("\n")
    .map((line) => line.trim().match(/^(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s+(\S.*)$/))
    .filter(Boolean)
    .map((m) => ({ low: Number(m[1]) * 100000, high: Number(m[2]) * 100000, source: m[3] }));
}

export default function PayCheck({ title, domain }) {
  const [years, setYears] = useState("");
  const [city, setCity] = useState("");
  const [offer, setOffer] = useState("");
  const [stage, setStage] = useState("");
  const [bench, setBench] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      setResult(
        await postJson("/compensation/estimate", {
          json: {
            role_title: title,
            years: years ? Number(years) : null,
            city: city || null,
            offer: offer ? Number(offer) * 100000 : null,
            company_stage: stage || null,
            funding_note: domain ? `Company: ${domain}` : null,
            benchmarks: parseBenchmarks(bench),
          },
        }),
      );
    } catch (e) {
      setError(String(e.message ?? e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="paycheck" style={{ marginBottom: 16 }}>
      <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>What should this pay?</div>
      <form onSubmit={run} className="paycheck-form">
        <input placeholder="Your years of experience" value={years} onChange={(e) => setYears(e.target.value)} inputMode="decimal" />
        <input placeholder="City" value={city} onChange={(e) => setCity(e.target.value)} />
        <input placeholder="Offer, lakhs a year (optional)" value={offer} onChange={(e) => setOffer(e.target.value)} inputMode="decimal" />
        <input placeholder="Company stage (seed, series B...)" value={stage} onChange={(e) => setStage(e.target.value)} />
        <textarea
          rows={3}
          placeholder={"Benchmarks you found, one per line: 12-18 https://source-page\n(lakhs a year, then where you read it)"}
          value={bench}
          onChange={(e) => setBench(e.target.value)}
        />
        <button className="btn btn-secondary" type="submit" disabled={busy}>
          {busy ? "Reading..." : "Check the market"}
        </button>
      </form>
      {error ? <p className="error">{error}</p> : null}
      {result ? (
        <div className="paycheck-result">
          {result.floor != null ? (
            <p>
              <strong>
                {show(result.floor, result.currency)} to {show(result.stretch, result.currency)}
              </strong>{" "}
              a year, middle {show(result.mid, result.currency)}, from {result.count} ranges
              ({result.confidence} confidence).
              {result.offer_position ? ` Your offer is ${result.offer_position} that band.` : ""}
            </p>
          ) : null}
          {result.missing.map((m) => (
            <p key={m} className="muted">{m}</p>
          ))}
          {result.notes.map((n) => (
            <p key={n} className="muted">{n}</p>
          ))}
          {result.evidence.length ? (
            <details>
              <summary>The {result.evidence.length} ranges this is built from</summary>
              <ul>
                {result.evidence.map((e, i) => (
                  <li key={i}>
                    {show(e.low, result.currency)} - {show(e.high, result.currency)} ({e.kind}){" "}
                    <span className="muted">{e.note} {e.source}</span>
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
          <p className="muted">{result.how}</p>
        </div>
      ) : null}
    </section>
  );
}
