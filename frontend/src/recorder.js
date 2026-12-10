// Record one spoken answer in the browser and stop by itself after a pause (ADR-110).
//
// Works in every browser that has MediaRecorder, not only Chrome. The audio is posted to our API,
// which transcribes it with a free Whisper endpoint and drops it; only the words are kept.

export function recorderSupport() {
  return (
    typeof navigator !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    typeof window !== "undefined" &&
    typeof window.MediaRecorder !== "undefined"
  );
}

/** Whether the level (0..1) counts as speech. Pure, so it is testable. */
export function isSpeech(level, threshold = 0.04) {
  return level >= threshold;
}

/** True once speech was heard and then `quietMs` of silence followed. Pure. */
export function shouldStop({ heardSpeech, lastSpeechAt, now, quietMs = 1400, maxMs, startedAt }) {
  if (maxMs && now - startedAt >= maxMs) return true;
  return heardSpeech && now - lastSpeechAt >= quietMs;
}

/**
 * Start recording. Returns `{ stop }`. `onDone(blob, { startMs, endMs })` fires once; nothing fires
 * when no speech was heard before `stop`. Offsets are from `origin` (a `Date.now()` value).
 */
export async function startRecording({ origin = Date.now(), onDone, onError, maxMs = 170000 }) {
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (e) {
    onError?.(e?.name === "NotAllowedError" ? "not-allowed" : "no-microphone");
    return null;
  }
  const chunks = [];
  const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find((m) =>
    window.MediaRecorder.isTypeSupported?.(m),
  );
  const rec = new window.MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  const startedAt = Date.now();
  let heardSpeech = false;
  let lastSpeechAt = startedAt;
  let timer = null;
  let ctx = null;

  const cleanup = () => {
    clearInterval(timer);
    stream.getTracks().forEach((t) => t.stop());
    ctx?.close?.().catch?.(() => {});
  };

  rec.ondataavailable = (e) => e.data?.size && chunks.push(e.data);
  rec.onstop = () => {
    const endedAt = Date.now();
    cleanup();
    if (!heardSpeech) {
      onError?.("no-speech");
      return;
    }
    onDone?.(new Blob(chunks, { type: rec.mimeType || "audio/webm" }), {
      startMs: Math.max(0, startedAt - origin),
      endMs: Math.max(0, endedAt - origin),
    });
  };

  try {
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const data = new Uint8Array(analyser.fftSize);
    timer = setInterval(() => {
      analyser.getByteTimeDomainData(data);
      let peak = 0;
      for (const v of data) peak = Math.max(peak, Math.abs(v - 128) / 128);
      const now = Date.now();
      if (isSpeech(peak)) {
        heardSpeech = true;
        lastSpeechAt = now;
      }
      if (shouldStop({ heardSpeech, lastSpeechAt, now, maxMs, startedAt }) && rec.state !== "inactive") {
        rec.stop();
      }
    }, 120);
  } catch {
    // No level meter: the person presses Done speaking.
    heardSpeech = true;
  }
  rec.start();
  return {
    stop: () => {
      if (rec.state !== "inactive") rec.stop();
    },
  };
}
