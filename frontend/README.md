# Frontend — Ask the Book

The React + Vite web client. It has two modes: **Ask** (ask the book a question,
read and hear the answer as it is written, with sources) and **Practise** (the
book asks you, and checks your answer). It talks to the FastAPI backend over
HTTP (`src/api.js`) and records audio with the browser's `MediaRecorder`
(`src/hooks/useRecorder.js`).

For the full project — including the backend, architecture, and setup — see the
[root README](../README.md).

## Develop

```bash
npm install
npm run dev      # start the dev server (needs the backend running on :8000)
npm run build    # production build
npm run lint     # oxlint
npm test         # unit tests, run once (Vitest); no backend needed
```

The backend must be running for the app to work; see the
[Quickstart](../README.md#quickstart) in the root README.

## Structure

`App` is a thin shell: it owns the library and the active book, and shows one view
at a time. The other view stays on the page, hidden, so switching modes never
loses a conversation or a question. A view owns everything about its mode. State
and requests live in hooks; components only draw what they are given.

| Path | Responsibility |
|---|---|
| `src/App.jsx` | The shell, and the props every view receives. |
| `src/api.js` | The only file with URLs and message formats, including reading streamed answers. |
| `src/views/AskView.jsx` | Ask mode: question box, conversation, sources. |
| `src/views/PractiseView.jsx` | Practise mode: choose a chapter, answer, get feedback. |
| `src/hooks/useLibrary.js` | Books: list, active book, upload, removal, indexing progress. |
| `src/hooks/useConversation.js` | Turns of a conversation: streaming, follow-up history, stopping. |
| `src/hooks/usePractise.js` | One practice session: question, answer, verdict, override. |
| `src/hooks/useAudioPlayer.js` | Queue that plays audio clips one after another. |
| `src/hooks/useRecorder.js` | Microphone capture. |
| `src/hooks/useLatestRequest.js` | Aborts a request when a newer one starts or the view closes. |
| `src/components/` | Shared and Ask components, one per file. |
| `src/components/practise/` | Components only Practise uses. |
| `src/test/` | Stand-ins for browser audio and answer streams, used by the tests. |
| `src/App.css` | The "Bold Editorial" theme. |

Moving on (a new question, another book, or starting to record) aborts the
request in progress. What had arrived of the answer stays in the conversation,
unless the book changed, so a follow-up can still refer to it. Stop and switching
modes only silence the voice; the text and sources still arrive.

A book that finishes indexing does not replace the one being used: the page says
it is ready and offers to open it. If the backend is not running yet, the page
keeps trying every two seconds.

The tests replace `api.js` and the browser's audio with stand-ins, so they don't
cover a real microphone, real playback or the real backend.
