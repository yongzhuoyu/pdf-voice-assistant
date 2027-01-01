import { useRef, useState } from "react";
import AppHeader from "./components/AppHeader";
import ConfirmDialog from "./components/ConfirmDialog";
import EmptyLibrary from "./components/EmptyLibrary";
import ErrorNotice from "./components/ErrorNotice";
import IndexingBanner from "./components/IndexingBanner";
import ModeSwitch from "./components/ModeSwitch";
import { useLibrary } from "./hooks/useLibrary";
import AskView from "./views/AskView";
import PractiseView from "./views/PractiseView";
import "./App.css";

const VIEWS = { Ask: AskView, Practise: PractiseView };

// The shell: owns the library and the active book. What the reader does with the
// book lives in a view. Both views stay on the page, one of them hidden, so
// switching modes never loses an answer or a question.
//
// Every view takes the active book (or null) and whether the view is the active
// one. Its ref offers clear(), called just before the book changes, and reset(),
// called when the reader clicks the wordmark.
export default function App() {
  const [mode, setMode] = useState("Ask");
  const [libraryError, setLibraryError] = useState("");
  const [bookToRemove, setBookToRemove] = useState(null);
  const viewsRef = useRef({});  // mode -> what that view's ref offers
  const fileInputRef = useRef(null);

  const library = useLibrary({
    onLeaveBook: () => Object.values(viewsRef.current).forEach((view) => view?.clear()),
    onError: setLibraryError,
  });
  const { doc, uploading, readyBook } = library;

  function goHome() {
    viewsRef.current[mode].reset();
    setLibraryError("");
  }

  function confirmRemove() {
    setBookToRemove(null);
    library.remove(bookToRemove.id);
  }

  return (
    <div className="app">
      <AppHeader
        doc={doc}
        docs={library.docs}
        uploading={uploading}
        fileInputRef={fileInputRef}
        onSelect={library.select}
        onUpload={library.upload}
        onRemove={() => setBookToRemove(doc)}
        onHome={goHome}
      />

      <main className="main">
        {!library.backendUp && (
          <p className="notice error">
            Can’t reach the server. Start the backend on port 8000; this page will
            connect once it is running.
          </p>
        )}
        <ErrorNotice message={libraryError} />
        {uploading && <IndexingBanner uploading={uploading} />}
        {readyBook && (
          <p className="notice ready" role="status">
            “{readyBook.title}” is ready.
            <button className="audio-btn" onClick={() => library.select(readyBook.id)}>
              Open it
            </button>
          </p>
        )}
        {library.isEmpty && <EmptyLibrary onAdd={() => fileInputRef.current?.click()} />}

        {doc && <ModeSwitch modes={Object.keys(VIEWS)} active={mode} onChange={setMode} />}
        {Object.entries(VIEWS).map(([name, View]) => (
          <div key={name} hidden={name !== mode}>
            <View
              ref={(view) => { viewsRef.current[name] = view; }}
              doc={doc}
              active={name === mode}
            />
          </div>
        ))}
      </main>

      {bookToRemove && (
        <ConfirmDialog
          title="Remove this book?"
          body={`“${bookToRemove.title}” and everything indexed from it will be removed from your library.`}
          confirmLabel="Remove"
          onConfirm={confirmRemove}
          onCancel={() => setBookToRemove(null)}
        />
      )}
    </div>
  );
}
