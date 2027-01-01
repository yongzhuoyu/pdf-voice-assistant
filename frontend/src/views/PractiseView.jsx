import { useEffect, useImperativeHandle, useState } from "react";
import AudioControls from "../components/AudioControls";
import ErrorNotice from "../components/ErrorNotice";
import StatusLine from "../components/StatusLine";
import AnswerForm from "../components/practise/AnswerForm";
import ChapterPicker from "../components/practise/ChapterPicker";
import Feedback from "../components/practise/Feedback";
import KeyPoints from "../components/practise/KeyPoints";
import QuestionCard from "../components/practise/QuestionCard";
import { useAudioPlayer } from "../hooks/useAudioPlayer";
import { usePractise } from "../hooks/usePractise";
import { useRecorder } from "../hooks/useRecorder";

/** Practise mode: the app asks, and checks the answer. App describes the props. */
export default function PractiseView({ ref, doc, active }) {
  const [error, setError] = useState("");
  const recorder = useRecorder();
  const player = useAudioPlayer();
  const practise = usePractise({ docId: doc?.id, active, player, onError: setError });
  const { question, verdict, status } = practise;
  const busy = Boolean(status);
  // Until the verdict is final, nothing from the passage may be shown (ADR 0007).
  const final = Boolean(verdict?.final);

  useImperativeHandle(ref, () => ({
    clear() {
      recorder.cancel();
      practise.clear();
    },
    reset: chooseChapter,
  }));

  // Hidden, the view goes quiet, but the question and the answer so far are kept.
  useEffect(() => {
    if (active) return;
    recorder.cancel();
    player.stop();
    // oxlint-disable-next-line react-hooks/exhaustive-deps -- only when hidden
  }, [active]);

  function chooseChapter() {
    recorder.cancel();
    practise.chooseChapter();
  }

  async function toggleRecording() {
    if (!recorder.recording) {
      setError("");
      practise.silence();  // or the microphone would pick up the question
      await recorder.start();
      return;
    }
    const recording = await recorder.stop();
    if (recording) await practise.addRecording(recording);
  }

  return (
    <>
      {doc && !question && (
        <ChapterPicker
          bookTitle={doc.title}
          chapters={practise.chapters}
          nothingDue={practise.nothingDue}
          disabled={busy}
          onPick={practise.startChapter}
        />
      )}

      {question && (
        <>
          <QuestionCard key={question.question_id} question={question} />
          {final && (
            <p className="practise-answer">
              <span className="transcript-label">You answered</span>“{practise.answer}”
            </p>
          )}
          <div aria-live="polite">
            {verdict && (
              <Feedback
                key={verdict.attempt}
                verdict={verdict}
                overridden={practise.overridden}
              />
            )}
          </div>
          {!recorder.recording && (
            <AudioControls
              active={player.playing}
              hasAudio={player.hasAudio}
              replayLabel="Listen again"
              onStop={player.stop}
              onReplay={player.replay}
            />
          )}
          {!final && !practise.questionLost && (
            <AnswerForm
              answer={practise.answer}
              busy={busy}
              recorder={recorder}
              onChange={practise.setAnswer}
              onMicClick={toggleRecording}
              onSubmit={practise.submit}
            />
          )}
          {final && <KeyPoints points={verdict.points} passage={verdict.passage} />}
        </>
      )}

      <div className="practise-notices">
        <ErrorNotice message={error || recorder.error} />
        <StatusLine live={recorder.recording}>
          {recorder.recording ? "● Listening — click the microphone to finish." : status}
        </StatusLine>
      </div>
      {practise.speechError && (
        <p className="status-line">This couldn’t be read aloud: {practise.speechError}</p>
      )}

      {question && (
        <div className="practise-actions">
          {(final || practise.questionLost) && (
            <button className="ask-btn" disabled={busy} onClick={practise.nextQuestion}>
              Next question
            </button>
          )}
          {final && verdict.verdict !== "correct" && !practise.overridden && (
            <button className="audio-btn" disabled={busy} onClick={practise.override}>
              I think I was right
            </button>
          )}
          <button className="audio-btn" onClick={chooseChapter}>Choose another chapter</button>
        </div>
      )}

      <audio {...player.audioProps} />
    </>
  );
}
