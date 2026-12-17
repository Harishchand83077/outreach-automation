/**
 * Hunt mode's reading half (ADR-120): what a feed or search page shows, as hiring-post and
 * job-card records. A pure function of a `Document`, so it is tested against saved markup.
 *
 * **It reads and never acts.** No click, no field value, no event: scrolling is done by `hunt.ts`
 * with `window.scrollBy`, which is the only thing Hunt mode does to a page.
 *
 * The prefilter here is a courtesy that keeps feed noise off the wire. The server asks the same
 * question again and does not trust this one.
 */

export interface HuntItem {
  kind: "post" | "job";
  url: string;
  text: string;
  title: string;
  author_name: string;
  author_url: string;
  author_headline: string;
  company_name: string;
}

/** A post is sent whole only up to here. */
export const MAX_POST_CHARS = 2000;

const SEEKING_WORK =
  /open to work|#opentowork|looking for (a )?(new )?(job|role|opportunit|position)s?\b|i am (currently )?(looking|seeking)|i'm (currently )?(looking|seeking)|laid off|actively seeking/i;
const HIRING =
  /\bwe(?:'re| are) hiring\b|\bnow hiring\b|#hiring\b|\bhiring (?:for|a|an)\b|\bwe(?:'re| are) looking for\b|\bjoin our team\b|\bopen (?:position|role)s?\b|\bvacanc(?:y|ies)\b|\bsend (?:your |us your )?(?:cv|resume|résumé)\b|\bshare your (?:cv|resume)\b|\bis hiring\b|\bare hiring\b/i;

export function looksLikeHiring(text: string): boolean {
  return !SEEKING_WORK.test(text) && HIRING.test(text);
}

function clean(raw: string | null | undefined): string {
  return (raw ?? "").replace(/\s+/g, " ").trim();
}

function absolute(href: string | null | undefined, base: string): string {
  if (!href) return "";
  try {
    const url = new URL(href, base);
    url.hash = "";
    url.search = "";
    return url.toString();
  } catch {
    return "";
  }
}

const POST_BOX = '[data-urn*="urn:li:activity"], [data-urn*="urn:li:share"], .feed-shared-update-v2';
const POST_TEXT =
  ".update-components-text, .feed-shared-update-v2__description, .feed-shared-text, .break-words";
const ACTOR = ".update-components-actor, .feed-shared-actor";
const JOB_BOX = "[data-job-id], .job-card-container, .jobs-search-results__list-item";

function postFrom(box: Element, base: string): HuntItem | null {
  const text = clean((box.querySelector(POST_TEXT) ?? box).textContent).slice(0, MAX_POST_CHARS);
  if (!text || !looksLikeHiring(text)) return null;
  const urn = box.getAttribute("data-urn") ?? box.closest("[data-urn]")?.getAttribute("data-urn") ?? "";
  const permalink = /^urn:li:(activity|share|ugcPost):\d+$/.test(urn)
    ? `https://www.linkedin.com/feed/update/${urn}/`
    : absolute(box.querySelector('a[href*="/feed/update/"], a[href*="/posts/"]')?.getAttribute("href"), base);
  if (!permalink) return null;
  const actor = box.querySelector(ACTOR);
  const profile = actor?.querySelector('a[href*="/in/"], a[href*="/company/"]');
  return {
    kind: "post",
    url: permalink,
    text,
    title: "",
    author_name: clean(
      actor?.querySelector(".update-components-actor__title, .feed-shared-actor__title")?.textContent,
    ).slice(0, 300),
    author_url: absolute(profile?.getAttribute("href"), base),
    author_headline: clean(
      actor?.querySelector(".update-components-actor__description, .feed-shared-actor__description")
        ?.textContent,
    ).slice(0, 500),
    company_name: "",
  };
}

