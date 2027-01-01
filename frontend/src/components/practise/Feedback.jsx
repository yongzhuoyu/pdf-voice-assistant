import FocusedHeading from "./FocusedHeading";

const HEADINGS = { correct: "Correct", partial: "Partly right", incorrect: "Not quite" };

export default function Feedback({ verdict, overridden }) {
  return (
    <section className="feedback">
      <FocusedHeading className="feedback-verdict">
        {overridden ? "Marked as right" : HEADINGS[verdict.verdict]}
      </FocusedHeading>
      {verdict.confident_error && !overridden && (
        <p className="feedback-confident">
          You were sure of this one, so it’s a good one to catch: people tend to
          fix the mistakes they were sure of once they see why.
        </p>
      )}
      <p className="feedback-text">{verdict.feedback}</p>
      {!verdict.final && (
        <>
          {verdict.hint && (
            <p className="feedback-text">
              <span className="transcript-label">Hint</span>{verdict.hint}
            </p>
          )}
          <p className="feedback-text">You have one more try.</p>
        </>
      )}
    </section>
  );
}
