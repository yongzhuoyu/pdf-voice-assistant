import FocusedHeading from "./FocusedHeading";

const HEADINGS = { correct: "Correct", partial: "Partly right", incorrect: "Not quite" };

export default function Feedback({ verdict, overridden }) {
  return (
    <section className="feedback">
      <FocusedHeading className="feedback-verdict">
        {overridden ? "Marked as right" : HEADINGS[verdict.verdict]}
      </FocusedHeading>
      <p className="feedback-text">
        {overridden ? "Your answer now counts as right." : verdict.feedback}
      </p>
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
