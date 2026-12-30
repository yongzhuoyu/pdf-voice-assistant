"""Rebuild every book's search index with the current config.EMBED_MODEL.

Reuses the saved passages and their context sentences, so it makes no Claude
calls, and skips books already on that model. Gemini's free tier allows 1,000
passages a day, so two large books may need two days: just run it again.
Restart the server afterwards: it caches open indexes.

Run:  python scripts/reembed.py
"""

import sys
from pathlib import Path

# Make `app` importable when run as a script from backend/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, library
from app.indexer import build_index, index_model


def main() -> None:
    for record in library.list_documents():
        if record.status != library.STATUS_READY:
            continue
        if index_model(record.id) == config.EMBED_MODEL:
            print(f"{record.title}: already uses {config.EMBED_MODEL}")
            continue
        chunked = library.load_chunks(library.DOCS_DIR / record.id / "chunks.json")
        print(f"{record.title} -> {config.EMBED_MODEL}")
        build_index(chunked, document_id=record.id,
                    on_progress=lambda done, total: print(f"  {done}/{total} passages", flush=True))


if __name__ == "__main__":
    main()
