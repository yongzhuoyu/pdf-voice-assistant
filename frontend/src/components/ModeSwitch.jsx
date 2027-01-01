export default function ModeSwitch({ modes, active, onChange }) {
  return (
    <div className="modes" role="group" aria-label="Mode">
      {modes.map((mode) => (
        <button
          key={mode}
          className="mode"
          aria-pressed={mode === active}
          onClick={() => onChange(mode)}
        >
          {mode}
        </button>
      ))}
    </div>
  );
}
