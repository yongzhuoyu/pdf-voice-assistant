// What the app is doing now. The live region stays on the page even when empty,
// because screen readers only announce changes inside one they already know.
export default function StatusLine({ children, live = false }) {
  return (
    <div role="status" aria-live="polite">
      {children && <p className={live ? "status-line live" : "status-line"}>{children}</p>}
    </div>
  );
}
