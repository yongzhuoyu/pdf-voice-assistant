import { useRef, useState } from "react";
import AppHeader from "./components/AppHeader";
import ConfirmDialog from "./components/ConfirmDialog";
import EmptyLibrary from "./components/EmptyLibrary";
import IndexingBanner from "./components/IndexingBanner";
import ModeSwitch from "./components/ModeSwitch";
import { useLibrary } from "./hooks/useLibrary";
import AskView from "./views/AskView";
import PractiseView from "./views/PractiseView";
import "./App.css";

const VIEWS = { Ask: AskView, Practise: PractiseView };

// The shell: owns the library, the active book and the page's one error
// message. What the reader does with the book lives in a view.
//
// Every view takes the same props: the active book (or null), the error and a
// way to set it, and onHasResultChange, which says whether there is anything to
// start again from. Its ref offers clear(), called just before the book
// changes, and reset(), called when the reader clicks the wordmark.
export default function App() {
  const [mode, setMode] = useState("Ask");
  const [error, setError] = useState("");
  const [hasResult, setHasResult] = useState(false);
  const [bookToRemove, setBookToRemove] = useState(null);
  const viewRef = useRef(null);
  const fileInputRef = useRef(null);

  const library = useLibrary({
    onLeaveBook: () => viewRef.current?.clear(),
    onError: setError,
  });
  const { doc, uploading } = library;

  function goHome() {
    viewRef.current?.reset();
    setError("");
  }

  function changeMode(next) {
    setMode(next);
    setError("");
  }

  function confirmRemove() {
    setBookToRemove(null);
    library.remove(bookToRemove.id);
  }

  const View = VIEWS[mode];

  return (
    <div className="app">
      <AppHeader
        doc={doc}
        docs={library.docs}
        uploading={uploading}
        canReset={hasResult || Boolean(error)}
        fileInputRef={fileInputRef}
        onSelect={library.select}
        onUpload={library.upload}
        onRemove={() => setBookToRemove(doc)}
        onHome={goHome}
      />

      <main className="main">
        {!library.backendUp && (
          <p className="notice error">
            Can’t reach the server. Start the backend on port 8000, then reload.
          </p>
        )}
        {uploading && <IndexingBanner uploading={uploading} />}
        {library.isEmpty && <EmptyLibrary onAdd={() => fileInputRef.current?.click()} />}

        {doc && <ModeSwitch modes={Object.keys(VIEWS)} active={mode} onChange={changeMode} />}
        <View
          ref={viewRef}
          doc={doc}
          error={error}
          onError={setError}
          onHasResultChange={setHasResult}
        />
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
