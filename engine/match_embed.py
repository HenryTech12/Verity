"""Matcher v1: multilingual sentence embeddings (owner: Muiz, with Henry).

Same interface as engine.match.Matcher (see its docstring), chosen with MATCHER=embed:

    EmbeddingMatcher(store, langs=LANGS, variants=None, exclude=None)
    .languages -> list[str]
    .best(text, lang=None, langs=None) -> Match | None

It turns every card question and paraphrase into a vector with a pre-trained
multilingual sentence model, and returns the card whose text has the highest
cosine similarity to the user's question. Like v0 it only ranks cards: it never
writes text, it never indexes C-000, and the refusal threshold is applied in
engine.reply. Scores are cosine similarities clipped to 0.0-1.0; they sit on a
different scale from TF-IDF, so run scripts/choose_threshold.py --matcher embed
before switching MATCHER.

EMBED_MODEL picks the model (environment or .env); the default is
intfloat/multilingual-e5-small. Needs `pip install sentence-transformers`
(it pulls in PyTorch). The model downloads once from Hugging Face on first use.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

import numpy as np

from engine import LANGS
from engine.cards import CardStore
from engine.match import Match
from engine.normalize import normalize

DEFAULT_MODEL = "intfloat/multilingual-e5-small"
BATCH_SIZE = 64

_lock = threading.Lock()
_encoders: dict[str, object] = {}
_vectors: dict[tuple[str, str], np.ndarray] = {}  # (model, text) -> unit vector


def model_name() -> str:
    """EMBED_MODEL from the environment, then .env, then the default."""
    name = os.getenv("EMBED_MODEL")
    if not name and Path(".env").is_file():
        try:
            from dotenv import dotenv_values

            name = dotenv_values(".env").get("EMBED_MODEL")
        except Exception:  # noqa: BLE001 - a bad .env must not stop the matcher
            name = None
    return (name or DEFAULT_MODEL).strip()


def _prefix(name: str) -> str:
    """E5 models expect a "query: " prefix; for a symmetric task both sides get it."""
    return "query: " if "e5" in name.lower() else ""


def _load_encoder(name: str):  # replaced by a fake in the tests
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        from engine.config import ConfigError

        raise ConfigError(
            "MATCHER=embed needs sentence-transformers (pip install sentence-transformers), "
            "which is not installed. Use MATCHER=tfidf."
        ) from exc
    return SentenceTransformer(name, device="cpu")


def get_encoder(name: str):
    with _lock:
        if name not in _encoders:
            _encoders[name] = _load_encoder(name)
        return _encoders[name]


def clear_cache() -> None:
    with _lock:
        _encoders.clear()
        _vectors.clear()


def _encode(texts: list[str], name: str) -> np.ndarray:
    """Unit vectors for `texts`, computed now and not kept."""
    encoder = get_encoder(name)
    prefix = _prefix(name)
    vecs = np.asarray(
        encoder.encode([prefix + t for t in texts], batch_size=BATCH_SIZE,
                       normalize_embeddings=True, show_progress_bar=False),
        dtype=np.float32,
    )
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs / np.where(norms == 0, 1.0, norms)


def embed(texts: list[str], name: str) -> np.ndarray:
    """Unit vectors for card texts (one row each), computed once per (model, text).

    Only card texts go through here. A user's question is encoded with _encode and
    never cached, so message text is not kept in memory after the reply.
    """
    missing = sorted({t for t in texts if (name, t) not in _vectors})
    if missing:
        vecs = _encode(missing, name)
        with _lock:
            for t, v in zip(missing, vecs):
                _vectors[(name, t)] = v
    return np.vstack([_vectors[(name, t)] for t in texts])


class _Index:
    def __init__(self, texts: list[str], card_ids: list[str], name: str):
        self.texts = texts
        self.card_ids = card_ids
        self.matrix = embed(texts, name)

    def best(self, query_vec: np.ndarray) -> tuple[str, float, str]:
        scores = self.matrix @ query_vec
        i = int(np.argmax(scores))
        return self.card_ids[i], float(np.clip(scores[i], 0.0, 1.0)), self.texts[i]


class EmbeddingMatcher:
    def __init__(self, store: CardStore, langs=LANGS, variants: dict | None = None, exclude: set | None = None,
                 model: str | None = None):
        self.variants = variants or {}
        self.model = model or model_name()
        exclude = exclude or set()
        self.indexes: dict[str, _Index] = {}
        for lang in langs:
            texts: list[str] = []
            ids: list[str] = []
            seen: set[tuple[str, str]] = set()
            for card, entry in store.usable_entries(lang):
                if card.kind == "cant_confirm":
                    continue
                for raw in entry.texts:
                    text = normalize(raw, self.variants)
                    if not text or (card.card_id, lang, text) in exclude or (card.card_id, text) in seen:
                        continue
                    seen.add((card.card_id, text))
                    texts.append(text)
                    ids.append(card.card_id)
            if texts:
                self.indexes[lang] = _Index(texts, ids, self.model)

    @property
    def languages(self) -> list[str]:
        return list(self.indexes)

    def best(self, text: str, lang: str | None = None, langs=None) -> Match | None:
        query = normalize(text or "", self.variants)
        if not query:
            return None
        if lang is not None:
            candidates = [lang]
        elif langs is not None:
            candidates = list(langs)
        else:
            candidates = list(self.indexes)
        candidates = [c for c in candidates if c in self.indexes]
        if not candidates:
            return None
        # Card texts are cached; a user's question is not (privacy, and memory would grow).
        cached = _vectors.get((self.model, query))
        qvec = cached if cached is not None else _encode([query], self.model)[0]
        best: Match | None = None
        for candidate in candidates:
            card_id, score, matched = self.indexes[candidate].best(qvec)
            if best is None or score > best.score:
                best = Match(card_id, candidate, score, matched)
        return best