function jobFrom(box: Element, base: string): HuntItem | null {
  const id = box.getAttribute("data-job-id") ?? box.querySelector("[data-job-id]")?.getAttribute("data-job-id");
  const link = box.querySelector('a[href*="/jobs/view/"]');
  const url = id && /^\d+$/.test(id) ? `https://www.linkedin.com/jobs/view/${id}/` : absolute(link?.getAttribute("href"), base);
  const title = clean(
    box.querySelector(".job-card-list__title, .job-card-container__link, a[href*='/jobs/view/']")?.textContent,
  ).slice(0, 500);
  if (!url || !title) return null;
  return {
    kind: "job",
    url,
    text: "",
    title,
    author_name: "",
    author_url: "",
    author_headline: "",
    company_name: clean(
      box.querySelector(".job-card-container__primary-description, .artdeco-entity-lockup__subtitle")
        ?.textContent,
    ).slice(0, 300),
  };
}

/** A short stable hash (FNV-1a) so the same post gets the same id on every scan. */
function hash(text: string): string {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return (h >>> 0).toString(36);
}

/**
 * LinkedIn's current feed and search markup (checked on the live site 2026-12-17): each post is a
 * `role="listitem"` whose text starts with "Feed post", with obfuscated class names, no permalink
 * and no `data-urn`. What is stable is the structure: the poster's profile link, the visible text
 * and `mailto:` links. A post is identified by its poster's address plus a hash of its text, so a
 * rescan finds the same id and the server de-duplicates; the address points at the poster's page.
 */
function listItemPost(box: Element, base: string): HuntItem | null {
  const raw = (box as HTMLElement).innerText ?? box.textContent ?? "";
  if (!/^\s*Feed post\b/i.test(raw)) return null;
  const lines = raw.split("\n").map((l) => l.trim()).filter(Boolean);
  const text = lines.slice(1).join("\n").slice(0, MAX_POST_CHARS);
  if (!text || !looksLikeHiring(text)) return null;
  const profile = box.querySelector('a[href*="/in/"], a[href*="/company/"]');
  const profileUrl = absolute(profile?.getAttribute("href"), base);
  if (!profileUrl) return null;
  const name = clean((profile?.textContent ?? "").split("\n")[0]) || clean(lines[1]);
  const headline =
    lines.slice(2).find((l) => l.length > 12 && !/^(•|\d+(st|nd|rd|th\+?)|\d+\s?[a-z]{1,2}\b|follow)/i.test(l)) ?? "";
  return {
    kind: "post",
    url: `${profileUrl}#hiring-${hash(text)}`,
    text,
    title: "",
    author_name: name.replace(/\s*•.*$/, "").slice(0, 300),
    author_url: profileUrl,
    author_headline: clean(headline).slice(0, 500),
    company_name: "",
  };
}

/** Everything hiring-shaped currently in the document, one record per distinct address. */
export function readHunt(doc: Document, href: string): HuntItem[] {
  const found = new Map<string, HuntItem>();
  for (const box of Array.from(doc.querySelectorAll('[role="listitem"]'))) {
    const item = listItemPost(box, href);
    if (item && !found.has(item.url)) found.set(item.url, item);
  }
  for (const box of Array.from(doc.querySelectorAll(POST_BOX))) {
    const item = postFrom(box, href);
    if (item && !found.has(item.url)) found.set(item.url, item);
  }
  for (const box of Array.from(doc.querySelectorAll(JOB_BOX))) {
    const item = jobFrom(box, href);
    if (item && !found.has(item.url)) found.set(item.url, item);
  }
  return Array.from(found.values());
}

/** A human-paced pause in milliseconds: 1.2 s to 3.6 s, occasionally longer, as a reader would. */
export function pauseMs(random: () => number): number {
  const base = 1200 + random() * 2400;
  return random() < 0.12 ? base + 2500 + random() * 3000 : base;
}

/** How far to scroll this step, in pixels: most of a screen, never the same twice. */
export function stepPx(viewport: number, random: () => number): number {
  return Math.round(viewport * (0.55 + random() * 0.3));
}
