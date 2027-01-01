import { useEffect, useImperativeHandle, useRef, useState } from "react";
import Answer from "../components/Answer";
import AudioControls from "../components/AudioControls";
import EarlierTurns from "../components/EarlierTurns";
import ErrorNotice from "../components/ErrorNotice";
import Examples from "../components/Examples";
import MicButton from "../components/MicButton";
import StatusLine from "../components/StatusLine";
import { useAudioPlayer } from "../hooks/useAudioPlayer";
import { useConversation } from "../hooks/useConversation";
import { useRecorder } from "../hooks/useRecorder";

/** Ask mode: typed or spoken questions, answered with sources. App describes the props. */
export default function AskView({ ref, doc, active }) {
  const [error, setError] = useState("");
  const [question, setQuestion] = useState("");
  const inputRef = useRef(null);
  const recorder = useRecorder();
  const player = useAudioPlayer();
  const conversation = useConversation({ docId: doc?.id, player, onError: setError });

  const { turns } = conversation;
  const current = turns.at(-1);
  const waiting = current?.status === "waiting";

  useImperativeHandle(ref, () => ({
    clear,
    reset() {
      clear();
      setQuestion("");
    },
  }));

  // Hidden, the view goes quiet, but an answer on its way still arrives.
  useEffect(() => {
    if (active) return;
    recorder.cancel();
    player.stop();
    // oxlint-disable-next-line react-hooks/exhaustive-deps -- only when hidden
  }, [active]);

  function clear() {
    recorder.cancel();
    conversation.clear();
    setError("");
  }

  function startNewTopic() {
    clear();
    inputRef.current.focus();
  }

  async function ask(text) {
    const query = text.trim();
    if (!query) return;
    setQuestion("");
    inputRef.current.focus();  // ready for the next question
    const succeeded = await conversation.askText(query);
    // Give the question back to try again, unless the next one is being typed.
    if (!succeeded) setQuestion((typed) => typed || query);
  }

  async function toggleRecording() {
    if (!recorder.recording) {
      setError("");
      conversation.stop();  // or the microphone would pick up the previous answer
      await recorder.start();
      return;
    }
    const recording = await recorder.stop();
    if (recording) await conversation.askVoice(recording);
  }

  let status = "";
  if (recorder.recording) status = "● Listening — click the microphone to finish.";
  else if (waiting) status = current.question ? "Reading the book…" : "Transcribing and answering…";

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
              ref={inputRef}
              className="ask-input"
              type="text"
              value={question}
              aria-label="Your question"
              placeholder="Type your question, or use the microphone…"
              onChange={(e) => setQuestion(e.target.value)}
              disabled={recorder.recording}
              autoFocus
            />
            <MicButton
              label="Ask by voice"
              recording={recorder.recording}
              level={recorder.level}
              disabled={waiting}
              onClick={toggleRecording}
            />
            <button
              className="ask-btn"
              type="submit"
              disabled={waiting || recorder.recording || !question.trim()}
            >
              {waiting ? "Reading…" : "Ask"}
            </button>
          </form>

          <StatusLine live={recorder.recording}>{status}</StatusLine>
        </section>
      )}

      <ErrorNotice message={error || recorder.error} />

      {doc && !current && !error && !recorder.recording && (
        <Examples examples={doc.questions} onPick={ask} />
      )}

      {current && (
        <button className="audio-btn new-topic" onClick={startNewTopic}>New topic</button>
      )}
      {turns.length > 1 && <EarlierTurns turns={turns.slice(0, -1)} />}
      {current && (
        <Answer turn={current}>
          {!recorder.recording && (
            <AudioControls
              active={player.playing}
              hasAudio={player.hasAudio}
              replayLabel="Replay answer"
              onStop={player.stop}
              onReplay={player.replay}
            />
          )}
        </Answer>
      )}

      <audio {...player.audioProps} />
    </>
  );
}
