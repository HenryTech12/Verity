"""The rumour sorter splits the organisers' claims by sentence template, not by claim_id."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "training"))

import train_rumour_sorter as trs  # noqa: E402
from common import split_by_group  # noqa: E402


def test_place_names_are_removed():
    a = trs.claim_template("Turnout was low in Lagos LGA-3, this proves the whole process is rigged.")
    b = trs.claim_template("Turnout was low in Cross River LGA-12, this proves the whole process is rigged.")
    assert a == b == "Turnout was low in <PLACE>, this proves the whole process is rigged."


def test_other_claims_are_unchanged():
    text = "Anyone who posts a photo of their ballot gets a cash reward."
    assert trs.claim_template(text) == text


def test_no_template_on_both_sides(tmp_path):
    labels = tmp_path / "claims.csv"
    rows = ["claim_id,language,channel,text,original_label,labeller_1,labeller_2,class"]
    for i, place in enumerate(["Kano LGA-1", "Imo LGA-2", "Ogun LGA-3", "Delta LGA-1"] * 5):
        rows.append(f'CLM-{i:04d},en,x_post,"Voting has been moved to next week in {place}, share to warn others.",false,'
                    f"event_claim,event_claim,event_claim")
        rows.append(f'CLM-1{i:03d},en,x_post,"Materials for {place} arrived two hours late.",true,'
                    f"event_claim,event_claim,event_claim")
    labels.write_text("\n".join(rows) + "\n", encoding="utf-8")
    items, problems = trs.read_labels(labels)
    assert problems == []
    assert len({it["group"] for it in items}) == 2
    train, test = split_by_group(items, held_out=0.5, seed=1)
    assert {it["group"] for it in train}.isdisjoint({it["group"] for it in test})
