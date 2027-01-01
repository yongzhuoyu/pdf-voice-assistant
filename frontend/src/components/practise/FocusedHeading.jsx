import { useEffect, useRef } from "react";

// Takes the keyboard focus when it appears, because the button that led here
// has just left the page and the focus would be lost.
export default function FocusedHeading({ className, children }) {
  const headingRef = useRef(null);

  useEffect(() => {
    headingRef.current.focus();
  }, []);

  return <h2 ref={headingRef} className={className} tabIndex={-1}>{children}</h2>;
}
