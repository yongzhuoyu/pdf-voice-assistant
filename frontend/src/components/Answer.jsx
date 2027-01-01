import Sources from "./Sources";

// One turn of the conversation. children is the place for the audio buttons.
export default function Answer({ turn, children }) {
  return (
    <article className="answer">
      <div className="answer-body">
        {turn.question && (
          <p className="transcript">
            <span className="transcript-label">You asked</span>“{turn.question}”
            {turn.searchedFor && (
              <span className="searched-for">Searched for: {turn.searchedFor}</span>
            )}
          </p>
        )}
        {turn.outOfScope && <p className="oos-flag">Not covered in the book</p>}
        {turn.answer && (
          <div className={turn.outOfScope ? "prose no-dropcap" : "prose"}>
            {turn.answer.split(/\n\n+/).map((para, i) => (
              <p key={i}>{para}</p>
            ))}
          </div>
        )}

        {turn.status === "stopped" && (
          <p className="status-line">Stopped before the end, so there are no sources.</p>
        )}
        {turn.audioError && (
          <p className="status-line">This answer couldn’t be read aloud: {turn.audioError}</p>
        )}
        {children}
      </div>

      {turn.status === "done" && <Sources citations={turn.citations} />}
    </article>
  );
}
