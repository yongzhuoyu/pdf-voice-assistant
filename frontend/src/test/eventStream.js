/**
 * An answer stream that the test feeds by hand, in place of the api.js generators.
 * Use the returned stream as the mocked return value.
 */
export function eventStream() {
  let controller;
  const stream = new ReadableStream({ start: (c) => { controller = c; } });
  return {
    stream,
    send: (...events) => events.forEach((e) => controller.enqueue(e)),
    end: () => controller.close(),
    fail: (message) => controller.error(new Error(message)),
  };
}

/** A whole answer, already complete. */
export function completeAnswer(fields) {
  const { stream, send, end } = eventStream();
  send({ type: "done", answer: "An answer.", out_of_scope: false, citations: [], ...fields });
  end();
  return stream;
}
