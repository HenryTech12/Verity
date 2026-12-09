"""tests/dev_router.csv: labelled examples for writing and checking the router prompt."""

import csv
from pathlib import Path

from engine.normalize import load_variants, normalize
from engine.router import AREAS, KINDS

ROOT = Path(__file__).resolve().parents[1]


def test_dev_router_examples_are_valid_and_never_from_the_test_set():
    with open(ROOT / "tests" / "dev_router.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) >= 30
    assert list(rows[0]) == ["text", "kind", "area", "two_questions"]
    for row in rows:
        assert row["kind"] in KINDS and row["area"] in AREAS, row
        assert row["two_questions"] in ("true", "false"), row
    assert {row["kind"] for row in rows} == set(KINDS)
    variants = load_variants(ROOT / "data" / "spelling_variants.csv")
    test_set = ROOT / "eval" / "test_set.csv"
    if test_set.exists():
        with open(test_set, newline="", encoding="utf-8") as f:
            frozen = {normalize(r["text"], variants) for r in csv.DictReader(f)}
        assert not [r["text"] for r in rows if normalize(r["text"], variants) in frozen]
