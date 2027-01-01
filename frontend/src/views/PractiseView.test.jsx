import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { fakeMicrophone, fakePlayback } from "../test/browserFakes";
import PractiseView from "./PractiseView";

vi.mock("../api");

const DOC = { id: "git", title: "Pro Git" };
const CHAPTERS = [
  { index: 0, number: null, title: "Getting Started", passages: 12, practised: 3, due: 2 },
  { index: 1, number: 2, title: "Git Basics", passages: 20, practised: 0, due: 0 },
];
const QUESTION = {
  question_id: "q1", question: "What does a commit store?",
  chapter_number: 2, chapter_title: "Git Basics", is_review: false,
};
const PASSAGE = "Git thinks of its data as a series of snapshots.";
const POINTS = [
  { text: "It stores a snapshot", status: "covered", quote: "a series of snapshots", page: 14 },
  { text: "It names its parent", status: "missing", quote: "pointers to its parents", page: 62 },
  { text: "It isn't a diff", status: "contradicted", quote: "not as differences", page: 15 },
];
const verdictOf = (fields) => ({
  verdict: "correct", attempt: 1, final: true, feedback: "That's it.", hint: null,
  confident_error: false, points: POINTS, passage: PASSAGE, ...fields,
});
const FIRST_MISS = verdictOf({
  verdict: "incorrect", final: false, feedback: "Not a diff.", hint: "Think of a photo.",
  points: [], passage: null,
});

let onError;

function renderView() {
  return render(
    <PractiseView doc={DOC} error="" onError={onError} onHasResultChange={() => {}} />);
}

async function openQuestion() {
  const view = renderView();
  fireEvent.click(await screen.findByRole("button", { name: /Git Basics/ }));
  await screen.findByText("What does a commit store?");
  return view;
}

const answerBox = () => screen.getByLabelText("Your answer");

function submit(answer, button = "I’m sure") {
  fireEvent.change(answerBox(), { target: { value: answer } });
  fireEvent.click(screen.getByRole("button", { name: button }));
}

async function record() {
  fireEvent.click(screen.getByRole("button", { name: "Record your answer" }));
  fireEvent.click(await screen.findByRole("button", { name: "Stop recording" }));
}

beforeEach(() => {
  fakePlayback();
  onError = vi.fn();
  api.getPractiseChapters.mockResolvedValue(CHAPTERS);
  api.getPractiseQuestion.mockResolvedValue(QUESTION);
  api.speak.mockResolvedValue(new Blob(["mp3"]));
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});

describe("choosing what to practise", () => {
  it("shows what is due, and can ask about any chapter", async () => {
    renderView();
    const any = await screen.findByRole("button", { name: /Any chapter.*2 due for review/ });
    fireEvent.click(any);

    await screen.findByText("What does a commit store?");
    expect(api.getPractiseQuestion).toHaveBeenCalledWith("git", null, expect.anything());
    expect(api.speak).toHaveBeenCalledWith("What does a commit store?", expect.anything());
  });

  it("says kindly when there is nothing left for today", async () => {
    api.getPractiseQuestion.mockResolvedValue({
      nothingDue: "The next review is due on 2 January.",
    });
    renderView();
    fireEvent.click(await screen.findByRole("button", { name: /Any chapter/ }));

    expect(await screen.findByText(/up to date. The next review is due on 2 January/)).toBeTruthy();
    expect(onError).not.toHaveBeenCalledWith(expect.stringMatching(/./));
  });
});

