"""Rumour sorter: routing rules, the pipeline, and the training script."""

import csv
import importlib.util
from pathlib import Path

import pytest

from engine import triage
from engine.service import Verity

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("train_rumour_sorter", ROOT / "training" / "train_rumour_sorter.py")
trs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(trs)


class FixedSorter:
    def __init__(self, label, conf):
        self.label, self.conf, self.seen = label, conf, []

    def classify(self, text):
        self.seen.append(text)
        return self.label, self.conf


@pytest.fixture
def verity_with(settings):
    def make(sorter):
        v = Verity(settings.with_overrides(triage_model="off", langid_model="off"))
        v.sorter = sorter
        return v

    return make


@pytest.mark.parametrize("label, conf, routed", [
    ("process_question", 0.9, "process_question"),
    ("process_question", 0.59, "event_claim"),       # unsure: the cautious answer wins
    ("off_topic_or_partisan", 0.8, "off_topic_or_partisan"),
    ("event_claim", 0.7, "event_claim"),
    (None, None, "event_claim"),
    ("true", 0.99, "event_claim"),                   # never a verdict class
])
def test_route(label, conf, routed):
    assert triage.route(label, conf) == routed


def test_event_claim_forward_gets_c000_never_a_card(verity_with):
    v = verity_with(FixedSorter("event_claim", 0.9))
    reply = v.ask("Can I vote without a PVC?", forwarded=True)  # would match C-901 otherwise
    assert reply.card_id == "C-000" and reply.type == "cant_confirm" and reply.refused
    for word in ("false", "fake", "lie"):
        assert word not in reply.text.lower()


def test_process_question_forward_gets_rumour_wording(verity_with):
    v = verity_with(FixedSorter("process_question", 0.9))
    reply = v.ask("Can I vote without a PVC?", forwarded=True)
    assert reply.type == "rumour" and reply.card_id == "C-901"


def test_partisan_forward_gets_c001_other_off_topic_gets_c000(verity_with):
    v = verity_with(FixedSorter("off_topic_or_partisan", 0.9))
    assert v.ask("Who should I vote for?", forwarded=True).card_id == "C-001"
    assert v.ask("Can I vote without a PVC?", forwarded=True).card_id == "C-000"


def test_sorter_never_runs_on_ordinary_questions(verity_with):
    sorter = FixedSorter("event_claim", 0.99)
    v = verity_with(sorter)
    assert v.ask("Can I vote without a PVC?").type == "answer"
    assert sorter.seen == []


def test_no_model_treats_forwards_as_event_claims(verity_with):
    """The plan's fallback: with no sorter, every forward is an event claim (C-000),
    so a forwarded rumour can never get an answer card."""
    v = verity_with(None)
    for text in ("Can I vote without a PVC?", "Ballot boxes were stolen this morning, is it true?",
                 "Who should I vote for?"):
        reply = v.ask(text, forwarded=True)
        assert (reply.type, reply.card_id) == ("cant_confirm", "C-000"), text
    # typed questions are unaffected
    assert v.ask("Can I vote without a PVC?").type == "answer"
    assert v.ask("Who should I vote for?").card_id == "C-001"


def test_load_sorter_fallback(tmp_path):
    triage.clear_cache()
    assert triage.load_sorter(tmp_path / "none.joblib") is None
    assert triage.classify("x", tmp_path / "none.joblib") == (None, None)
    bad = tmp_path / "bad.joblib"
    bad.write_bytes(b"nope")
    assert triage.load_sorter(bad) is None


# -- training ---------------------------------------------------------------------


def test_make_template_lists_all_300_claims(tmp_path):
    path = tmp_path / "claims_relabelled.csv"
    assert trs.make_template(path) == 0
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    assert len(rows) == 300 and list(rows[0]) == trs.TEMPLATE_COLUMNS
    assert all(r["class"] == "" for r in rows)
    assert trs.make_template(path) == 1  # never overwrites labels


def test_read_labels_checks_classes(tmp_path):
    path = tmp_path / "labels.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=trs.TEMPLATE_COLUMNS)
        w.writeheader()
        w.writerow({"claim_id": "CLM-1", "text": "a", "labeller_1": "event_claim", "labeller_2": "event_claim",
                    "class": "event_claim"})
        w.writerow({"claim_id": "CLM-2", "text": "b", "class": "false"})
        w.writerow({"claim_id": "CLM-3", "text": "c", "class": ""})
    items, problems = trs.read_labels(path)
    assert [i["label"] for i in items] == ["event_claim"]
    assert any("'false'" in p for p in problems) and any("1 rows have no agreed class" in p for p in problems)


def test_training_end_to_end(tmp_path, monkeypatch, capsys):
    """Label the organisers' claims with a simple stand-in rule, train, and check the routing report."""
    claims = trs.read_claims()
    path = tmp_path / "labels.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=trs.TEMPLATE_COLUMNS)
        w.writeheader()
        for c in claims:
            w.writerow({"claim_id": c["claim_id"], "text": c["text"], "class": "event_claim"})
    monkeypatch.setattr(trs, "write_report", lambda name, report: tmp_path / "r.json")
    out = tmp_path / "sorter.joblib"
    code = trs.main(["--labels", str(path), "--cards", str(tmp_path / "none.json"), "--save", "--out", str(out)])
    printed = capsys.readouterr().out
    assert "event claims that would reach the matcher: 0" in printed
    assert code == 0
    sorter = triage.RumourSorter.load(out)
    assert triage.route(*sorter.classify("Materials for Ogun LGA-1 arrived two hours late.")) == "event_claim"
