import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import * as api from "./api";
import { fakeMicrophone, fakePlayback } from "./test/browserFakes";

vi.mock("./api");

const GIT = {
  id: "git", title: "Pro Git", status: "ready", n_chapters: 10, n_pages: 501,
  questions: ["What is a commit?"],
};
const PYTHON = {
  id: "python", title: "Python Programming", status: "ready", n_chapters: 15, n_pages: 397,
  questions: ["What is a list?"],
};

const answerWith = (fields) => ({
  answer: "A snapshot of the project.", out_of_scope: false, citations: [], ...fields,
});

/** A promise that the test settles by hand, to control when an answer arrives. */
function deferred() {
  let resolve;
  const promise = new Promise((r) => { resolve = r; });
  return { promise, resolve };
}

function useLibraryOf(...books) {
  api.listDocuments.mockResolvedValue(books);
  api.getDocument.mockImplementation(async (id) =>
    books.find((b) => (id ? b.id === id : b.status === "ready")) ?? null);
}

async function openApp() {
  render(<App />);
  await screen.findByPlaceholderText(/Type your question/);
}

function ask(question) {
  fireEvent.change(screen.getByPlaceholderText(/Type your question/), {
    target: { value: question },
  });
  fireEvent.click(screen.getByRole("button", { name: "Ask" }));
}

let playback;

beforeEach(() => {
  playback = fakePlayback();
  api.checkHealth.mockResolvedValue(true);
  useLibraryOf(GIT, PYTHON);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

describe("asking a question", () => {
  it("sends it to the active book and shows each source once, with its page label", async () => {
    const numbered = {
      chapter_number: 4, chapter_title: "Git on the Server",
      start_page: 3, end_page: 5, quoted_text: "A remote repository",
    };
    const unnumbered = {
      chapter_number: null, chapter_title: "Getting Started",
      start_page: 9, end_page: 9, quoted_text: "",
    };
    api.askText.mockResolvedValue(answerWith({ citations: [numbered, numbered, unnumbered] }));
    await openApp();
    ask("What is a commit?");

    await screen.findByText("A snapshot of the project.");
    expect(api.askText).toHaveBeenCalledWith("What is a commit?", "git");
    expect(screen.getByText("Sources (2)")).toBeTruthy();
    expect(screen.getByText("Chapter 4, pages 3–5")).toBeTruthy();
    expect(screen.getByText("page 9")).toBeTruthy();
  });

  it("says when the book doesn't cover the question", async () => {
    api.askText.mockResolvedValue(answerWith({ out_of_scope: true }));
    await openApp();
    ask("Who won the cup?");

    expect(await screen.findByText("Not covered in the book")).toBeTruthy();
    expect(screen.getByText("No passages cited.")).toBeTruthy();
  });

  it("shows the error when a question fails, and lets the reader ask again", async () => {
    api.askText.mockRejectedValue(new Error("The model is busy."));
    await openApp();
    ask("What is a commit?");

    expect(await screen.findByText("The model is busy.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ask" }).disabled).toBe(false);
  });
});

describe("late answers", () => {
  it("are dropped when the reader has switched book", async () => {
    const pending = deferred();
    api.askText.mockReturnValue(pending.promise);
    await openApp();
    ask("What is a commit?");

    fireEvent.change(screen.getByTitle("Switch book"), { target: { value: "python" } });
    await screen.findByText("What is a list?");
    await act(async () => pending.resolve(answerWith({ audio_base64: btoa("mp3") })));

    expect(screen.queryByText("A snapshot of the project.")).toBeNull();
    expect(playback.play).not.toHaveBeenCalled();
    expect(screen.getByRole("heading", { level: 2 }).textContent).toContain("Python Programming");
  });

  it("don't replace the answer to a newer question", async () => {
    const pending = deferred();
    api.askText.mockReturnValueOnce(pending.promise);
    api.askText.mockResolvedValueOnce(answerWith({ answer: "The newer answer." }));
    await openApp();
    ask("First question");
    fireEvent.click(screen.getByRole("button", { name: /start a new question/ }));
    ask("Second question");
    await screen.findByText("The newer answer.");

    await act(async () => pending.resolve(answerWith({ answer: "The older answer." })));

    expect(screen.queryByText("The older answer.")).toBeNull();
    expect(screen.getByText("The newer answer.")).toBeTruthy();
  });
});

describe("voice", () => {
  it("stops the spoken answer before the microphone opens", async () => {
    const { getUserMedia } = fakeMicrophone();
    api.askVoice.mockResolvedValue(answerWith({
      transcript: "What is a commit?", audio_base64: btoa("mp3"), audio_mime: "audio/mpeg",
    }));
    await openApp();

    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    fireEvent.click(await screen.findByRole("button", { name: "Stop recording" }));
    await screen.findByText("■ Stop");
    expect(api.askVoice).toHaveBeenCalledWith(expect.any(Blob), "git");
    expect(playback.play).toHaveBeenCalledTimes(1);

    playback.pause.mockClear();
    getUserMedia.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
    await screen.findByText(/Listening/);

    expect(playback.pause).toHaveBeenCalled();
    expect(playback.pause.mock.invocationCallOrder[0])
      .toBeLessThan(getUserMedia.mock.invocationCallOrder[0]);
  });
});

describe("library", () => {
  it("offers the active book's starter questions", async () => {
    await openApp();
    expect(screen.getByText("What is a commit?")).toBeTruthy();

    fireEvent.change(screen.getByTitle("Switch book"), { target: { value: "python" } });

    expect(await screen.findByText("What is a list?")).toBeTruthy();
    expect(screen.queryByText("What is a commit?")).toBeNull();
  });

  it("resumes the progress of a book that was indexing when the page loaded", async () => {
    vi.useFakeTimers();
    useLibraryOf({ ...GIT, status: "indexing" });
    api.getDocumentStatus.mockResolvedValue({
      status: "indexing", title: "Pro Git", progress: 0.42, stage: "embedding",
    });
    render(<App />);
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByText("Preparing “Pro Git”")).toBeTruthy();
    expect(screen.getByText("42%")).toBeTruthy();

    useLibraryOf(GIT);
    api.getDocumentStatus.mockResolvedValue({ status: "ready" });
    await act(() => vi.advanceTimersByTimeAsync(1500));

    expect(screen.queryByText("Preparing “Pro Git”")).toBeNull();
    expect(screen.getByRole("heading", { level: 2 }).textContent).toContain("Pro Git");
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

  it("explains that the backend is down instead of inviting an upload", async () => {
    api.checkHealth.mockResolvedValue(false);
    api.listDocuments.mockResolvedValue([]);
    render(<App />);

    expect(await screen.findByText(/Start the backend on port 8000/)).toBeTruthy();
    await waitFor(() => expect(api.listDocuments).toHaveBeenCalled());
    expect(screen.queryByText("No book loaded yet")).toBeNull();
  });
});
