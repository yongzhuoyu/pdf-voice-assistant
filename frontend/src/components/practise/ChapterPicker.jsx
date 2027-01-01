export default function ChapterPicker({ bookTitle, chapters, nothingDue, disabled, onPick }) {
  const due = chapters.reduce((total, c) => total + c.due, 0);

  return (
    <section>
      <h2 className="ask-prompt">
        Practise <em>{bookTitle}</em>.
      </h2>
      {nothingDue ? (
        <p className="practise-done" role="status">You’re up to date. {nothingDue}</p>
      ) : (
        <p className="practise-intro">
          You’ll be asked a question, and your answer is checked against the book.
        </p>
      )}
      <ul className="chapters">
        <li>
          <button className="chapter" disabled={disabled} onClick={() => onPick(null)}>
            <span>Any chapter</span>
            <span className="chapter-meta">{due} due for review</span>
          </button>
        </li>
        {chapters.map((c) => (
          <li key={c.index}>
            <button className="chapter" disabled={disabled} onClick={() => onPick(c.index)}>
              <span>{c.number ? `${c.number}. ${c.title}` : c.title}</span>
              <span className="chapter-meta">
                {c.practised} of {c.passages} passages practised
                {c.due > 0 && ` · ${c.due} due`}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
