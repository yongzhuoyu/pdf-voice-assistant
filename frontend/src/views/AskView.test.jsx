import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as api from "../api";
import { fakeMicrophone, fakePlayback } from "../test/browserFakes";
import AskView from "./AskView";

vi.mock("../api");

const DOC = { id: "git", title: "Pro Git", questions: ["What is a commit?"] };

function renderView() {
  const onError = vi.fn();
  const view = render(
    <AskView doc={DOC} error="" onError={onError} onHasResultChange={() => {}} />,
  );
  return { ...view, onError };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("releases the microphone if it closes while recording", async () => {
  fakePlayback();
  const { stopTrack } = fakeMicrophone();
  const { unmount } = renderView();
  fireEvent.click(screen.getByRole("button", { name: "Ask by voice" }));
  await screen.findByText(/Listening/);

  unmount();

  expect(stopTrack).toHaveBeenCalled();
});

it("doesn't report a failure that arrives after it closed", async () => {
  fakePlayback();
  let fail;
  api.askText.mockReturnValue(new Promise((_, reject) => { fail = reject; }));
  const { unmount, onError } = renderView();
  fireEvent.click(screen.getByText("What is a commit?"));
  unmount();
  onError.mockClear();

  await act(async () => fail(new Error("The model is busy.")));

  expect(onError).not.toHaveBeenCalled();
});
