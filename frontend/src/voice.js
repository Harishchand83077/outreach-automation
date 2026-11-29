// Free, in-browser voice for the Interview Room (ADR-103).
//
// Speech recognition and speech synthesis are the browser's own (Chrome and Edge; Safari in part).
// **No key, no provider account, no spend** -- and the interviewer's wording, the plan and the
// scoring are all still the server's, so this changes how you talk to the mock and nothing about
// what is scored. What it cannot do: Chrome's recogniser sends your audio to the browser vendor's
// speech service (named in PRIVACY.md), and it is slower and less natural than a speech-to-speech
// model. A paid realtime provider is the later upgrade; this is the free path.

export function recognitionCtor() {
  if (typeof window === "undefined") return null;
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

export function voiceSupport() {
  return {
    listen: Boolean(recognitionCtor()),
    speak: typeof window !== "undefined" && "speechSynthesis" in window,
  };
}

/** Join recognition results into `{ text, final }`. Pure, so it is tested without a browser. */
export function collect(results) {
  let text = "";
  let final = true;
  for (let i = 0; i < results.length; i += 1) {
    const result = results[i];
    text += `${result[0]?.transcript ?? ""} `;
    if (!result.isFinal) final = false;
  }
  return { text: text.replace(/\s+/g, " ").trim(), final };
}

/**
 * One dictation turn. `start()` begins listening; `onDone(text, timing)` fires once with the final
 * words and `{ startMs, endMs }` (offsets from `origin`, a `Date.now()` value). Stopping early still
 * delivers what was heard.
 */
export function createListener({ lang = "en-IN", origin = Date.now(), onInterim, onDone, onError }) {
  const Ctor = recognitionCtor();
  if (!Ctor) return null;
  const rec = new Ctor();
  rec.lang = lang;
  rec.continuous = true;
  rec.interimResults = true;
  let heard = "";
  let startedAt = null;
  let delivered = false;

  const deliver = () => {
    if (delivered) return;
    delivered = true;
    const endedAt = Date.now();
    onDone?.(heard, {
      startMs: Math.max(0, (startedAt ?? endedAt) - origin),
      endMs: Math.max(0, endedAt - origin),
    });
  };

  rec.onresult = (event) => {
    if (startedAt === null) startedAt = Date.now();
    const { text } = collect(event.results);
    heard = text;
    onInterim?.(text);
  };
  rec.onerror = (event) => {
    onError?.(event.error);
  };
  rec.onend = deliver;
  return {
    start: () => rec.start(),
    stop: () => rec.stop(),
  };
}

export function speak(text, { onEnd, lang = "en-IN" } = {}) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    onEnd?.();
    return;
  }
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = lang;
  utterance.rate = 1.02;
  utterance.onend = () => onEnd?.();
  utterance.onerror = () => onEnd?.();
  window.speechSynthesis.speak(utterance);
}

export function stopSpeaking() {
  if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
}
