"""Matcher v1 (engine/match_embed.py) and scripts/compare_matchers.py.

A small fake sentence model stands in for the real one, so these tests need
no download and no PyTorch."""

import csv
import importlib.util
import zlib
from pathlib import Path

import numpy as np
import pytest

from engine import match_embed
from engine.cards import CardStore, parse_cards
from engine.match import Match, build_matcher
from engine.match_embed import EmbeddingMatcher
from engine.normalize import normalize

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("compare_matchers", ROOT / "scripts" / "compare_matchers.py")
compare = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(compare)


class FakeEncoder:
    """Hashed character trigrams: texts sharing words get similar vectors."""

    def __init__(self):
        self.calls = []

    def encode(self, texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False):
        self.calls.append(list(texts))
        out = np.zeros((len(texts), 512), dtype=np.float32)
        for i, t in enumerate(texts):
            t = f"  {t.lower()}  "
            for j in range(len(t) - 2):
                out[i, zlib.crc32(t[j:j + 3].encode()) % 512] += 1
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


@pytest.fixture
def fake(monkeypatch):
    enc = FakeEncoder()
    match_embed.clear_cache()
    monkeypatch.setattr(match_embed, "_load_encoder", lambda name: enc)
    monkeypatch.setenv("EMBED_MODEL", "fake-model")
    yield enc
    match_embed.clear_cache()


def entry(q, paras=(), answer="An answer."):
    return {"question": q, "paraphrases": list(paras), "answer": answer, "status": "live"}


SRC = {"title": "INEC guide", "section": "1"}
CARDS = [
    {"card_id": "C-000", "kind": "cant_confirm", "source": {}, "langs": {"en": entry("", answer="We can't confirm that.")}},
    {"card_id": "C-001", "kind": "not_our_area", "source": {},
     "langs": {"en": entry("Who should I vote for?", ["Which party is best?"]),
               "pcm": entry("Who I go vote for?", ["Which party better pass?"])}},
    {"card_id": "C-101", "kind": "answer", "source": SRC,
     "langs": {"en": entry("Can I vote without a PVC?", ["Do I need a PVC to vote?", "Is PVC required for voting?"]),
               "pcm": entry("I fit vote if I no get PVC?", ["Person wey no get PVC fit vote?"])}},
    {"card_id": "C-102", "kind": "answer", "source": SRC,
     "langs": {"en": entry("What time do polling units open?", ["When does voting start?", "What time does the polling unit open?"]),
               "pcm": entry("Wetin time polling unit dey open?", ["Which time voting go start?"])}},
]


@pytest.fixture
def store():
    return CardStore(parse_cards(CARDS))


def test_same_interface_and_scores_in_range(fake, store):
    m = EmbeddingMatcher(store)
    assert set(m.languages) == {"en", "pcm"}
    got = m.best("Can I vote without a PVC?")
    assert isinstance(got, Match) and got.card_id == "C-101" and got.lang == "en"
    assert 0.99 <= got.score <= 1.0
    assert 0.0 <= m.best("Price of rice in the market").score <= 1.0
    assert m.best("Wetin time polling unit dey open?").lang == "pcm"


def test_lang_and_langs_restrict_the_search(fake, store):
    m = EmbeddingMatcher(store)
    assert m.best("Can I vote without a PVC?", lang="pcm").lang == "pcm"
    assert m.best("Can I vote without a PVC?", langs=["pcm"]).lang == "pcm"
    assert m.best("Can I vote without a PVC?", lang="yo") is None  # no Yoruba cards


def test_c000_never_indexed(fake, store):
    m = EmbeddingMatcher(store)
    for index in m.indexes.values():
        assert "C-000" not in index.card_ids
    assert "C-001" in m.indexes["en"].card_ids


def test_exclude_removes_exactly_one_text(fake, store):
    key = ("C-101", "en", normalize("Do I need a PVC to vote?"))
    m = EmbeddingMatcher(store, exclude={key})
    assert "do i need a pvc to vote" not in m.indexes["en"].texts
    assert "is pvc required for voting" in m.indexes["en"].texts


def test_empty_input(fake, store):
    m = EmbeddingMatcher(store)
    assert m.best("") is None and m.best("  ?! ") is None


def test_vectors_are_cached_across_matchers(fake, store):
    EmbeddingMatcher(store)
    before = sum(len(c) for c in fake.calls)
    EmbeddingMatcher(store, exclude={("C-101", "en", "can i vote without a pvc")})
    assert sum(len(c) for c in fake.calls) == before  # threshold script builds one per paraphrase


def test_e5_models_get_the_query_prefix(fake, store):
    EmbeddingMatcher(store, model="intfloat/multilingual-e5-small")
    assert all(t.startswith("query: ") for t in fake.calls[-1])
    EmbeddingMatcher(store, model="sentence-transformers/LaBSE")
    assert not any(t.startswith("query: ") for t in fake.calls[-1])


def test_build_matcher_embed(fake, store):
    m = build_matcher("embed", store)
    assert isinstance(m, EmbeddingMatcher) and m.model == "fake-model"


def test_model_name_default(monkeypatch, tmp_path):
    monkeypatch.delenv("EMBED_MODEL", raising=False)
    monkeypatch.chdir(tmp_path)
    assert match_embed.model_name() == match_embed.DEFAULT_MODEL


# -- scripts/compare_matchers.py ---------------------------------------------------

def test_compare_reports_tfidf_and_embed(fake, store, tmp_path):
    off = ["What is the price of rice?", "Tell me a joke", "Weather in Lagos tomorrow"]
    for kind, model in (("tfidf", None), ("embed", "fake-model")):
        r = compare.compare_one(kind, model, store, {}, off)
        assert r["held_out_paraphrases"] == 8
        assert 0 <= r["top1_pct"] <= 100 and set(r["top1_by_lang"]) == {"en", "pcm"}
        assert 0 < r["threshold"] <= 1.01
        assert r["wrong_answers_at_threshold"] >= 0


def test_final_test_outcomes(fake, store):
    m = EmbeddingMatcher(store)
    rows = [
        {"lang": "en", "text": "Can I vote without a PVC?", "expected_card": "C-101"},
        {"lang": "en", "text": "Can I vote without a PVC?", "expected_card": "C-102"},
        {"lang": "en", "text": "Who should I vote for?", "expected_card": "C-001"},
        {"lang": "pcm", "text": "Price of garri for market", "expected_card": "C-000"},
    ]
    out = compare.final_test(m, rows, threshold=0.9)
    assert out["en"] == {"correct": 1, "wrong": 1, "refused": 1}
    assert out["pcm"] == {"refused": 1}


def test_user_questions_are_not_cached(fake, store):
    """A user's question is encoded for the reply and not kept in memory."""
    m = EmbeddingMatcher(store)
    before = dict(match_embed._vectors)
    question = "my name is Ada and I lost my PVC, can I still vote?"
    assert m.best(question) is not None
    assert match_embed._vectors == before
    assert all(normalize(question) != text for (_, text) in match_embed._vectors)


def test_card_texts_asked_as_questions_reuse_the_cache(fake, store):
    """choose_threshold's hold-one-out asks card paraphrases: those hit the cache."""
    m = EmbeddingMatcher(store)
    calls = len(fake.calls)
    assert m.best("Do I need a PVC to vote?").card_id == "C-101"
    assert len(fake.calls) == calls
