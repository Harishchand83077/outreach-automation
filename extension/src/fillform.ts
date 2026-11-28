/**
 * Writing the person's own approved answers into a form, on a press (ADR-087 amends ADR-039).
 *
 * The owner asked for the extension to fill. This is that, held to the narrowest version of it:
 *
 * - **Only on a press**, and only the answers the panel hands over. The panel shows each answer
 *   first and the person can edit it; what is filled is what they saw.
 * - **Only plain text controls** (text, email, tel, url, number, search, a textarea) and a
 *   `<select>` whose option text matches the answer exactly. Never a password, a file, a checkbox,
 *   a radio, a date or a hidden field: consent boxes and uploads are the person's to touch.
 * - **Never over something already there.** A control that holds text is skipped, so what the
 *   person typed is never replaced. Emptiness is checked locally and nothing read here leaves
 *   the page.
 * - **Never submits, never clicks.** There is no `submit`, `click` or `FormData` in this file, and
 *   `tests/safety.test.ts` asserts it. The person presses their own Submit.
 * - **Sensitive questions are refused by name** (passwords, card and government numbers) even if
 *   somebody put an answer in the bank for them.
 *
 * It writes with the element's own native setter and then fires `input` and `change`, because a
 * framework-rendered form (React, Vue) ignores a bare assignment and would show an empty box
 * while believing it is empty.
 */

import { mapperFor } from "./mappers/index";
import { CONTROL_SELECTOR, questionFor } from "./scan";

export interface FillItem {
  key: string;
  answer: string;
}

export interface FillReport {
  filled: string[];
  skipped: Array<{ key: string; reason: string }>;
}

const TEXT_TYPES = new Set(["", "text", "email", "tel", "url", "number", "search"]);
const SENSITIVE = /password|passcode|\bssn\b|aadhaar|aadhar|\bpan\b|card number|cvv|\botp\b/i;

function setNative(control: HTMLInputElement | HTMLTextAreaElement, text: string): void {
  const proto = control instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
  const setter = Object.getOwnPropertyDescriptor(proto.prototype, "value")?.set;
  if (setter) setter.call(control, text);
  else control.value = text;
  control.dispatchEvent(new Event("input", { bubbles: true }));
  control.dispatchEvent(new Event("change", { bubbles: true }));
}

function fillOne(control: Element, answer: string): string | null {
  if (control instanceof HTMLSelectElement) {
    const wanted = answer.trim().toLowerCase();
    const option = Array.from(control.options).find(
      (one) => one.text.trim().toLowerCase() === wanted && one.value !== "",
    );
    if (!option) return "no option matches the answer exactly";
    if (control.value !== "" && control.selectedIndex > 0) return "already has a choice";
    control.value = option.value;
    control.dispatchEvent(new Event("change", { bubbles: true }));
    return null;
  }
  if (control instanceof HTMLTextAreaElement || control instanceof HTMLInputElement) {
    const type = control instanceof HTMLInputElement ? (control.type || "").toLowerCase() : "";
    if (control instanceof HTMLInputElement && !TEXT_TYPES.has(type)) {
      return `a ${type} field is left to you`;
    }
    if (control.disabled || control.readOnly) return "the field is locked";
    if (control.value.trim() !== "") return "already has text";
    setNative(control, answer);
    return null;
  }
  return "not a field I can fill";
}

export function fillForm(doc: Document, href: string, items: FillItem[]): FillReport {
  const mapper = mapperFor(doc, href);
  const scope: ParentNode = mapper.root(doc) ?? doc;
  const controls = Array.from(scope.querySelectorAll(CONTROL_SELECTOR));
  const report: FillReport = { filled: [], skipped: [] };

  for (const item of items) {
    const answer = item.answer.trim();
    if (!answer) continue;
    if (SENSITIVE.test(item.key)) {
      report.skipped.push({ key: item.key, reason: "a sensitive question is never filled" });
      continue;
    }
    const matches = controls.filter((control) => questionFor(control) === item.key);
    if (matches.length === 0) {
      report.skipped.push({ key: item.key, reason: "the field is no longer on the page" });
      continue;
    }
    // One question can own several controls (a radio group). Fill only the first plain one.
    const target = matches[0];
    if (!target) continue;
    const reason = fillOne(target, answer);
    if (reason === null) report.filled.push(item.key);
    else report.skipped.push({ key: item.key, reason });
  }
  return report;
}
