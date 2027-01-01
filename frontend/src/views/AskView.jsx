import { useEffect, useImperativeHandle, useRef, useState } from "react";
import { askText, askVoice } from "../api";
import Answer from "../components/Answer";
import Examples from "../components/Examples";
import MicButton from "../components/MicButton";
import { useAudioPlayer } from "../hooks/useAudioPlayer";
import { useRecorder } from "../hooks/useRecorder";

// Shown when a book has no generated questions yet.
const FALLBACK_EXAMPLES = [
  "What is this book about?",
  "Summarize the opening.",
  "What are the main topics?",
];

/**
 * Ask mode: a typed or spoken question, and its answer with sources.
 *
 * The ref exposes clear(), which drops the current question and answer, and
 * reset(), which also empties the question box.
 */
export default function AskView({ ref, doc, error, onError, onHasResultChange }) {
  const [question, setQuestion] = useState("");
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState("");

  const recorder = useRecorder();
  const player = useAudioPlayer();
  const requestRef = useRef(0);  // number of the latest question; older answers are ignored

  useImperativeHandle(ref, () => ({
    clear,
    reset() {
      clear();
      setQuestion("");
    },
  }));

  const hasResult = Boolean(result);
  useEffect(() => {
    onHasResultChange(hasResult);
    return () => onHasResultChange(false);
  }, [hasResult, onHasResultChange]);

  // An answer that arrives after the view has closed must be ignored too.
  useEffect(() => () => {
    requestRef.current += 1;
  }, []);

  // Also drops a question in progress, so its answer can't appear under another book.
  function clear() {
    requestRef.current += 1;
    player.stop();
    setLoading(false);
    setStatus("");
    setResult(null);
  }

  async function ask(text) {
    const query = text.trim();
    if (!query || loading) return;
    setQuestion(query);
    await run(async () => {
      const data = await askText(query, doc?.id);
      return { ...data, transcript: null, audio_base64: null };
    });
  }

  async function toggleRecording() {
    if (loading) return;
    if (!recorder.recording) {
      onError("");
      setResult(null);
      player.stop();  // or the microphone would pick up the previous answer
      await recorder.start();
      return;
    }
    const blob = await recorder.stop();
    if (!blob) return;
    await run(async () => {
      setStatus("Transcribing and answering…");
      return askVoice(blob, doc?.id);
    });
  }

  async function run(work) {
    const request = ++requestRef.current;
    const isLatest = () => request === requestRef.current;
    player.stop();
    setLoading(true);
    onError("");
    setResult(null);
    try {
      const data = await work();
      if (!isLatest()) return;
      setResult(data);
      if (data.audio_base64) player.play(data.audio_base64, data.audio_mime);
    } catch (err) {
      if (isLatest()) onError(err.message || "Something went wrong.");
    } finally {
      if (isLatest()) {
        setLoading(false);
        setStatus("");
      }
    }
  }

  const showExamples = doc && !result && !error && !loading && !recorder.recording;

  return (
    <>
      {doc && (
        <section className="ask-area">
          <h2 className="ask-prompt">
            Ask a question{doc.title ? <> about <em>{doc.title}</em></> : ""}.
          </h2>

          <form
            className="ask"
            onSubmit={(e) => {
              e.preventDefault();
              ask(question);
            }}
          >
            <input
              className="ask-input"
              type="text"
              value={question}
              placeholder="Type your question, or use the microphone…"
              onChange={(e) => setQuestion(e.target.value)}
              disabled={loading || recorder.recording}
              autoFocus
            />
            <MicButton
              recording={recorder.recording}
              level={recorder.level}
              disabled={loading}
              onClick={toggleRecording}
            />
            <button
              className="ask-btn"
              type="submit"
              disabled={loading || recorder.recording || !question.trim()}
            >
              {loading ? "Reading…" : "Ask"}
            </button>
          </form>

          {recorder.recording && (
            <p className="status-line live">● Listening — click the microphone to finish.</p>
          )}
          {status && !recorder.recording && <p className="status-line">{status}</p>}
        </section>
      )}

      {(error || recorder.error) && (
        <p className="notice error">{error || recorder.error}</p>
      )}

      {showExamples && (
        <Examples
          examples={doc.questions?.length ? doc.questions : FALLBACK_EXAMPLES}
          onPick={ask}
        />
      )}

      {result && (
        <Answer
          result={result}
          playing={player.playing}
          onStop={player.stop}
          onReplay={player.replay}
          hasAudio={Boolean(result.audio_base64)}
        />
      )}

      <audio ref={player.audioRef} hidden onEnded={player.onEnded} />
    </>
  );
}
