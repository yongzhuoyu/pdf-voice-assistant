import { useEffect, useState } from "react";
import {
  deleteDocument, getDocumentStatus, listDocuments, prepareDocument, uploadDocument,
} from "../api";

const RETRY_MS = 2000;

/**
 * The reader's books: which exist, which is active, and any being indexed.
 *
 * A book that finishes indexing becomes active only if no other is; otherwise it
 * is offered as readyBook, so nobody loses the answer they are reading.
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
  const [readyId, setReadyId] = useState(null);      // the book that last finished indexing

  useEffect(() => {
    let cancelled = false;
    let retry;
    async function connect() {
      let list;
      try {
        list = await listDocuments();
      } catch {
        if (cancelled) return;
        setBackendUp(false);
        retry = setTimeout(connect, RETRY_MS);  // the server takes a while to start
        return;
      }
      if (cancelled) return;
      setBackendUp(true);
      setDocs(list);
      setLoaded(true);
      const newest = list.find((d) => d.status === "ready");
      if (newest) activate(newest.id);
      // Pick up a book that was still being prepared when the page was reloaded.
      const indexing = list.find((d) => d.status === "indexing");
      if (indexing) pollIndexing(indexing.id);
    }
    connect();
    return () => {
      cancelled = true;
      clearTimeout(retry);
    };
    // oxlint-disable-next-line react-hooks/exhaustive-deps -- runs once, on load
  }, []);

  function activate(id) {
    setActiveId(id);
    setReadyId(null);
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
        setDocs(await listDocuments());
        setUploading(null);
        setReadyId(id);
        setActiveId((current) => current ?? id);
        prepareDocument(id);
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
  const readyBook = readyId === activeId ? null : docs.find((d) => d.id === readyId) ?? null;
  // Failed uploads stay in the list, so its length alone doesn't show this.
  const isEmpty =
    backendUp && loaded && !docs.some((d) => d.status === "ready") && !uploading;

  return { backendUp, docs, doc, uploading, readyBook, isEmpty, select, upload, remove };
}
