import { useState } from "react";
import { streamTextAnswer, streamVoiceAnswer } from "../api";
import { useLatestRequest } from "./useLatestRequest";

const HISTORY_TURNS = 3;  // earlier turns sent along, so a follow-up can be understood

/**
 * A conversation about one book, as a list of turns; the last is the current one.
 *
 * A turn is { question, searchedFor, answer, outOfScope, citations, audioError,
 * status }. Its status goes from "waiting" (no text yet) to
 * "answering" to "done", or to "stopped" if the reader interrupts it.
 *
 * askText() and askVoice() resolve to false if the question failed.
 */
export function useConversation({ docId, player, onError }) {
  const [turns, setTurns] = useState([]);
  const request = useLatestRequest();

  function askText(question) {
    return run(question, (history, signal) =>
      streamTextAnswer({ question, docId, history, signal }));
  }

  function askVoice(recording) {
    return run("", (history, signal) =>
      streamVoiceAnswer({ recording, docId, history, signal }));
  }

  async function run(question, openStream) {
    const signal = request.begin();
    player.clear();
    onError("");

    const earlier = settled(turns);
    const history = earlier
      .slice(-HISTORY_TURNS)
      .map((t) => ({ question: t.question, answer: t.answer }));
    let turn = {
      question, searchedFor: "", answer: "", outOfScope: false, citations: [],
      audioError: "", status: "waiting",
    };
    setTurns([...earlier, turn]);

    try {
      for await (const event of openStream(history, signal)) {
        if (signal.aborted) return true;
        if (event.type === "audio") player.enqueue(event.clip);
        turn = applyEvent(turn, event);
        setTurns([...earlier, turn]);
      }
    } catch (err) {
      if (signal.aborted) return true;
      player.clear();
      setTurns(earlier);
      onError(err.message || "Something went wrong.");
      return false;
    }
    return true;
  }

  /** Interrupt the answer, keeping the text that has already arrived. */
  function stop() {
    request.cancel();
    player.stop();
    setTurns(settled);
  }

  function clear() {
    request.cancel();
    player.clear();
    setTurns([]);
  }

  return { turns, askText, askVoice, stop, clear };
}

// The turns once nothing is arriving: an answer cut off part-way is kept, so the
// next question can still refer to it.
function settled(turns) {
  return turns
    .filter((t) => t.status !== "waiting")
    .map((t) => (t.status === "answering" ? { ...t, status: "stopped" } : t));
}

function applyEvent(turn, event) {
  switch (event.type) {
    case "transcript":
      return { ...turn, question: event.text };
    case "searched_for":
      return { ...turn, searchedFor: event.text };
    case "text":
      return { ...turn, answer: turn.answer + event.text, status: "answering" };
    case "audio_error":
      return { ...turn, audioError: event.detail };
    case "done":
      return {
        ...turn, answer: event.answer, outOfScope: event.out_of_scope,
        citations: event.citations, status: "done",
      };
    default:
      return turn;
  }
}
