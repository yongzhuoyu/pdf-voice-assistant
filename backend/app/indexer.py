"""
Indexer — builds the two search indexes the hybrid retriever fuses.

Why two indexes, not one:
  - DENSE (vector) search matches on *meaning*. "Did the king confess?" finds a
    passage about admitting to an affair even with no shared words. Great for
    paraphrase, weak on exact names/IDs.
  - BM25 (lexical) search matches on *words*. It nails rare proper nouns and
    exact phrases ("Irene Adler", "Boscombe Valley") that a dense model may
    blur. Weak on paraphrase.

They fail in opposite ways, so fusing them (done in retriever.py) beats either
alone. Both index the CONTEXTUALIZED text (situating sentence + chunk) so the
Contextual Retrieval benefit applies to both halves.

Chroma runs locally and persists to disk (no server). It only stores and
compares vectors; embedder.py produces them.
"""

from __future__ import annotations

import threading

import chromadb
from rank_bm25 import BM25Okapi

from app import config
from app.chunker import ChunkedBook, ChildChunk
from app.contextualizer import embedding_text
from app.embedder import Embedder, OnProgress, get_embedder

_DEFAULT_COLLECTION = "default_children"


_client_lock = threading.Lock()
_clients: dict[str, chromadb.ClientAPI] = {}


def chroma_client() -> chromadb.ClientAPI:
    """The one shared database client. Chroma fails if several threads open the
    same folder at once, as the first requests after startup would."""
    path = str(config.CHROMA_DIR)
    with _client_lock:
        if path not in _clients:
            _clients[path] = chromadb.PersistentClient(path=path)
        return _clients[path]


def index_model(document_id: str) -> str:
    """The name of the embedding model that built a book's index."""
    return _model_of(chroma_client().get_collection(_collection_name(document_id)))


def _model_of(collection: chromadb.Collection) -> str:
    # Indexes built before models were recorded all used the local one.
    return (collection.metadata or {}).get("embed_model", config.LOCAL_EMBED_MODEL)


def _collection_name(document_id: str | None) -> str:
    """Per-document Chroma collection. The original single book keeps its name."""
    return _DEFAULT_COLLECTION if document_id is None else f"doc_{document_id}"


def _tokenize(text: str) -> list[str]:
    """Simple lowercase word tokenizer for BM25."""
    import re
    return re.findall(r"[a-z0-9']+", text.lower())


class HybridIndex:
    """Holds the dense (Chroma) collection and the in-memory BM25 index."""

    def __init__(self, children: list[ChildChunk], document_id: str | None = None):
        self.children = children
        self.document_id = document_id
        self._collection_name = _collection_name(document_id)
        self.by_id = {c.id: c for c in children}
        # BM25 over the contextualized text, in child order.
        self._bm25_ids = [c.id for c in children]
        self._bm25 = BM25Okapi([_tokenize(embedding_text(c)) for c in children])
        # Both set in build_dense()/load_dense().
        self._collection = None
        self._embedder: Embedder | None = None

    # --- dense (Chroma) ---
    def build_dense(self, on_progress: OnProgress | None = None) -> None:
        self._embedder = get_embedder(config.EMBED_MODEL)
        documents = [embedding_text(c) for c in self.children]
        vectors = self._embedder.embed_passages(documents, on_progress)
        client = chroma_client()
        # Fresh collection each build so re-indexing is idempotent.
        try:
            client.delete_collection(self._collection_name)
        except Exception:
            pass
        coll = client.create_collection(
            self._collection_name,
            metadata={"hnsw:space": "cosine", "embed_model": config.EMBED_MODEL},
            embedding_function=None,
        )
        coll.add(
            ids=[c.id for c in self.children],
            embeddings=vectors,
            documents=documents,
            metadatas=[{
                "parent_id": c.parent_id,
                "chapter_index": c.chapter_index,
                "chapter_number": c.chapter_number,
                "chapter_title": c.chapter_title,
                "page": c.page,
            } for c in self.children],
        )
        self._collection = coll

    def load_dense(self) -> None:
        self._collection = chroma_client().get_collection(self._collection_name)
        # Vectors from different models can't be compared, so questions must use
        # the model that built this index.
        self._embedder = get_embedder(_model_of(self._collection))

    # --- queries (used by retriever.py) ---
    def dense_search(self, query: str, k: int) -> list[tuple[str, float]]:
        res = self._collection.query(
            query_embeddings=[self._embedder.embed_question(query)], n_results=k)
        ids = res["ids"][0]
        dists = res["distances"][0]
        # Return (id, similarity) — cosine distance → similarity.
        return [(i, 1.0 - d) for i, d in zip(ids, dists)]

    def bm25_search(self, query: str, k: int) -> list[tuple[str, float]]:
        scores = self._bm25.get_scores(_tokenize(query))
        # A zero score means no shared word. Keeping those would fill the list
        # with arbitrary passages, which rank fusion would then reward.
        matches = [(cid, score) for cid, score in zip(self._bm25_ids, scores) if score > 0]
        return sorted(matches, key=lambda x: x[1], reverse=True)[:k]


def build_index(
    chunked: ChunkedBook, document_id: str | None = None, on_progress: OnProgress | None = None
) -> HybridIndex:
    idx = HybridIndex(chunked.children, document_id=document_id)
    idx.build_dense(on_progress)
    return idx


def load_index(chunked: ChunkedBook, document_id: str | None = None) -> HybridIndex:
    idx = HybridIndex(chunked.children, document_id=document_id)
    idx.load_dense()
    return idx
