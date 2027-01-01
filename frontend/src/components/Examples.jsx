export default function Examples({ examples, onPick }) {
  return (
    <section className="examples">
      <p className="examples-head">Try asking</p>
      <ul className="example-list">
        {examples.map((q, i) => (
          <li key={i}>
            <button className="example" onClick={() => onPick(q)}>
              {q}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
