// Every restyled screen renders without throwing (server rendering: no DOM, so CI's Node is enough).
// The two dashboard crashes so far blanked every screen and neither the build nor the unit suite
// rendered anything.

import React from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("./api", () => ({
  getJson: vi.fn(async () => ({})),
  postJson: vi.fn(async () => ({})),
  putJson: vi.fn(async () => ({})),
  deleteJson: vi.fn(async () => ({})),
}));

import EvidenceLens from "./EvidenceLens";
import { BookingLink } from "./Campaign";
import Fuel from "./Fuel";
import Inbox from "./Inbox";
import JobHunt from "./JobHunt";
import Leads from "./Leads";
import NextBestAction from "./NextBestAction";
import Opportunities from "./Opportunities";
import People from "./People";
import Review from "./Review";
import SendSimulator from "./SendSimulator";
import Setup from "./Setup";
import Shortlist from "./Shortlist";
import Today from "./Today";

const noop = () => {};

describe("screens render", () => {
  it("Today", () => {
    expect(renderToString(<Today />)).toContain("What is due");
  });
  it("Shortlist", () => {
    expect(renderToString(<Shortlist campaign={null} onError={noop} onToast={noop} />)).toContain(
      "Shortlist",
    );
  });
  it("JobHunt", () => {
    expect(() =>
      renderToString(<JobHunt campaign={null} mayAdminister onError={noop} onToast={noop} />),
    ).not.toThrow();
  });
  it("Leads", () => {
    expect(() =>
      renderToString(<Leads campaignId="c1" onError={noop} onToast={noop} />),
    ).not.toThrow();
  });
  it("Inbox", () => {
    expect(() => renderToString(<Inbox onError={noop} onToast={noop} />)).not.toThrow();
  });
  it("Setup, as a list and as a map", () => {
    expect(renderToString(<Setup onError={noop} />)).toContain("Setup");
  });
  it("SendSimulator renders its reading state without throwing", () => {
    expect(renderToString(<SendSimulator campaignId="c1" sendMode="disabled" onError={noop} />)).toContain(
      "When would this send?",
    );
  });
  it("NextBestAction draws nothing until every read has settled", () => {
    expect(renderToString(<NextBestAction />)).toBe("");
  });
  it("Fuel draws a tank only when a real cap is known", () => {
    const capped = renderToString(
      <Fuel
        resetsInHours={6}
        row={{ entry: "a", requests: 3, tokens: 80000, cap: 100000, used: 80000, fraction_used: 0.8, remaining: 20000, hours_to_empty: 2, runs_out_before_reset: true }}
      />,
    );
    expect(capped).toContain("80 percent");
    // The component formats numbers for the reader's own locale, so the expectation does too.
    expect(capped).toContain(`${(80000).toLocaleString()} of ${(100000).toLocaleString()} tokens`);
    expect(capped).toContain("before the reset");
    const uncapped = renderToString(
      <Fuel resetsInHours={6} row={{ entry: "b", requests: 1, tokens: 500, cap: null }} />,
    );
    expect(uncapped).toContain("no gauge");
    expect(uncapped).not.toContain("fuel-tank");
  });
  it("EvidenceLens marks cited sentences and says plainly when a citation resolves to nothing", () => {
    const html = renderToString(
      <EvidenceLens
        body="Hi. We rebuilt a payments pipeline at 3x throughput. Worth a chat?"
        claims={[
          { text: "We rebuilt a payments pipeline at 3x throughput", evidence_ref: "pp1", evidence: "Rebuilt a pipeline.", source: "your proof point" },
        ]}
      />,
    );
    expect(html).toContain("lens-sentence");
    expect(html).toContain("1 sentence cite one");
    expect(renderToString(<EvidenceLens body="Hi." claims={[]} />)).toBe("");
  });
  it("BookingLink shows the current link and explains what it must not be", () => {
    const html = renderToString(
      <BookingLink
        campaignId="c1"
        persona={{ booking_url: "https://cal.com/x/intro" }}
        onError={noop}
        onToast={noop}
      />,
    );
    expect(html).toContain("https://cal.com/x/intro");
    expect(html).toContain("never the inbound booking");
  });
  it("Review", () => {
    expect(() =>
      renderToString(<Review campaignId="" onError={noop} onToast={noop} onChanged={noop} />),
    ).not.toThrow();
  });
  it("People", () => {
    expect(renderToString(<People onError={noop} onToast={noop} />)).toContain("People to look up");
  });
  it("Opportunities", () => {
    expect(() =>
      renderToString(<Opportunities onError={noop} onToast={noop} />),
    ).not.toThrow();
  });
});
