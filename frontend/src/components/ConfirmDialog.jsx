import { useEffect, useRef } from "react";

// In-app confirmation dialog. Replaces window.confirm so destructive actions
// match the app's design and behave predictably (Escape and backdrop cancel,
// the safe Cancel action is focused by default).
export default function ConfirmDialog({ title, body, confirmLabel, onConfirm, onCancel }) {
  const cancelRef = useRef(null);

  useEffect(() => {
    cancelRef.current?.focus();
    const onKey = (e) => {
      if (e.key === "Escape") onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel]);

  return (
    <div className="modal-scrim" onMouseDown={onCancel}>
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <h2 className="modal-title" id="confirm-title">{title}</h2>
        <p className="modal-body">{body}</p>
        <div className="modal-actions">
          <button ref={cancelRef} className="modal-btn modal-cancel" onClick={onCancel}>
            Cancel
          </button>
          <button className="modal-btn modal-confirm" onClick={onConfirm}>
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
