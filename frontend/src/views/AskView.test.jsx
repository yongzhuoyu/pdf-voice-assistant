import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { fakeMicrophone, fakePlayback } from "../test/browserFakes";
import { completeAnswer, eventStream } from "../test/eventStream";
import AskView from "./AskView";

vi.mock("../api");

const DOC = { id: "git", title: "Pro Git", questions: ["What is a commit?"] };
const DONE = { type: "done", answer: "A snapshot.", out_of_scope: false, citations: [] };
const sentence = () => ({ type: "audio", clip: new Blob(["mp3"]) });

let playback;

const renderView = () => render(<AskView doc={DOC} active />);

function ask(question) {
  fireEvent.change(screen.getByLabelText("Your question"), { target: { value: question } });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
}

async function askByVoice() {
  fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
  fireEvent.click(await screen.findByRole("button", { name: "Stop recording" }));
  await vi.waitFor(() => expect(api.streamVoiceAnswer).toHaveBeenCalled());
}

const feed = (answer, ...events) => act(async () => answer.send(...events));
const finishClip = () => act(async () => fireEvent.ended(document.querySelector("audio")));
const signalOf = (stream) => stream.mock.lastCall[0].signal;

beforeEach(() => {
  playback = fakePlayback();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

describe("a streamed answer", () => {
  it("shows text as it arrives, then the final answer with its sources", async () => {
    const answer = eventStream();
    api.streamTextAnswer.mockReturnValue(answer.stream);
    renderView();
    ask("What is a commit?");

    await feed(answer, { type: "text", text: "A snap" }, { type: "text", text: "shot" });
    expect(screen.getByText("A snapshot")).toBeTruthy();
    expect(screen.queryByText(/^Sources/)).toBeNull();

    const numbered = {
      chapter_number: 4, chapter_title: "Git on the Server",
      start_page: 3, end_page: 5, quoted_text: "A remote repository",
    };
    const unnumbered = {
      chapter_number: null, chapter_title: "Getting Started",
      start_page: 9, end_page: 9, quoted_text: "",
    };
    await feed(answer, { ...DONE, citations: [numbered, numbered, unnumbered] });

    expect(screen.getByText("A snapshot.")).toBeTruthy();
    expect(screen.getByText("Sources (2)")).toBeTruthy();
    expect(screen.getByText("Chapter 4, pages 3–5")).toBeTruthy();
    expect(screen.getByText("page 9")).toBeTruthy();
  });

  it("says when the book doesn't cover the question", async () => {
    api.streamTextAnswer.mockReturnValue(completeAnswer({ out_of_scope: true }));
    renderView();
    ask("Who won the cup?");

    expect(await screen.findByText("Not covered in the book")).toBeTruthy();
    expect(screen.getByText("No passages cited.")).toBeTruthy();
  });

  it("reports a failure and gives the question back to try again", async () => {
    const answer = eventStream();
    api.streamTextAnswer.mockReturnValue(answer.stream);
    renderView();
    ask("What is a commit?");
    await feed(answer, { type: "text", text: "A snap" });

    await act(async () => answer.fail("The model is busy."));

    expect(screen.getByRole("alert").textContent).toBe("The model is busy.");
    expect(screen.queryByText("A snap")).toBeNull();
    expect(screen.getByLabelText("Your question").value).toBe("What is a commit?");
  });
});

describe("the question box", () => {
  it("keeps the focus, so the next question can be typed while this one is answered", async () => {
    const answer = eventStream();
    api.streamTextAnswer.mockReturnValue(answer.stream);
    renderView();
    fireEvent.click(screen.getByRole("button", { name: "What is a commit?" }));

    const box = screen.getByLabelText("Your question");
    expect(document.activeElement).toBe(box);
    expect(box.disabled).toBe(false);
    fireEvent.change(box, { target: { value: "And a branch?" } });
    await feed(answer, DONE);
    expect(box.value).toBe("And a branch?");
  });
});

describe("spoken sentences", () => {
  it("play one after another, and replay from the start", async () => {
    fakeMicrophone();
    const answer = eventStream();
    api.streamVoiceAnswer.mockReturnValue(answer.stream);
    renderView();
    await askByVoice();

    await feed(answer, { type: "transcript", text: "What is a commit?" }, sentence(), sentence());
    expect(playback.played).toEqual(["blob:1"]);
    await finishClip();
    expect(playback.played).toEqual(["blob:1", "blob:2"]);

    // The queue runs dry, then a late sentence arrives.
    await finishClip();
    await feed(answer, sentence(), DONE);
    expect(playback.played).toEqual(["blob:1", "blob:2", "blob:3"]);
    await finishClip();

    fireEvent.click(screen.getByText("▶ Replay answer"));
    await finishClip();
    expect(playback.played.slice(3)).toEqual(["blob:1", "blob:2"]);
  });

  it("Stop silences the sentences still to come, but the answer and sources still arrive", async () => {
    fakeMicrophone();
    const answer = eventStream();
    api.streamVoiceAnswer.mockReturnValue(answer.stream);
    renderView();
    await askByVoice();
    await feed(answer, { type: "text", text: "A snap" }, sentence(), sentence());

    fireEvent.click(screen.getByText("■ Stop"));
    await feed(answer, sentence(), DONE);
    await finishClip();

    expect(signalOf(api.streamVoiceAnswer).aborted).toBe(false);
    expect(playback.played).toEqual(["blob:1"]);
    expect(screen.getByText("A snapshot.")).toBeTruthy();

    fireEvent.click(screen.getByText("▶ Replay answer"));
    expect(playback.played).toEqual(["blob:1", "blob:1"]);
  });

  it("fall silent before the microphone opens", async () => {
    const { getUserMedia } = fakeMicrophone();
    const answer = eventStream();
    api.streamVoiceAnswer.mockReturnValue(answer.stream);
    renderView();
    await askByVoice();
    await feed(answer, { type: "text", text: "A snap" }, sentence());
    playback.pause.mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    await screen.findByText(/Listening/);

    expect(signalOf(api.streamVoiceAnswer).aborted).toBe(true);
    expect(playback.pause.mock.invocationCallOrder[0])
      .toBeLessThan(getUserMedia.mock.invocationCallOrder[1]);
  });

  it("leave the text answer intact when speech fails", async () => {
    fakeMicrophone();
    const answer = eventStream();
    api.streamVoiceAnswer.mockReturnValue(answer.stream);
    renderView();
    await askByVoice();

    await feed(answer, { type: "audio_error", detail: "Deepgram is down" }, DONE);

    expect(screen.getByText("A snapshot.")).toBeTruthy();
    expect(screen.getByText(/couldn’t be read aloud: Deepgram is down/)).toBeTruthy();
  });
});

describe("follow-up questions", () => {
  async function askAndFinish(question) {
    api.streamTextAnswer.mockReturnValue(completeAnswer({ answer: `Answer to ${question}` }));
    ask(question);
    await screen.findByText(`Answer to ${question}`);
  }

  it("carry the last three turns, which stay readable above the answer", async () => {
    renderView();
    for (const q of ["q1", "q2", "q3", "q4", "q5"]) await askAndFinish(q);

    expect(api.streamTextAnswer.mock.lastCall[0].history).toEqual(
      ["q2", "q3", "q4"].map((q) => ({ question: q, answer: `Answer to ${q}` })));
    expect(screen.getByText("Earlier in this conversation (4)")).toBeTruthy();
    expect(screen.getByText("Answer to q1")).toBeTruthy();
  });

  it("can refer to an answer that was interrupted", async () => {
    const answer = eventStream();
    api.streamTextAnswer.mockReturnValue(answer.stream);
    renderView();
    ask("What is rebasing?");
    await feed(answer, { type: "text", text: "It replays com" });

    await askAndFinish("When should I not do it?");

    expect(api.streamTextAnswer.mock.lastCall[0].history).toEqual(
      [{ question: "What is rebasing?", answer: "It replays com" }]);
    expect(screen.getByText("It replays com")).toBeTruthy();
    expect(screen.getByText(/Stopped before the end/)).toBeTruthy();
  });

  it("start afresh after New topic", async () => {
    renderView();
    await askAndFinish("q1");
    fireEvent.click(screen.getByRole("button", { name: "New topic" }));
    expect(screen.queryByText("Answer to q1")).toBeNull();

    await askAndFinish("q2");

    expect(api.streamTextAnswer.mock.lastCall[0].history).toEqual([]);
  });

  it("show how the question was understood", async () => {
    const answer = eventStream();
    api.streamTextAnswer.mockReturnValue(answer.stream);
    renderView();
    ask("Why does it matter?");

    await feed(answer, { type: "searched_for", text: "Why does a commit matter?" });

    expect(screen.getByText("Searched for: Why does a commit matter?")).toBeTruthy();
  });
});

describe("closing the view", () => {
  it("releases the microphone", async () => {
    const { stopTrack } = fakeMicrophone();
    const { unmount } = renderView();
    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    await screen.findByText(/Listening/);

    unmount();

    expect(stopTrack).toHaveBeenCalled();
  });

  it("releases a microphone that is only allowed afterwards", async () => {
    const { getUserMedia, stopTrack } = fakeMicrophone();
    const stream = await getUserMedia();
    let allow;
    getUserMedia.mockReturnValue(new Promise((resolve) => { allow = resolve; }));
    const { unmount } = renderView();
    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    unmount();

    await act(async () => allow(stream));

    expect(stopTrack).toHaveBeenCalled();
  });
});