describe("answering", () => {
  it("reveals every key point, marked in words, once the answer is right", async () => {
    api.gradePractiseAnswer.mockResolvedValue(verdictOf());
    await openQuestion();
    submit("A snapshot", "Not sure");

    expect(await screen.findByText("Correct")).toBeTruthy();
    expect(api.gradePractiseAnswer).toHaveBeenCalledWith(
      expect.objectContaining({ questionId: "q1", answer: "A snapshot", confident: false }));
    for (const mark of ["✓ Covered", "– Missing", "✗ Contradicted"]) {
      expect(screen.getByText(mark)).toBeTruthy();
    }
    expect(screen.getByText("page 62")).toBeTruthy();
    expect(screen.getByText(PASSAGE)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "I think I was right" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Next question" }));
    await vi.waitFor(() => expect(api.getPractiseQuestion).toHaveBeenLastCalledWith(
      "git", 1, expect.anything()));
  });

  it("gives a hint and one more try before revealing the answer", async () => {
    api.gradePractiseAnswer.mockResolvedValueOnce(FIRST_MISS);
    await openQuestion();
    submit("A diff");
    await screen.findByText("Think of a photo.");
    expect(screen.queryByText("Key points")).toBeNull();
    expect(answerBox().value).toBe("");

    api.gradePractiseAnswer.mockResolvedValueOnce(verdictOf({ verdict: "incorrect", attempt: 2 }));
    submit("A list of files");

    expect(await screen.findByText("Key points")).toBeTruthy();
    expect(screen.queryByText("Think of a photo.")).toBeNull();
    expect(screen.queryByLabelText("Your answer")).toBeNull();
  });

  it("never shows the passage before the final verdict, even if the server sends it", async () => {
    api.gradePractiseAnswer.mockResolvedValue({ ...FIRST_MISS, points: POINTS, passage: PASSAGE });
    const { container } = await openQuestion();
    submit("A diff");
    await screen.findByText("Think of a photo.");

    expect(container.textContent).not.toContain(PASSAGE);
    for (const { quote } of POINTS) expect(container.textContent).not.toContain(quote);
  });

  it("keeps a partly right answer in the box, to be added to", async () => {
    api.gradePractiseAnswer.mockResolvedValue({ ...FIRST_MISS, verdict: "partial" });
    await openQuestion();
    submit("A snapshot");
    await screen.findByText("Partly right");

    expect(answerBox().value).toBe("A snapshot");
  });

  it("has its own wording for a mistake the learner was sure of", async () => {
    api.gradePractiseAnswer.mockResolvedValue({ ...FIRST_MISS, confident_error: true });
    await openQuestion();
    submit("A diff");

    expect(await screen.findByText(/You were sure of this one/)).toBeTruthy();
  });

  it("lets the learner overrule the final verdict", async () => {
    api.gradePractiseAnswer.mockResolvedValue(verdictOf({ verdict: "partial" }));
    await openQuestion();
    submit("A snapshot");
    fireEvent.click(await screen.findByRole("button", { name: "I think I was right" }));

    expect(await screen.findByText("Marked as right")).toBeTruthy();
    expect(api.overridePractiseVerdict).toHaveBeenCalledWith("q1", expect.anything());
  });

  it("offers a new question when the server has forgotten this one", async () => {
    api.gradePractiseAnswer.mockRejectedValue(
      Object.assign(new Error("That question has expired."), { status: 404 }));
    await openQuestion();
    submit("A snapshot");

    expect(await screen.findByRole("button", { name: "Next question" })).toBeTruthy();
    expect(onError).toHaveBeenLastCalledWith("That question has expired.");
    expect(screen.queryByLabelText("Your answer")).toBeNull();
  });
});

describe("speech", () => {
  it("submits the transcript as the learner corrected it", async () => {
    fakeMicrophone();
    api.transcribe.mockResolvedValue("A comet stores a snapshot");
    api.gradePractiseAnswer.mockResolvedValue(verdictOf());
    await openQuestion();
    await record();
    await vi.waitFor(() => expect(answerBox().value).toBe("A comet stores a snapshot"));
    expect(api.gradePractiseAnswer).not.toHaveBeenCalled();

    submit("A commit stores a snapshot");

    await screen.findByText("Correct");
    expect(api.gradePractiseAnswer.mock.lastCall[0].answer).toBe("A commit stores a snapshot");
  });

  it("is optional: the question can still be answered when reading aloud fails", async () => {
    api.speak.mockRejectedValue(new Error("Deepgram is down"));
    api.gradePractiseAnswer.mockResolvedValue(verdictOf());
    await openQuestion();
    expect(await screen.findByText(/couldn’t be read aloud: Deepgram is down/)).toBeTruthy();

    submit("A snapshot");

    expect(await screen.findByText("Correct")).toBeTruthy();
  });

  it("doesn't start talking over the learner's recording", async () => {
    fakeMicrophone();
    const { played } = fakePlayback();
    let arrive;
    api.speak.mockReturnValue(new Promise((resolve) => { arrive = resolve; }));
    await openQuestion();
    fireEvent.click(screen.getByRole("button", { name: "Record your answer" }));
    await screen.findByText(/Listening/);

    await act(async () => arrive(new Blob(["mp3"])));

    expect(played).toEqual([]);
  });
});
