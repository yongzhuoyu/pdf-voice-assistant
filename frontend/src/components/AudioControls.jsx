// Stop while something is being read aloud; otherwise replay it, if there is anything.
export default function AudioControls({ active, hasAudio, replayLabel, onStop, onReplay }) {
  if (!active && !hasAudio) return null;
  return (
    <div className="audio-bar">
      {active ? (
        <button className="audio-btn" onClick={onStop}>■ Stop</button>
      ) : (
        <button className="audio-btn" onClick={onReplay}>▶ {replayLabel}</button>
      )}
    </div>
  );
}
