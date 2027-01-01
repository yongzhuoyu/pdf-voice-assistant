import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import * as api from "./api";
import { fakeMicrophone, fakePlayback } from "./test/browserFakes";
import { completeAnswer, eventStream } from "./test/eventStream";

vi.mock("./api");

const GIT = {
  id: "git", title: "Pro Git", status: "ready", n_chapters: 10, n_pages: 501,
  questions: ["What is a commit?"],
};
const PYTHON = {
  id: "python", title: "Python Programming", status: "ready", n_chapters: 15, n_pages: 397,
  questions: ["What is a list?"],
};

const THIRD = { ...PYTHON, id: "third", title: "Third Book", questions: [] };

async function openApp() {
  render(<App />);
  await screen.findByPlaceholderText(/Type your question/);
}

function ask(question) {
  fireEvent.change(screen.getByPlaceholderText(/Type your question/), {
    target: { value: question },
  });
  fireEvent.click(within(document.querySelector("form")).getByRole("button", { name: "Ask" }));
}

function pickBook(id) {
  fireEvent.change(screen.getByTitle("Switch book"), { target: { value: id } });
}

const chooseMode = (name) =>
  fireEvent.click(within(screen.getByRole("group", { name: "Mode" })).getByText(name));

const bookInHeading = () => screen.getByRole("heading", { level: 2 }).textContent;

let playback;

beforeEach(() => {
  playback = fakePlayback();
  api.listDocuments.mockResolvedValue([GIT, PYTHON]);
  api.getPractiseChapters.mockResolvedValue([]);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

describe("moving on while an answer is arriving", () => {
  const DONE = {
    type: "done", answer: "A late answer.", out_of_scope: false, citations: [],
  };

  async function askAndMoveOn(moveOn) {
    const answer = eventStream();
    api.streamTextAnswer.mockReturnValue(answer.stream);
    await openApp();
    ask("What is a commit?");
    await act(async () => answer.send({ type: "text", text: "A la" }));
    moveOn();
    await act(async () => answer.send({ type: "audio", clip: new Blob(["mp3"]) }, DONE));

    expect(api.streamTextAnswer.mock.lastCall[0].signal.aborted).toBe(true);
    expect(screen.queryByText(/A la/)).toBeNull();
    expect(playback.played).toEqual([]);
  }

  it("drops the answer when the book changes", async () => {
    await askAndMoveOn(() => pickBook("python"));
    expect(bookInHeading()).toContain("Python Programming");
  });

  it("drops the answer when the reader starts again", async () => {
    await askAndMoveOn(() =>
      fireEvent.click(screen.getByRole("button", { name: /start again/ })));
  });

  it("drops a practise question when the book changes", async () => {
    let arrive;
    api.getPractiseQuestion.mockReturnValue(new Promise((resolve) => { arrive = resolve; }));
    await openApp();
    chooseMode("Practise");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Any chapter/ }).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: /Any chapter/ }));
    pickBook("python");
    await act(async () => arrive({ question_id: "q1", question: "A late question?" }));

    expect(screen.queryByText("A late question?")).toBeNull();
    expect(api.getPractiseChapters).toHaveBeenLastCalledWith("python", expect.anything());
  });
});

describe("switching modes", () => {
  it("keeps the conversation, and an answer still on its way arrives in silence", async () => {
    fakeMicrophone();
    const answer = eventStream();
    api.streamVoiceAnswer.mockReturnValue(answer.stream);
    await openApp();
    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    fireEvent.click(await screen.findByRole("button", { name: "Stop recording" }));
    await waitFor(() => expect(api.streamVoiceAnswer).toHaveBeenCalled());
    await act(async () => answer.send({ type: "text", text: "A snap" }));

    chooseMode("Practise");
    await act(async () => answer.send(
      { type: "audio", clip: new Blob(["mp3"]) },
      { type: "done", answer: "A snapshot.", out_of_scope: false, citations: [] }));
    expect(bookInHeading()).toContain("Practise Pro Git");
    expect(playback.played).toEqual([]);

    chooseMode("Ask");
    expect(screen.getByText("A snapshot.").closest("[hidden]")).toBeNull();
    expect(screen.getByText("▶ Replay answer")).toBeTruthy();
  });

  it("keeps a practise question and the answer typed so far", async () => {
    api.getPractiseQuestion.mockResolvedValue({ question_id: "q1", question: "What is HEAD?" });
    await openApp();
    chooseMode("Practise");
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /Any chapter/ }).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: /Any chapter/ }));
    fireEvent.change(await screen.findByLabelText("Your answer"), { target: { value: "A poi" } });

    chooseMode("Ask");
    chooseMode("Practise");

    expect(screen.getByRole("heading", { name: "What is HEAD?" })).toBeTruthy();
    expect(screen.getByLabelText("Your answer").value).toBe("A poi");
  });

  it("releases the microphone", async () => {
    const { stopTrack } = fakeMicrophone();
    await openApp();
    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    await screen.findByText(/Listening/);

    chooseMode("Practise");

    expect(stopTrack).toHaveBeenCalled();
  });
});

