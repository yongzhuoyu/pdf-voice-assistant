export default function EmptyLibrary({ onAdd }) {
  return (
    <section className="empty-library">
      <h2 className="empty-title">No book loaded yet</h2>
      <p className="empty-text">
        Add a PDF to get started, then ask questions about it by voice
        or text and hear the answers read back.
      </p>
      <button className="ask-btn" onClick={onAdd}>
        + Add a book
      </button>
    </section>
  );
}
