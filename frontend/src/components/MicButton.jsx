export default function MicButton({ recording, level, disabled, onClick }) {
  const scale = recording ? 1 + level * 0.5 : 1;
  return (
    <button
      type="button"
      className={`mic ${recording ? "mic-on" : ""}`}
      onClick={onClick}
      disabled={disabled}
      title={recording ? "Stop recording" : "Ask by voice"}
      aria-label={recording ? "Stop recording" : "Ask by voice"}
    >
      <span className="mic-ring" style={{ transform: `scale(${scale})` }} />
      <MicGlyph stop={recording} />
    </button>
  );
}

function MicGlyph({ stop }) {
  if (stop) return <span className="mic-glyph">■</span>;
  return (
    <svg className="mic-svg" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
      <path
        fill="currentColor"
        d="M12 14a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v5a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2Z"
      />
    </svg>
  );
}
