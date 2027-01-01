"""Time a spoken question through /voice/stream and /voice on a running server.

Run:  python scripts/measure_voice_latency.py question.wav --runs 5
Each run asks the question twice, which uses Claude, Gemini and Deepgram credit.
"""

import argparse
import json
import statistics
import time
from pathlib import Path

import httpx

TIMEOUT = httpx.Timeout(120.0)


def time_stream(url: str, audio: bytes, doc_id: str) -> dict[str, float]:
    """Seconds until the first event of each type."""
    times: dict[str, float] = {}
    began = time.perf_counter()
    with httpx.stream("POST", f"{url}/voice/stream", timeout=TIMEOUT, data={"doc_id": doc_id},
                      files={"audio": ("question.wav", audio, "audio/wav")}) as response:
        if response.is_error:
            raise SystemExit(f"/voice/stream: {response.status_code} {response.read().decode()}")
        for line in response.iter_lines():
            event = json.loads(line)
            if event["type"] in ("error", "audio_error"):
                raise SystemExit(f"/voice/stream: {event['detail']}")
            times.setdefault(event["type"], time.perf_counter() - began)
    return times


def time_voice(url: str, audio: bytes, doc_id: str) -> float:
    began = time.perf_counter()
    response = httpx.post(f"{url}/voice", timeout=TIMEOUT, data={"doc_id": doc_id},
                          files={"audio": ("question.wav", audio, "audio/wav")})
    if response.is_error or response.json()["audio_error"]:
        raise SystemExit(f"/voice: {response.status_code} {response.text[:300]}")
    return time.perf_counter() - began


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("wav", type=Path, help="a recording of one question")
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--doc-id", help="the book to ask (default: the most recent)")
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    audio = args.wav.read_bytes()

    # Loads the book's index, so the first run is not slower than the others.
    book = httpx.get(f"{args.url}/document", timeout=TIMEOUT,
                     params={"doc_id": args.doc_id} if args.doc_id else {})
    if book.is_error or not book.json()["id"]:
        raise SystemExit(f"No book to ask: {book.text}")
    doc_id = book.json()["id"]

    columns = ["transcript", "text", "audio", "done", "/voice"]
    runs = []
    print("Seconds to the first event of each type, and to the whole /voice reply")
    print("run     " + "".join(f"{name:>12}" for name in columns))
    for number in range(1, args.runs + 1):
        times = time_stream(args.url, audio, doc_id)
        times["/voice"] = time_voice(args.url, audio, doc_id)
        runs.append(times)
        print(f"{number:<8}" + "".join(f"{times[name]:>12.2f}" for name in columns))
    medians = (statistics.median(run[name] for run in runs) for name in columns)
    print("median  " + "".join(f"{seconds:>12.2f}" for seconds in medians))


if __name__ == "__main__":
    main()
