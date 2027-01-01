import { useEffect, useState } from "react";
import {
  checkHealth, deleteDocument, getDocumentStatus, listDocuments, prepareDocument, uploadDocument,
} from "../api";

/**
 * The reader's books: which exist, which is active, and any being indexed.
 *
 * onLeaveBook() runs just before the active book changes or is removed.
 * onError(message) reports a failure; "" clears the previous one.
 */
export function useLibrary({ onLeaveBook, onError }) {
  const [backendUp, setBackendUp] = useState(true);
  const [loaded, setLoaded] = useState(false);
  const [docs, setDocs] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [uploading, setUploading] = useState(null); // { id, title, progress, stage } while indexing

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const [up, list] = await Promise.all([checkHealth(), listDocuments()]);
      if (cancelled) return;
      setBackendUp(up);
      setDocs(list);
      setLoaded(true);
      const newest = list.find((d) => d.status === "ready");
      if (newest) activate(newest.id);
      // Pick up a book that was still being prepared when the page was reloaded.
      const indexing = list.find((d) => d.status === "indexing");
      if (indexing) pollIndexing(indexing.id);
    })();
    return () => {
      cancelled = true;
    };
    // oxlint-disable-next-line react-hooks/exhaustive-deps -- runs once, on load
  }, []);

  function activate(id) {
    setActiveId(id);
    prepareDocument(id);
  }

  function select(id) {
    if (id === activeId) return;
    onLeaveBook();
    onError("");
    activate(id);
  }

  async function upload(file) {
    onError("");
    try {
      const { id, status } = await uploadDocument(file);
      if (status === "ready") {
        // The same book is already in the library, so there is nothing to index.
        setDocs(await listDocuments());
        select(id);
        return;
      }
      setUploading({ id, title: file.name, progress: 0, stage: "queued" });
      pollIndexing(id);
    } catch (err) {
      onError(err.message || "Upload failed.");
    }
  }

  async function pollIndexing(id) {
    try {
      const rec = await getDocumentStatus(id);
      if (rec.status === "ready") {
        setUploading(null);
        setDocs(await listDocuments());
        select(id);
      } else if (rec.status === "failed") {
        setUploading(null);
        onError(`Couldn’t prepare that book: ${rec.error || "please try another PDF"}`);
      } else {
        setUploading({ id, title: rec.title, progress: rec.progress, stage: rec.stage });
        setTimeout(() => pollIndexing(id), 1500);
      }
    } catch {
      setTimeout(() => pollIndexing(id), 3000);
    }
  }

  async function remove(id) {
    try {
      await deleteDocument(id);
      const remaining = await listDocuments();
      setDocs(remaining);
      const next = remaining.find((d) => d.status === "ready");
      if (next) {
        select(next.id);
      } else {
        onLeaveBook();
        setActiveId(null);
      }
    } catch (err) {
      onError(err.message || "Couldn’t remove the book.");
    }
  }

  const doc = docs.find((d) => d.id === activeId) ?? null;
  // Failed uploads stay in the list, so its length alone doesn't show this.
  const isEmpty =
    backendUp && loaded && !docs.some((d) => d.status === "ready") && !uploading;

  return { backendUp, docs, doc, uploading, isEmpty, select, upload, remove };
}
