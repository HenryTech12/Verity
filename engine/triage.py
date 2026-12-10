"""Trained rumour sorter (Models and data tab, model 3).

    classify(text) -> (class, confidence)

Classes:
- process_question       "Abeg, I fit vote without PVC?"  -> matcher, then a card or C-000
- event_claim            "Materials arrived late in Ogun" -> C-000 (we can't confirm that)
- off_topic_or_partisan  "Which party go win?"            -> C-001 if partisan, otherwise C-000

It runs only on forwarded messages and Instagram tags, never on ordinary typed
or spoken questions. It never says whether anything is true or false: it only
decides whether a card may answer. When it is unsure (top class under 0.6) the
message is treated as an event claim, so the cautious answer wins.

Fallback: with no model file, every forward is treated as an event claim and gets
C-000 (the plan's rule: "treat forwards as event claims"). A forwarded question
only reaches an answer card once a sorter that passed its checks is shipped.

The model file is a pickle: only load the one this repository builds.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

DEFAULT_PATH = "models/rumour_sorter.joblib"
PROCESS = "process_question"
EVENT = "event_claim"
OFF_TOPIC = "off_topic_or_partisan"
CLASSES = (PROCESS, EVENT, OFF_TOPIC)
UNSURE_BELOW = 0.6


def route(label: str | None, confidence: float | None) -> str:
    """The class the pipeline acts on: unsure or unknown means event_claim."""
    if label not in CLASSES or confidence is None or confidence < UNSURE_BELOW:
        return EVENT
    return label


class RumourSorter:
    """Wraps a fitted scikit-learn pipeline that has predict_proba and classes_."""

    def __init__(self, pipeline):
        self.pipeline = pipeline
        self.labels = [str(c) for c in pipeline.classes_]
        unknown = set(self.labels) - set(CLASSES)
        if unknown:
            raise ValueError(f"model has unknown classes: {sorted(unknown)}")

    def classify(self, text: str) -> tuple[str | None, float | None]:
        text = " ".join((text or "").split())
        if not text:
            return None, None
        probs = self.pipeline.predict_proba([text])[0]
        best = int(probs.argmax())
        return self.labels[best], float(probs[best])

    def save(self, path: str | Path) -> None:
        import joblib

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self.pipeline, path)

    @classmethod
    def load(cls, path: str | Path) -> "RumourSorter":
        import joblib

        return cls(joblib.load(path))


_cache: dict[str, RumourSorter | None] = {}
_lock = threading.Lock()


def load_sorter(path: str | Path | None = DEFAULT_PATH) -> RumourSorter | None:
    """The sorter at `path`, or None when there is no usable model (the fallback)."""
    if not path:
        return None
    key = str(Path(path).resolve())
    with _lock:
        if key in _cache:
            return _cache[key]
        sorter = None
        if Path(path).is_file():
            try:
                sorter = RumourSorter.load(path)
            except Exception as exc:  # noqa: BLE001 - a bad model file must not stop the service
                print(f"triage: could not load {path}: {type(exc).__name__}: {exc}", file=sys.stderr)
        _cache[key] = sorter
        return sorter


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def classify(text: str, path: str | Path | None = DEFAULT_PATH) -> tuple[str | None, float | None]:
    """(class, confidence), or (None, None) when no model is available."""
    sorter = load_sorter(path)
    if sorter is None:
        return None, None
    return sorter.classify(text)
