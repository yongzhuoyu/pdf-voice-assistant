import { useEffect, useRef } from "react";

/**
 * Keeps one request alive at a time.
 *
 * begin() aborts the previous request and returns the signal for a new one.
 * After each await, check signal.aborted: true means the reader has moved on
 * and the result must be ignored. Closing the view aborts too.
 */
export function useLatestRequest() {
  const controllerRef = useRef(null);

  function cancel() {
    controllerRef.current?.abort();
  }

  function begin() {
    cancel();
    controllerRef.current = new AbortController();
    return controllerRef.current.signal;
  }

  useEffect(() => cancel, []);

  return { begin, cancel };
}
