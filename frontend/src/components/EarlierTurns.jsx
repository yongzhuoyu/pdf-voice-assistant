import Answer from "./Answer";

// Folded by default, so the current answer stays near the question box.
export default function EarlierTurns({ turns }) {
  return (
    <details className="earlier">
      <summary>Earlier in this conversation ({turns.length})</summary>
      {turns.map((turn, i) => (
        <Answer key={i} turn={turn} />
      ))}
    </details>
  );
}
