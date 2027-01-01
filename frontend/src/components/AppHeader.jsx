// Top bar: the wordmark (also "start again"), the book picker, and add/remove.
export default function AppHeader({
  doc, docs, uploading, canReset, fileInputRef, onSelect, onUpload, onRemove, onHome,
}) {
  function pickFile(e) {
    const file = e.target.files?.[0];
    if (file) onUpload(file);
    e.target.value = ""; // allow re-uploading the same filename
  }

  const readyDocs = docs.filter((d) => d.status === "ready");

  return (
    <header className="appbar">
      <button
        type="button"
        className={`appbar-left brand-home${canReset ? " resettable" : ""}`}
        onClick={onHome}
        title={canReset ? "Start a new question" : "Ask the Book"}
        aria-label="Ask the Book — start a new question"
      >
        <span className="brand">Ask the Book</span>
        <span className="brand-sub">a spoken reading companion</span>
      </button>

      <div className="appbar-right">
        {readyDocs.length > 1 && (
          <select
            className="doc-select"
            value={doc?.id || ""}
            onChange={(e) => onSelect(e.target.value)}
            title="Switch book"
          >
            {readyDocs.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title}
              </option>
            ))}
          </select>
        )}

        {doc && (
          <span className="doc-meta">
            {doc.n_chapters} chapters · {doc.n_pages} pages
          </span>
        )}

        {doc && (
          <button
            className="remove-btn"
            onClick={onRemove}
            title="Remove this book"
          >
            Remove
          </button>
        )}

        {doc && <span className="appbar-divider" aria-hidden="true" />}

        <button
          className="upload-btn"
          onClick={() => fileInputRef.current?.click()}
          disabled={Boolean(uploading)}
          title="Add a PDF book"
        >
          {uploading ? "Preparing…" : "+ Add book"}
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept="application/pdf,.pdf"
          hidden
          onChange={pickFile}
        />
      </div>
    </header>
  );
}
