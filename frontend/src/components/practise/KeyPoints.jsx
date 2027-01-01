const MARKS = {
  covered: "✓ Covered",
  missing: "– Missing",
  contradicted: "✗ Contradicted",
};

// What a full answer contains, how the learner did on each point, and the
// book's own words, so the grading can be checked too.
export default function KeyPoints({ points, passage }) {
  return (
    <aside className="margin">
      <h3 className="margin-head">Key points</h3>
      <ul className="margin-notes">
        {points.map((point, i) => (
          <li key={i} className={`point point-${point.status}`}>
            <span className="point-mark">{MARKS[point.status]}</span>
            <div className="cite-body">
              <p className="point-text">{point.text}</p>
              {point.quote && (
                <p className="cite-quote">
                  “{point.quote}” <span className="cite-loc">page {point.page}</span>
                </p>
              )}
            </div>
          </li>
        ))}
      </ul>
      {passage && (
        <details className="passage">
          <summary>Read the whole passage</summary>
          <p>{passage}</p>
        </details>
      )}
    </aside>
  );
}
