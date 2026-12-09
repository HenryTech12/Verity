"""Helpers shared by the training scripts (Models and data tab).

Rules these scripts follow:
- The frozen test set (eval/test_set.csv) never trains or tunes anything.
- Split before training, and split by source group: paraphrases of one card,
  translations of one sentence, claims with one claim_id stay on one side.
- Fixed seed, and every run writes its scores to eval/results/.
"""

from __future__ import annotations

import csv
import json
import random
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SEED = 13
FAQ_PATH = ROOT / "data/synthetic/voter_info_faq_multilingual.csv"
CLAIMS_PATH = ROOT / "data/synthetic/misinformation_claims_synthetic.jsonl"
CARDS_PATH = ROOT / "data/cards/cards.json"
EXTERNAL = ROOT / "data/external"
RESULTS = ROOT / "eval/results"


def split_by_group(items: list[dict], held_out: float = 0.1, seed: int = SEED, key: str = "group"):
    """Deterministic split where every item with the same group lands on the same side."""
    groups = sorted({it[key] for it in items})
    rng = random.Random(seed)
    rng.shuffle(groups)
    n_test = max(1, round(len(groups) * held_out)) if len(groups) > 1 else 0
    test_groups = set(groups[:n_test])
    train = [it for it in items if it[key] not in test_groups]
    test = [it for it in items if it[key] in test_groups]
    return train, test


def strip_marks(text: str) -> str:
    """Remove tone marks and other combining accents (Yoruba without tone marks)."""
    return unicodedata.normalize(
        "NFC", "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    )


def read_cards(path: Path = CARDS_PATH) -> list[dict]:
    if not Path(path).is_file():
        return []
    cards = json.loads(Path(path).read_text(encoding="utf-8"))
    return list(cards.values()) if isinstance(cards, dict) else cards


def read_faq(path: Path = FAQ_PATH) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def read_claims(path: Path = CLAIMS_PATH) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_report(name: str, report: dict) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = RESULTS / f"{name}_{stamp}.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
