"""Every model name, limit and tuning knob, plus the API keys from backend/.env."""

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")  # does nothing if the file is absent

# --- Paths (generated at run time and gitignored) ---
DATA_DIR = BACKEND_DIR / "data"
CHROMA_DIR = DATA_DIR / "chroma"

# --- Limits ---
MAX_UPLOAD_MB = 50
MAX_UPLOAD_PAGES = 600   # every page costs Claude calls to index
MAX_AUDIO_MB = 10        # a spoken question is well under 1 MB

# Seconds to wait for Claude or Gemini while a reader waits for an answer.
ANSWER_TIMEOUT = 60

# --- Keys ---
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# --- Models ---
# Writes the cited answer. Its thinking counts towards the token limit, so leave
# plenty of room above the answer itself.
ANSWER_MODEL = "claude-opus-5-6"
ANSWER_MAX_TOKENS = 4096
# Writes the context sentences, one call per child chunk, so use a cheap model.
# Also writes the starter questions.
CONTEXT_MODEL = "claude-haiku-4-5"
CONTEXT_CONCURRENCY = 25  # calls at once; raise it if your rate limit allows
# Reranks the candidates. Runs locally, so it costs nothing per question.
RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"

# --- Follow-up questions (rewritten by CONTEXT_MODEL before the search) ---
HISTORY_TURNS = 3      # earlier questions the rewrite sees
HISTORY_CHARS = 1500   # of each earlier question and answer; most answers fit
REWRITE_TIMEOUT = 5    # seconds; after that the question is searched as asked

# --- Embeddings (meaning search) ---
# Set EMBED_MODEL to LOCAL_EMBED_MODEL to run without Gemini. Each index records
# the model that built it, so a change affects only books indexed afterwards
# (scripts/reembed.py converts the existing ones).
LOCAL_EMBED_MODEL = "all-MiniLM-L6-v2"
EMBED_MODEL = os.getenv("EMBED_MODEL", "gemini-embedding-001")

# --- Voice (Deepgram) ---
ASR_MODEL = "nova-2"           # speech to text
TTS_MODEL = "aura-asteria-en"  # text to speech
TTS_CONCURRENCY = 3            # sentences of one answer spoken at the same time

# --- Chunking (parent-child) ---
CHILD_CHUNK_TOKENS = 300    # small, so a search match is precise
PARENT_CHUNK_TOKENS = 1200  # larger, so the answer model sees the surroundings

# --- Retrieval ---
DENSE_TOP_K = 20   # candidates from vector search
BM25_TOP_K = 20    # candidates from lexical search
RRF_K = 60         # Reciprocal Rank Fusion constant; 60 is the usual value
RERANK_TOP_K = 20  # fused candidates the reranker scores
FINAL_TOP_K = 5    # passages handed to the answer model

# --- Practise mode ---
MIN_PRACTISE_WORDS = 80  # shorter passages (most are ~230 words) hold too little to ask about
MAX_ANSWER_CHARS = 5000  # about five minutes of speech
# Days until a passage is asked about again, for boxes 1 to 5.
REVIEW_GAPS_DAYS = [1, 3, 7, 14, 30]


class MissingKeyError(RuntimeError):
    """An API key is not configured; the message says how to fix it."""


def require_anthropic_key() -> str:
    """The Anthropic key; raises MissingKeyError if it is not set."""
    if not ANTHROPIC_API_KEY:
        raise MissingKeyError(
            "ANTHROPIC_API_KEY is not set. Add it to backend/.env "
            "(see .env.example). Get a key at https://console.anthropic.com/."
        )
    return ANTHROPIC_API_KEY


def require_deepgram_key() -> str:
    """The Deepgram key; raises MissingKeyError if it is not set."""
    if not DEEPGRAM_API_KEY:
        raise MissingKeyError(
            "DEEPGRAM_API_KEY is not set. Add it to backend/.env "
            "(see .env.example). Get a key at https://console.deepgram.com/."
        )
    return DEEPGRAM_API_KEY


def require_gemini_key() -> str:
    """The Gemini key; raises MissingKeyError if it is not set."""
    if not GEMINI_API_KEY:
        raise MissingKeyError(
            "GEMINI_API_KEY is not set. Add it to backend/.env "
            "(see .env.example). Get a key at https://aistudio.google.com/apikey."
        )
    return GEMINI_API_KEY
