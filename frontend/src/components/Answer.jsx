import Sources from "./Sources";

export default function Answer({ result, playing, onStop, onReplay, hasAudio }) {
  const { answer, out_of_scope, citations, transcript } = result;

  return (
    <article className="answer">
      <div className="answer-body">
        {transcript && (
          <p className="transcript">
            <span className="transcript-label">You asked</span>“{transcript}”
          </p>
        )}
        {out_of_scope && <p className="oos-flag">Not covered in the book</p>}
        <div className={out_of_scope ? "prose no-dropcap" : "prose"}>
          {answer.split(/\n\n+/).map((para, i) => (
            <p key={i}>{para}</p>
          ))}
        </div>

        {result.audio_error && (
          <p className="status-line">This answer couldn’t be read aloud: {result.audio_error}</p>
        )}
        {hasAudio && (
          <div className="audio-bar">
            {playing ? (
              <button className="audio-btn" onClick={onStop}>■ Stop</button>
            ) : (
              <button className="audio-btn" onClick={onReplay}>▶ Replay answer</button>
            )}
          </div>
        )}
      </div>

      <Sources citations={citations} />
    </article>
  );
}
