# 0012 — Stream the answer and speak it sentence by sentence

**Status:** Accepted
**Date:** 2027-01-01

## Context

`/voice` transcribes the question, writes the whole answer, turns the whole
answer into speech, and only then replies. That took 7–9 seconds in the last
end-to-end check, and the reader hears nothing until the end. Most of that wait
is unnecessary: the first sentence could be spoken while the rest is being
written.

## Decision

`POST /ask/stream` and `POST /voice/stream` send the reply as
[JSON Lines](https://jsonlines.org/): one JSON object per line, sent as soon as
it exists.

| Event | When |
|---|---|
| `transcript` | the spoken question is understood (voice only) |
| `searched_for` | a follow-up question was rewritten ([0013](./0013-follow-up-questions.md)) |
| `text` | each piece of the answer |
| `audio` | each sentence, numbered from 0 and always in order |
| `audio_error` | speech failed; the text continues |
| `done` | the finished answer, its scope and its citations |
| `error` | the reply failed after it had started |

- **One citation path.** Text is sent as it arrives, but the scope and citations
  come from the finished message, through the same code as `/ask`. The `done`
  answer is the one to keep: if Claude declines part-way, it replaces the text
  already shown.
- **The scope tag is held back.** Claude starts with `[ANSWERED]` or
  `[NOT_IN_BOOK]`, which can arrive in parts. Nothing is sent until the text can
  no longer be the start of a tag.
- **A sentence ends when the next one begins.** A full stop alone is not enough:
  it could belong to "e.g." or "3.12". A sentence under 20 characters joins the
  next, because "Yes." sounds clipped on its own.
- **Three sentences are synthesised at a time**, in a queue read from the front.
  A later sentence that finishes first waits its turn.
- **After one speech failure the answer continues as text only.** Leaving out a
  sentence could change what the answer says.
- **Early failures are still HTTP errors.** A status code is sent before the
  body, so the server produces the first event before it replies. A bad upload or
  an unprepared book gets its usual status. So does a Claude failure on a typed
  question; on a spoken one the transcript has already gone out, so it is an
  `error` event, like anything else that fails later.
- **Hanging up stops the work.** When the client disconnects, the connection to
  Claude is closed and sentences still waiting for speech are dropped.

## Alternatives rejected

- **WebSockets.** They let both sides talk at any time. Here the client sends
  one request and then only listens, so a normal response is enough, and it
  keeps status codes, file uploads and CORS as they are.
- **Server-Sent Events.** They suit this one-way flow, but the browser's
  [`EventSource`](https://developer.mozilla.org/en-US/docs/Web/API/EventSource)
  can only make GET requests without a body, and we upload a recording. Without
  `EventSource`, the format adds nothing to one JSON object per line.
- **FastAPI's own [JSON Lines support](https://fastapi.tiangolo.com/tutorial/stream-json-lines/)**,
  where the route yields objects. It sends the 200 before the route's code runs,
  so a rejected key could not be a 502.
- **Async code throughout.** It would stop sooner when the client hangs up, but
  would need second versions of the Deepgram and Claude calls. The rest of the
  backend is ordinary blocking code in threads.
- **Streaming audio within a sentence.** It could start a little sooner, but the
  browser would have to join partial MP3 data. Whole sentences are simple clips
  to queue.

## Consequences

- Speech can start once the first sentence is written and synthesised, however
  long the answer is.
- **Measured** with `backend/scripts/measure_voice_latency.py` on a running server
  (seconds after sending the recording; median of 2 runs, 2027-01-01):

  | | transcript | first text | first audio | everything |
  |---|---|---|---|---|
  | `/voice/stream` | 1.5 | 4.0 | 6.0 | 8.4 |
  | `/voice` | – | – | – | 9.2 |

  So the reader hears something about 3 seconds sooner. Two runs show the size
  of the gain, not an exact figure.
- Base64 makes the audio a third larger. For short clips that is acceptable, and
  it keeps text and audio in one ordered stream.
- Finished audio is sent when the next piece of text arrives, or once the text
  is complete. If Claude pauses in between, that clip waits with it.
- A disconnect is acted on when the step in progress returns. If Claude is still
  thinking, that is its first word. Up to three sentences already with Deepgram
  are finished and thrown away.
- Sentence rules are for English and can be wrong: an abbreviation not on the
  list makes a short pause, and a sentence that starts in lower case ("git log
  shows…") is spoken together with the one before.
- `/ask` and `/voice` stay until the frontend no longer needs them. *(Update,
  2027-01-01: it no longer does, so both are gone, and the `/voice` timing above
  can't be repeated with the current code.)*
