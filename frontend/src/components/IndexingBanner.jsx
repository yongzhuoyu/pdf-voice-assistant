export default function IndexingBanner({ uploading }) {
  const pct = Math.round((uploading.progress || 0) * 100);
  return (
    <div className="indexing">
      <div className="indexing-head">
        <span className="indexing-title">Preparing “{uploading.title}”</span>
        <span className="indexing-pct">{pct}%</span>
      </div>
      <div className="indexing-bar">
        <div className="indexing-fill" style={{ width: `${pct}%` }} />
      </div>
      <p className="indexing-stage">
        {uploading.stage} — this can take several minutes for a full-length book.
      </p>
    </div>
  );
}