describe("library", () => {
  it("offers the active book's starter questions", async () => {
    await openApp();
    expect(screen.getByText("What is a commit?")).toBeTruthy();

    pickBook("python");

    expect(await screen.findByText("What is a list?")).toBeTruthy();
    expect(screen.queryByText("What is a commit?")).toBeNull();
  });

  it("ends on the last book picked, however slowly the server loads each one", async () => {
    api.listDocuments.mockResolvedValue([GIT, PYTHON, THIRD]);
    api.prepareDocument.mockReturnValue(new Promise(() => {}));
    await openApp();

    pickBook("python");
    pickBook("third");

    expect(bookInHeading()).toContain("Third Book");
  });

  it("sends a question to the book just picked, even while the server is loading it", async () => {
    api.prepareDocument.mockReturnValue(new Promise(() => {}));
    api.streamTextAnswer.mockReturnValue(completeAnswer());
    await openApp();

    pickBook("python");
    ask("What is a list?");
    await screen.findByText("An answer.");

    expect(api.streamTextAnswer.mock.lastCall[0].docId).toBe("python");
    expect(api.streamTextAnswer.mock.lastCall[0].history).toEqual([]);
  });

  it("resumes the progress of a book that was indexing when the page loaded", async () => {
    vi.useFakeTimers();
    api.listDocuments.mockResolvedValue([{ ...GIT, status: "indexing" }]);
    api.getDocumentStatus.mockResolvedValue({
      status: "indexing", title: "Pro Git", progress: 0.42, stage: "embedding",
    });
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText("Preparing “Pro Git”")).toBeTruthy();
    expect(screen.getByText("42%")).toBeTruthy();

    api.listDocuments.mockResolvedValue([GIT]);
    api.getDocumentStatus.mockResolvedValue({ status: "ready" });
    await act(() => vi.advanceTimersByTimeAsync(1500));

    expect(screen.queryByText("Preparing “Pro Git”")).toBeNull();
    expect(bookInHeading()).toContain("Pro Git");
  });

  it("offers a book that is ready, without taking away the answer being read", async () => {
    vi.useFakeTimers();
    api.listDocuments.mockResolvedValue([{ ...PYTHON, status: "indexing" }, GIT]);
    api.getDocumentStatus.mockResolvedValue({ ...PYTHON, status: "indexing" });
    api.streamTextAnswer.mockReturnValue(completeAnswer());
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    ask("What is a commit?");
    await act(() => vi.advanceTimersByTimeAsync(0));

    api.listDocuments.mockResolvedValue([PYTHON, GIT]);
    api.getDocumentStatus.mockResolvedValue(PYTHON);
    await act(() => vi.advanceTimersByTimeAsync(1500));
    expect(bookInHeading()).toContain("Pro Git");
    expect(screen.getByText("An answer.")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Open it" }));
    expect(bookInHeading()).toContain("Python Programming");
    expect(screen.queryByText("An answer.")).toBeNull();
    expect(screen.queryByRole("button", { name: "Open it" })).toBeNull();
  });

  it("shows why an upload failed", async () => {
    api.uploadDocument.mockResolvedValue({ id: "scan", status: "indexing" });
    api.getDocumentStatus.mockResolvedValue({ status: "failed", error: "no text found" });
    await openApp();

    const pdf = new File(["%PDF"], "scan.pdf", { type: "application/pdf" });
    fireEvent.change(document.querySelector("input[type=file]"), { target: { files: [pdf] } });

    expect(await screen.findByText("Couldn’t prepare that book: no text found")).toBeTruthy();
  });

  it("asks before removing a book, and Escape cancels", async () => {
    await openApp();
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Cancel" }));

    fireEvent.keyDown(window, { key: "Escape" });

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.deleteDocument).not.toHaveBeenCalled();
  });

  it("switches to another book once one is removed", async () => {
    await openApp();
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    api.listDocuments.mockResolvedValue([PYTHON]);
    fireEvent.click(document.querySelector(".modal-confirm"));

    expect(await screen.findByText("What is a list?")).toBeTruthy();
    expect(api.deleteDocument).toHaveBeenCalledWith("git");
  });

  it("says the backend is down, and connects by itself once it is up", async () => {
    vi.useFakeTimers();
    api.listDocuments.mockRejectedValue(new Error("unreachable"));
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText(/Start the backend on port 8000/)).toBeTruthy();
    expect(screen.queryByText("No book loaded yet")).toBeNull();

    api.listDocuments.mockResolvedValue([GIT]);
    await act(() => vi.advanceTimersByTimeAsync(2000));

    expect(screen.queryByText(/Start the backend on port 8000/)).toBeNull();
    expect(bookInHeading()).toContain("Pro Git");
  });
});
