import { afterEach, describe, expect, it, vi } from "vitest";
import { getPractiseQuestion, streamTextAnswer, streamVoiceAnswer } from "./api";

const QUESTION = { question: "What is a café?", docId: "git", history: [] };
const DONE = { type: "done", answer: "A café.", out_of_scope: false, citations: [] };

/** Answer the next fetch with these byte chunks. */
function respondWith(chunks, init) {
  const body = new ReadableStream({
    start(controller) {
      chunks.forEach((c) => controller.enqueue(c));
      controller.close();
    },
  });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(body, init)));
}

const bytes = (text) => new TextEncoder().encode(text);
const lines = (...events) => bytes(events.map((e) => `${JSON.stringify(e)}\n`).join(""));

async function collect(stream) {
  const events = [];
  for await (const event of stream) events.push(event);
  return events;
}

afterEach(() => vi.unstubAllGlobals());

describe("answer streams", () => {
  it("reads events however the network splits them, even inside a character", async () => {
    const events = [{ type: "text", text: "A café." }, DONE];
    const everyByteAlone = Array.from(lines(...events), (b) => Uint8Array.of(b));
    respondWith(everyByteAlone);

    expect(await collect(streamTextAnswer(QUESTION))).toEqual(events);
  });

  it("decodes audio events into playable clips", async () => {
    respondWith([lines(
      { type: "audio", index: 0, audio_base64: btoa("mp3"), mime: "audio/mpeg" }, DONE)]);

    const [audio] = await collect(streamTextAnswer(QUESTION));

    expect(audio.clip.type).toBe("audio/mpeg");
    expect(audio.clip.size).toBe(3);
  });

  it("throws the server's message for an error event", async () => {
    respondWith([lines({ type: "error", detail: "Claude could not answer just now." })]);

    await expect(collect(streamTextAnswer(QUESTION))).rejects.toThrow("Claude could not answer");
  });

  it("throws if the stream ends before the answer does", async () => {
    respondWith([lines({ type: "text", text: "A ca" })]);

    await expect(collect(streamTextAnswer(QUESTION))).rejects.toThrow("connection was lost");
  });

  it("sends the history as JSON text with a recording", async () => {
    respondWith([lines(DONE)]);
    const history = [{ question: "q", answer: "a" }];

    await collect(streamVoiceAnswer({ recording: new Blob(["x"]), docId: "git", history }));

    const form = fetch.mock.calls[0][1].body;
    expect(JSON.parse(form.get("history"))).toEqual(history);
  });
});

describe("HTTP errors", () => {
  it("doesn't show a validation error's list of details", async () => {
    respondWith([bytes(JSON.stringify({ detail: [{ msg: "field required" }] }))], { status: 422 });

    await expect(collect(streamTextAnswer(QUESTION))).rejects.toThrow("Request failed (422)");
  });

  it("treats nothing left to practise as a result, not a failure", async () => {
    const detail = "The next review is due on 2 January.";
    respondWith([bytes(JSON.stringify({ detail }))], { status: 409 });

    expect(await getPractiseQuestion("git", null)).toEqual({ nothingDue: detail });
  });
});
