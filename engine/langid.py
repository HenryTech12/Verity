"""Trained text language detector (Models and data tab, model 2).

    detect(text) -> (lang, confidence)

Character 1-5-gram TF-IDF with logistic regression, trained by
training/train_langid.py on Eng-PidginEdu, Wikipedia (Yoruba, Hausa, Igbo), the
organisers' FAQ and our own cards (FLORES+ is used only to test it), and saved as models/langid.joblib. It only says which language
a message is in; it never writes anything a user sees.

Fallback: when the model file is missing (or fails to load), detect() returns
(None, None) and every live language competes in the matcher, as before the
model existed.

The model file is a pickle: only load the one this repository builds, never a
file someone sends you.
"""

from __future__ import annotations

import sys
import threading
import unicodedata
from pathlib import Path

from engine import LANGS

DEFAULT_PATH = "models/langid.joblib"


def prepare(text: str) -> str:
    """What the model sees: NFC, lowercase, squashed spaces. Tone marks are kept
    (they help tell Yoruba apart); the training data also has copies without them."""
    text = unicodedata.normalize("NFC", text or "").lower()
    return " ".join(text.split())


class LanguageDetector:
    """Wraps a fitted scikit-learn pipeline that has predict_proba and classes_."""

    def __init__(self, pipeline):
        self.pipeline = pipeline
        self.labels = [str(c) for c in pipeline.classes_]
        unknown = set(self.labels) - set(LANGS)
        if unknown:
            raise ValueError(f"model has unknown language labels: {sorted(unknown)}")

    def detect(self, text: str) -> tuple[str | None, float | None]:
        prepared = prepare(text)
        if not prepared:
            return None, None
        probs = self.pipeline.predict_proba([prepared])[0]
        best = int(probs.argmax())
        return self.labels[best], float(probs[best])

    def save(self, path: str | Path) -> None:
        import joblib

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self.pipeline, path)

    @classmethod
    def load(cls, path: str | Path) -> "LanguageDetector":
        import joblib

        return cls(joblib.load(path))


_cache: dict[str, LanguageDetector | None] = {}
_lock = threading.Lock()


def load_detector(path: str | Path | None = DEFAULT_PATH) -> LanguageDetector | None:
    """The detector at `path`, or None when there is no usable model (the fallback)."""
    if not path:
        return None
    key = str(Path(path).resolve())
    with _lock:
        if key in _cache:
            return _cache[key]
        detector = None
        if Path(path).is_file():
            try:
                detector = LanguageDetector.load(path)
            except Exception as exc:  # noqa: BLE001 - a bad model file must not stop the service
                print(f"langid: could not load {path}: {type(exc).__name__}: {exc}", file=sys.stderr)
        _cache[key] = detector
        return detector


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def detect(text: str, path: str | Path | None = DEFAULT_PATH) -> tuple[str | None, float | None]:
    """(lang, confidence), or (None, None) when no model is available."""
    detector = load_detector(path)
    if detector is None:
        return None, None
    return detector.detect(text)
