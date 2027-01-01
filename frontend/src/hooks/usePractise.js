import { useEffect, useState } from "react";
import {
  getPractiseChapters, getPractiseQuestion, gradePractiseAnswer, overridePractiseVerdict,
  speak, transcribe,
} from "../api";
import { useLatestRequest } from "./useLatestRequest";

/**
 * One practice session: pick a chapter, answer a question, get it checked.
 *
 * question is null while a chapter is being chosen. verdict is the latest
 * grading; if it isn't final the learner has one more try. status says what
 * the app is busy with, or is "" when it is the learner's turn. nothingDue is
 * the server's message when there is nothing left to practise today. active is
 * whether the learner can see the session.
 */
export function usePractise({ docId, active, player, onError }) {
  const [chapters, setChapters] = useState([]);
  const [chapterIndex, setChapterIndex] = useState(null);  // null means any chapter
  const [question, setQuestion] = useState(null);
  const [answer, setAnswer] = useState("");
  const [verdict, setVerdict] = useState(null);
  const [overridden, setOverridden] = useState(false);
  const [questionLost, setQuestionLost] = useState(false);  // the server restarted
  const [nothingDue, setNothingDue] = useState("");
  const [status, setStatus] = useState("");
  const [speechError, setSpeechError] = useState("");

  const request = useLatestRequest();
  const speech = useLatestRequest();

  useEffect(() => {
    if (docId && active && !question && !status) loadChapters();
    // oxlint-disable-next-line react-hooks/exhaustive-deps -- only for a new book or visit
  }, [docId, active]);

  async function loadChapters() {
    const loaded = await run("Loading chapters…", (signal) => getPractiseChapters(docId, signal));
    if (loaded) setChapters(loaded);
  }

  async function startChapter(index) {
    setChapterIndex(index);
    setNothingDue("");
    const next = await run("Choosing a question…", (signal) =>
      getPractiseQuestion(docId, index, signal));
    if (!next) return;
    if (next.nothingDue) {
      chooseChapter();
      setNothingDue(next.nothingDue);
      return;
    }
    setQuestion(next);
    setAnswer("");
    setVerdict(null);
    setOverridden(false);
    setQuestionLost(false);
    readAloud(next.question);
  }

  async function addRecording(recording) {
    const heard = await run("Writing down what you said…", (signal) =>
      transcribe(recording, signal));
    if (heard === null) return;
    setAnswer((typed) => `${typed} ${heard}`.trim());
  }

  async function submit(confident) {
    const graded = await run("Checking your answer…", (signal) =>
      gradePractiseAnswer({ questionId: question.question_id, answer, confident, signal }));
    if (!graded) return;
    setVerdict(graded);
    // A partly right answer stays in the box so the learner can add to it.
    if (!graded.final && graded.verdict === "incorrect") setAnswer("");
    readAloud([graded.feedback, graded.hint].filter(Boolean).join(" "));
  }

  async function override() {
    const saved = await run("Saving…", async (signal) => {
      await overridePractiseVerdict(question.question_id, signal);
      return true;
    });
    if (saved) setOverridden(true);
  }

  /** Go back to choosing a chapter, with up-to-date counts. */
  function chooseChapter() {
    clearQuestion();
    if (docId) loadChapters();
  }

  /** Forget everything about this book. */
  function clear() {
    clearQuestion();
    setChapters([]);
    onError("");
  }

  function clearQuestion() {
    request.cancel();
    silence();
    setStatus("");
    setQuestion(null);
    setAnswer("");
    setVerdict(null);
    setNothingDue("");
  }

  // Resolves to null if the work failed or the learner has moved on.
  async function run(message, work) {
    const signal = request.begin();
    silence();
    setStatus(message);
    onError("");
    try {
      const result = await work(signal);
      return signal.aborted ? null : result;
    } catch (err) {
      if (signal.aborted) return null;
      onError(err.message || "Something went wrong.");
      if (err.status === 404) setQuestionLost(true);
      return null;
    } finally {
      if (!signal.aborted) setStatus("");
    }
  }

  // Everything spoken is also on screen, so a failure here is only noted.
  async function readAloud(text) {
    const signal = speech.begin();
    try {
      const clip = await speak(text, signal);
      if (!signal.aborted) player.enqueue(clip);
    } catch (err) {
      if (!signal.aborted) setSpeechError(err.message);
    }
  }

  function silence() {
    speech.cancel();
    player.clear();
    setSpeechError("");
  }

  return {
    chapters, question, answer, verdict, overridden, questionLost, nothingDue, status,
    speechError, setAnswer, startChapter, addRecording, submit, override, chooseChapter, clear,
    silence,
    nextQuestion: () => startChapter(chapterIndex),
  };
}
