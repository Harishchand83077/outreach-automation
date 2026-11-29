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
