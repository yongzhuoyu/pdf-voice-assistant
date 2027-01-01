"""Makes each book searchable in two ways: by meaning (vectors in Chroma) and by
keyword (BM25). retriever.py combines the two (ADR 0004)."""

from __future__ import annotations

import re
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
    return re.findall(r"[a-z0-9']+", text.lower())


class HybridIndex:
    """One book's two search indexes: Chroma on disk, BM25 in memory."""

    def __init__(self, children: list[ChildChunk], document_id: str | None = None):
        self.children = children
        self.document_id = document_id
        self._collection_name = _collection_name(document_id)
        self.by_id = {c.id: c for c in children}
        # BM25 knows passages only by position, so keep their ids in the same order.
        self._bm25_ids = [c.id for c in children]
        self._bm25 = BM25Okapi([_tokenize(embedding_text(c)) for c in children])
        # Set by build_dense() or load_dense().
        self._collection = None
        self._embedder: Embedder | None = None

    def build_dense(self, on_progress: OnProgress | None = None) -> None:
        self._embedder = get_embedder(config.EMBED_MODEL)
        documents = [embedding_text(c) for c in self.children]
        vectors = self._embedder.embed_passages(documents, on_progress)
        client = chroma_client()
        # Replace any earlier index, now that the new vectors are safely in hand.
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

    def dense_search(self, query: str, k: int) -> list[tuple[str, float]]:
        """The k passages closest in meaning, as (id, similarity), best first."""
        res = self._collection.query(
            query_embeddings=[self._embedder.embed_question(query)], n_results=k)
        ids = res["ids"][0]
        dists = res["distances"][0]
        # Chroma returns distance, where 0 means identical.
        return [(i, 1.0 - d) for i, d in zip(ids, dists)]

    def bm25_search(self, query: str, k: int) -> list[tuple[str, float]]:
        """Up to k passages sharing words with the query, as (id, score), best first."""
        scores = self._bm25.get_scores(_tokenize(query))
        # A zero score means no shared word. Keeping those would fill the list
        # with arbitrary passages, which rank fusion would then reward.
        matches = [(cid, score) for cid, score in zip(self._bm25_ids, scores) if score > 0]
        return sorted(matches, key=lambda x: x[1], reverse=True)[:k]


def build_index(
    chunked: ChunkedBook, document_id: str | None = None, on_progress: OnProgress | None = None
) -> HybridIndex:
    """Embed every passage and save the vectors. Slow, and calls Gemini."""
    idx = HybridIndex(chunked.children, document_id=document_id)
    idx.build_dense(on_progress)
    return idx


def load_index(chunked: ChunkedBook, document_id: str | None = None) -> HybridIndex:
    """Open an index built earlier."""
    idx = HybridIndex(chunked.children, document_id=document_id)
    idx.load_dense()
    return idx
