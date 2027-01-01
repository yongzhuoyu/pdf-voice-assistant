// The only file that knows the backend's URLs and message formats.

const BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";

const UNREACHABLE =
  "Can’t reach the server. Make sure the backend is running on port 8000.";
const CUT_SHORT = "The connection was lost before the answer finished. Please ask again.";

// --- Library ---

/** Is the backend reachable? Returns boolean, never throws. */
export async function checkHealth() {
  try {
    const res = await fetch(`${BASE}/health`);
    if (!res.ok) return false;
    const data = await res.json();
    return data.status === "ok";
  } catch {
    return false;
  }
}

/** All books: { id, title, status, n_chapters, n_pages, questions }. [] on failure. */
export async function listDocuments() {
  try {
    const res = await fetch(`${BASE}/documents`);
    if (!res.ok) return [];
    return await res.json();
  } catch {
    return [];
  }
}

/** Have the server load a book's index now, so the first question is quick. Never throws. */
export async function prepareDocument(docId) {
  try {
    await fetch(`${BASE}/document?doc_id=${encodeURIComponent(docId)}`);
  } catch {
    // Only a head start: the first question loads the index anyway.
  }
}

/** One document's status/progress record. */
export async function getDocumentStatus(docId) {
  const res = await fetch(`${BASE}/documents/${encodeURIComponent(docId)}`);
  if (!res.ok) throw new Error("status check failed");
  return res.json();
}

/** Upload a PDF; returns { id, status, duplicate? }. Indexing runs in the background. */
export async function uploadDocument(file) {
  const form = new FormData();
  form.append("file", file, file.name);
  const res = await send(`${BASE}/documents`, { method: "POST", body: form });
  return res.json();
}

/** Remove a book from the library. */
export async function deleteDocument(docId) {
  const res = await send(`${BASE}/documents/${encodeURIComponent(docId)}`, { method: "DELETE" });
  return res.json();
}

// --- Ask ---

/**
 * Ask a typed question. history is the earlier turns, [{ question, answer }].
 *
 * Yields events as they arrive, and throws if the answer fails or is cut short:
 *   { type: "transcript", text }    what was heard (spoken questions only)
 *   { type: "searched_for", text }  a follow-up, rewritten to stand alone
 *   { type: "text", text }          the next piece of the answer
 *   { type: "audio", clip }         the next spoken sentence, as a Blob
 *   { type: "audio_error", detail }
 *   { type: "done", answer, out_of_scope, citations }
 */
export async function* streamTextAnswer({ question, docId, history, signal }) {
  yield* streamAnswer(
    `${BASE}/ask/stream`,
    jsonRequest({ question, doc_id: docId, history, speak: false }, signal),
  );
}

/** Ask a recorded question. Yields the same events as streamTextAnswer. */
export async function* streamVoiceAnswer({ recording, docId, history, signal }) {
  const form = new FormData();
  form.append("audio", recording, "question.webm");
  form.append("doc_id", docId);
  form.append("history", JSON.stringify(history));
  yield* streamAnswer(`${BASE}/voice/stream`, { method: "POST", body: form, signal });
}

// --- Practise ---

/** Chapters to practise: [{ index, number, title, passages, practised, due }]. */
export async function getPractiseChapters(docId, signal) {
  const res = await send(
    `${BASE}/practise/chapters?doc_id=${encodeURIComponent(docId)}`, { signal });
  return res.json();
}

/**
 * A question about one chapter, or about any when chapterIndex is null:
 * { question_id, question, chapter_number, chapter_title, is_review }, or
 * { nothingDue: message } when everything is practised and no review is due.
 */
export async function getPractiseQuestion(docId, chapterIndex, signal) {
  try {
    const res = await send(
      `${BASE}/practise/question`,
      jsonRequest({ doc_id: docId, chapter_index: chapterIndex }, signal),
    );
    return await res.json();
  } catch (err) {
    if (err.status === 409) return { nothingDue: err.message };
    throw err;
  }
}

/**
 * Grade an answer: { verdict, attempt, final, feedback, hint, confident_error,
 * points: [{ text, status, quote, page }], passage }. points and passage stay
 * empty until the verdict is final. Throws with status 404 if the server has
 * forgotten the question, which happens when it restarts.
 */
export async function gradePractiseAnswer({ questionId, answer, confident, signal }) {
  const res = await send(
    `${BASE}/practise/answer`,
    jsonRequest({ question_id: questionId, answer, confident }, signal),
  );
  return res.json();
}

/** Record that the learner disagrees with the final verdict. */
export async function overridePractiseVerdict(questionId, signal) {
  await send(`${BASE}/practise/override`, jsonRequest({ question_id: questionId }, signal));
}

// --- Speech ---

/** Recording (Blob) -> the words heard in it. */
export async function transcribe(recording, signal) {
  const form = new FormData();
  form.append("audio", recording, "answer.webm");
  const res = await send(`${BASE}/transcribe`, { method: "POST", body: form, signal });
  return (await res.json()).transcript;
}

/** Text -> spoken audio (Blob). */
export async function speak(text, signal) {
  const res = await send(`${BASE}/speak`, jsonRequest({ text }, signal));
  return res.blob();
}

// --- internals ---

async function* streamAnswer(url, options) {
  const res = await send(url, options);
  let finished = false;
  for await (const event of readEvents(res.body)) {
    if (event.type === "error") throw new Error(event.detail);
    if (event.type === "done") finished = true;
    yield event.type === "audio"
      ? { type: "audio", clip: toBlob(event.audio_base64, event.mime) }
      : event;
  }
  if (!finished) throw new Error(CUT_SHORT);
}

// One JSON object per line. A network chunk can end in the middle of a line, or
// of a character, so the incomplete end is kept until the rest arrives.
async function* readEvents(body) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  try {
    while (true) {
      const { done, value } = await readChunk(reader);
      if (done) break;
      pending += decoder.decode(value, { stream: true });
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) {
        if (line.trim()) yield JSON.parse(line);
      }
    }
  } finally {
    reader.cancel().catch(() => {});  // closes the connection if the caller stopped early
  }
}

async function readChunk(reader) {
  try {
    return await reader.read();
  } catch {
    throw new Error(CUT_SHORT);
  }
}

function toBlob(base64, mime) {
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  return new Blob([bytes], { type: mime || "audio/mpeg" });
}

function jsonRequest(body, signal) {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  };
}

async function send(url, options) {
  let res;
  try {
    res = await fetch(url, options);
  } catch {
    // Network-level failure (server down, CORS, DNS) — fetch rejects.
    throw new Error(UNREACHABLE);
  }
  if (!res.ok) {
    const detail = await safeDetail(res);
    const error = new Error(detail || `Request failed (${res.status})`);
    error.status = res.status;
    throw error;
  }
  return res;
}

async function safeDetail(res) {
  try {
    const { detail } = await res.json();
    return typeof detail === "string" ? detail : null;  // validation errors send a list
  } catch {
    return null;
  }
}
