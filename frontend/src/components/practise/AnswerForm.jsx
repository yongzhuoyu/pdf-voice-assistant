import MicButton from "../MicButton";

// A recording lands in the text box, so a misheard word can be corrected
// before it is graded.
export default function AnswerForm({ answer, busy, recorder, onChange, onMicClick, onSubmit }) {
  const blocked = busy || recorder.recording;
  const canSubmit = !blocked && answer.trim();

  return (
    <div className="answer-form">
      <div className="ask">
        <textarea
          className="ask-input"
          rows={4}
          value={answer}
          aria-label="Your answer"
          placeholder="Record your answer with the microphone, or type it…"
          onChange={(e) => onChange(e.target.value)}
          disabled={blocked}
        />
        <MicButton
          label="Record your answer"
          recording={recorder.recording}
          level={recorder.level}
          disabled={busy}
          onClick={onMicClick}
        />
      </div>
      <p className="practise-intro">
        Correct anything that was misheard, then say how sure you are to have it checked.
      </p>
      <div className="practise-actions">
        <button className="ask-btn" disabled={!canSubmit} onClick={() => onSubmit(true)}>
          I’m sure
        </button>
        <button className="ask-btn" disabled={!canSubmit} onClick={() => onSubmit(false)}>
          Not sure
        </button>
        {answer && (
          <button className="audio-btn" disabled={blocked} onClick={() => onChange("")}>
            Clear answer
          </button>
        )}
      </div>
    </div>
  );
}
