// The numbered passages an answer is based on, each listed once.
export default function Sources({ citations }) {
  const seen = new Set();
  const uniqueCitations = (citations || []).filter((c) => {
    const key = `${c.chapter_number}-${c.start_page}-${c.end_page}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });

  return (
    <aside className="margin">
      <p className="margin-head">
        Sources{uniqueCitations.length ? ` (${uniqueCitations.length})` : ""}
      </p>
      {uniqueCitations.length > 0 ? (
        <ol className="margin-notes">
          {uniqueCitations.map((c, i) => (
            <li key={i} className="margin-note">
              <span className="cite-num">{i + 1}</span>
              <div className="cite-body">
                <p className="cite-head">
                  <span className="cite-title">{c.chapter_title}</span>
                  <span className="cite-loc">{locationLabel(c)}</span>
                </p>
                {c.quoted_text && (
                  <p className="cite-quote">“{trim(c.quoted_text)}”</p>
                )}
              </div>
            </li>
          ))}
        </ol>
      ) : (
        <p className="margin-empty">No passages cited.</p>
      )}
    </aside>
  );
}

// "Chapter 4, pages 3–5", or just "pages 3–5" when the book gives the
// chapter no number (e.g. Pro Git's "Getting Started").
function locationLabel(c) {
  const pages =
    c.start_page === c.end_page
      ? `page ${c.start_page}`
      : `pages ${c.start_page}–${c.end_page}`;
  return c.chapter_number ? `Chapter ${c.chapter_number}, ${pages}` : pages;
}

// Show the quote in full when it's short; otherwise truncate cleanly at a word
// boundary (never mid-word) with a tidy ellipsis.
function trim(s, n = 220) {
  s = s.replace(/\s+/g, " ").trim();
  if (s.length <= n) return s;
  const cut = s.slice(0, n);
  const lastSpace = cut.lastIndexOf(" ");
  return (lastSpace > 0 ? cut.slice(0, lastSpace) : cut).replace(/[.,;:]$/, "") + "…";
}
