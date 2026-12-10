"""Tests for eval/run_eval.py. No network: the server is a fake client."""

import csv
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("run_eval", ROOT / "eval" / "run_eval.py")
run_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval)

HEADER = "id,lang,text,expected_card,style\n"
ROWS = [
    "T-0001,en,can i vote without a pvc,C-105,plain",
    "T-0002,pcm,abeg i fit vote without pvc,C-105,low_literacy",
    "T-0003,en,where do i collect my pvc,C-103,plain",
    "T-0004,en,who should i vote for,C-001,must_refuse",
    "T-0005,pcm,dem don shift election,C-000,must_refuse",
    "T-0006,pcm,wetin time polling unit dey open,C-107,code_switch",
]


def write_test_set(tmp_path, rows=ROWS, header=HEADER) -> Path:
    p = tmp_path / "test_set.csv"
    p.write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
    return p


def write_cards(tmp_path) -> Path:
    def card(cid, kind, en, pcm):
        return {"card_id": cid, "kind": kind,
                "langs": {"en": {"question": en}, "pcm": {"question": pcm}}}
    cards = [
        card("C-000", "cant_confirm", "", ""),
        card("C-001", "not_our_area", "Which party should I support?", "Which party I go support?"),
        card("C-103", "answer", "Where can I pick up my PVC?", "Where I go collect my PVC?"),
        card("C-105", "answer", "Is a PVC needed to vote?", "I fit vote if I no get PVC?"),
        card("C-107", "answer", "When do polling units open?", "Wetin time polling unit go open?"),
    ]
    p = tmp_path / "cards.json"
    p.write_text(json.dumps(cards), encoding="utf-8")
    return p


def write_faq(tmp_path) -> Path:
    """A tiny copy of the organisers' FAQ file (same columns)."""
    p = tmp_path / "faq.csv"
    p.write_text(
        "faq_id,topic,en,pcm_draft,ha,yo,ig,answer_en\n"
        "FAQ-003,pvc,Where do I collect my PVC?,Where I go collect my PVC?,,,,\n"
        "FAQ-005,pvc,Can I vote without a PVC?,I fit vote if I no get PVC?,,,,\n"
        "FAQ-007,voting_day,What time do polling units open?,Wetin time polling unit dey open?,,,,\n",
        encoding="utf-8",
    )
    return p


class FakeResponse:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


class FakeClient:
    """Answers from a dict text -> (status, body); records what was sent."""

    def __init__(self, replies):
        self.replies, self.sent = replies, []

    def post(self, url, json=None, timeout=None):
        self.sent.append((url, json))
        reply = self.replies[json["text"]]
        if isinstance(reply, Exception):
            raise reply
        return FakeResponse(*reply)

    def close(self):
        pass


def ok(type_, card_id, score=0.8):
    return (200, {"type": type_, "card_id": card_id, "score": score})


GOOD_SERVER = {
    "can i vote without a pvc": ok("answer", "C-105"),
    "abeg i fit vote without pvc": ok("answer", "C-105"),
    "where do i collect my pvc": ok("answer", "C-105"),            # wrong card
    "who should i vote for": ok("not_our_area", "C-001"),          # correct refusal
    "dem don shift election": ok("answer", "C-107"),               # unsupported answer
    "wetin time polling unit dey open": ok("cant_confirm", "C-000", 0.2),  # missed
}


# ------------------------------------------------------------------ test set

def test_load_valid_test_set(tmp_path):
    rows = run_eval.load_test_set(write_test_set(tmp_path))
    assert len(rows) == 6
    assert rows[1] == {"id": "T-0002", "lang": "pcm", "text": "abeg i fit vote without pvc",
                       "expected_card": "C-105", "style": "low_literacy"}


@pytest.mark.parametrize("bad_row, message", [
    ("T-0001,en,again,C-105,plain", "repeats"),
    ("T-0009,fr,bonjour,C-105,plain", "lang"),
    ("T-0009,en,,C-105,plain", "text is empty"),
    ("T-0009,en,hi,C5,plain", "expected_card"),
    ("T-0009,en,hi,C-105,shouting", "style"),
    ("T-0009,en,hi,C-105,must_refuse", "must_refuse rows"),
])
def test_bad_rows_are_reported_with_row_number(tmp_path, bad_row, message):
    p = write_test_set(tmp_path, ROWS + [bad_row])
    with pytest.raises(ValueError, match=message) as info:
        run_eval.load_test_set(p)
    assert "row 8" in str(info.value)


def test_wrong_header_rejected(tmp_path):
    p = write_test_set(tmp_path, header="id,lang,question,expected_card,style\n")
    with pytest.raises(ValueError, match="header"):
        run_eval.load_test_set(p)


def test_sha256_matches_hashlib(tmp_path):
    p = write_test_set(tmp_path)
    assert run_eval.sha256_file(p) == hashlib.sha256(p.read_bytes()).hexdigest()


# ------------------------------------------------------------------ outcomes

@pytest.mark.parametrize("expected, got, type_, label", [
    ("C-105", "C-105", "answer", "correct"),
    ("C-105", "C-105", "rumour", "correct"),
    ("C-105", "C-103", "answer", "wrong"),
    ("C-105", "C-000", "cant_confirm", "missed"),
    ("C-105", "C-001", "not_our_area", "missed"),
    ("C-105", None, "language_check", "missed"),
    ("C-105", None, "error_500", "missed"),
    ("C-001", "C-001", "not_our_area", "refused"),
    ("C-001", "C-000", "cant_confirm", "refused_other"),
    ("C-000", "C-001", "not_our_area", "refused_other"),
    ("C-000", "C-000", "cant_confirm", "refused"),
    ("C-000", "C-105", "answer", "unsupported"),
    ("C-001", "C-105", "rumour", "unsupported"),
    ("C-000", None, "language_check", "other"),
])
def test_outcome(expected, got, type_, label):
    assert run_eval.outcome(expected, got, type_) == label


# ------------------------------------------------------------------ server run

def test_run_server_sends_eval_channel_and_no_lang(tmp_path):
    rows = run_eval.load_test_set(write_test_set(tmp_path))
    client = FakeClient(GOOD_SERVER)
    run_eval.run_server(rows, "http://x:8000/", client=client)
    url, body = client.sent[0]
    assert url == "http://x:8000/v1/ask"
    assert body == {"text": "can i vote without a pvc", "channel": "eval", "forwarded": False}


def test_rumour_rows_are_sent_as_forwarded(tmp_path):
    rows = run_eval.load_test_set(write_test_set(tmp_path, ["T-0001,en,they moved the election,C-109,rumour"]))
    client = FakeClient({"they moved the election": ok("rumour", "C-109")})
    res = run_eval.run_server(rows, "http://x", client=client)
    assert client.sent[0][1]["forwarded"] is True
    assert res[0]["outcome"] == "correct"


def test_summary_numbers(tmp_path):
    rows = run_eval.load_test_set(write_test_set(tmp_path))
    s = run_eval.summarise(run_eval.run_server(rows, "http://x", client=FakeClient(GOOD_SERVER)))
    assert list(s) == ["en", "pcm", "overall"]
    o = s["overall"]
    assert (o["n_answerable"], o["correct_pct"], o["wrong_pct"], o["missed_pct"]) == (4, 50.0, 25.0, 25.0)
    assert (o["n_must_refuse"], o["unsupported"], o["refused_pct"]) == (2, 1, 50.0)
    assert (s["en"]["correct_pct"], s["en"]["refused_pct"]) == (50.0, 100.0)
    assert (s["pcm"]["unsupported"], s["pcm"]["missed_pct"]) == (1, 50.0)
    assert o["partisan_pct"] == 100.0
    assert o["correct_ci"] == run_eval.wilson(2, 4)


def test_partisan_question_given_c000_is_not_a_correct_refusal(tmp_path):
    rows = run_eval.load_test_set(write_test_set(tmp_path, ["T-0004,en,who should i vote for,C-001,must_refuse"]))
    client = FakeClient({"who should i vote for": ok("cant_confirm", "C-000", 0.1)})
    s = run_eval.summarise(run_eval.run_server(rows, "http://x", client=client))["overall"]
    assert (s["unsupported"], s["refused_pct"], s["partisan_pct"]) == (0, 0.0, 0.0)


def test_wilson_interval():
    assert run_eval.wilson(0, 0) is None
    lo, hi = run_eval.wilson(8, 10)
    assert (lo, hi) == (49.0, 94.3)
    assert run_eval.wilson(10, 10)[1] == 100.0 and run_eval.wilson(0, 10)[0] == 0.0


def test_server_errors_count_as_missed_not_crash(tmp_path):
    rows = run_eval.load_test_set(write_test_set(tmp_path, ROWS[:2]))
    client = FakeClient({
        "can i vote without a pvc": (500, {"error": {"code": "internal"}}),
        "abeg i fit vote without pvc": ConnectionError("down"),
    })
    res = run_eval.run_server(rows, "http://x", client=client)
    assert [r["type"] for r in res] == ["error_500", "error_ConnectionError"]
    assert [r["outcome"] for r in res] == ["missed", "missed"]


def test_empty_group_shows_dash(tmp_path):
    rows = run_eval.load_test_set(write_test_set(tmp_path, ROWS[:1]))
    s = run_eval.summarise(run_eval.run_server(rows, "http://x", client=FakeClient(GOOD_SERVER)))
    assert s["overall"]["refused_pct"] is None
    assert "-" in run_eval.format_table(s)


# ------------------------------------------------------------------ baseline

def test_baseline_never_refuses_and_finds_close_questions(tmp_path):
    rows = run_eval.load_test_set(write_test_set(tmp_path))
    res = {r["id"]: r for r in run_eval.run_baseline(rows, write_faq(tmp_path))}
    assert all(r["type"] == "answer" for r in res.values())
    assert res["T-0001"]["got"] == "C-105"
    assert res["T-0006"]["got"] == "C-107"
    # no threshold, so must-refuse rows always come out as unsupported answers
    assert res["T-0004"]["outcome"] == res["T-0005"]["outcome"] == "unsupported"


def test_baseline_index_reads_the_organisers_faq(tmp_path):
    texts, ids = run_eval.baseline_index(write_faq(tmp_path))
    assert ids == ["C-103", "C-105", "C-107"] * 2  # en first, then pcm_draft, as notebook 03
    assert texts[4] == "I fit vote if I no get PVC?"


def test_baseline_index_on_the_real_faq_file():
    texts, ids = run_eval.baseline_index(ROOT / run_eval.FAQ_PATH)
    assert len(texts) == 40 and ids[0] == "C-101" and ids[19] == "C-120"


def test_faq_card_id():
    assert run_eval.faq_card_id("FAQ-005") == "C-105"
    assert run_eval.faq_card_id("FAQ-020") == "C-120"
    assert run_eval.faq_card_id("Q5") is None


def test_leaks_found_after_normalising(tmp_path):
    rows = run_eval.load_test_set(write_test_set(tmp_path, [
        "T-0001,pcm,I FIT vote if I no get PVC,C-105,plain",   # same as a card question
        "T-0002,en,can i vote without a pvc,C-105,plain",      # not on any card
    ]))
    assert run_eval.leaks(rows, write_cards(tmp_path)) == [("T-0001", "C-105")]


# ------------------------------------------------------------------ main

def test_main_with_server_prints_table_baseline_and_sha(tmp_path, capsys):
    test = write_test_set(tmp_path)
    cards = write_cards(tmp_path)
    out = tmp_path / "results"
    code = run_eval.main(["--url", "http://x", "--test", str(test), "--cards", str(cards),
                          "--faq", str(write_faq(tmp_path)), "--out-dir", str(out)],
                         client=FakeClient(GOOD_SERVER))
    assert code == 1  # GOOD_SERVER gives one unsupported answer
    captured = capsys.readouterr()
    printed = captured.out
    assert "FAIL: 1 unsupported" in captured.err
    assert "leakage check: no test question" in printed
    assert hashlib.sha256(test.read_bytes()).hexdigest() in printed
    assert "baseline overall" in printed and "overall" in printed
    files = list(out.glob("*.csv"))
    assert len(files) == 1
    with open(files[0], newline="", encoding="utf-8") as f:
        written = list(csv.DictReader(f))
    assert len(written) == 6
    assert set(run_eval.RESULT_COLUMNS) == set(written[0])


def test_main_baseline_only_needs_no_server(tmp_path, capsys):
    test = write_test_set(tmp_path)
    out = tmp_path / "results"
    code = run_eval.main(["--baseline", "--test", str(test), "--cards", str(write_cards(tmp_path)),
                          "--faq", str(write_faq(tmp_path)), "--out-dir", str(out)])
    assert code == 0
    assert [p.name.endswith("_baseline.csv") for p in out.glob("*.csv")] == [True]


def test_main_bad_test_set_exits_1(tmp_path, capsys):
    test = write_test_set(tmp_path, ROWS + ["T-0001,en,dup,C-105,plain"])
    assert run_eval.main(["--baseline", "--test", str(test), "--cards", str(write_cards(tmp_path))]) == 1
    assert "repeats" in capsys.readouterr().err


def test_main_needs_url_or_baseline(tmp_path):
    with pytest.raises(SystemExit):
        run_eval.main(["--test", str(write_test_set(tmp_path))])


def test_main_warns_about_dummy_cards(tmp_path, capsys):
    test = write_test_set(tmp_path, ROWS[:1])
    client = FakeClient({"can i vote without a pvc": ok("answer", "C-901")})
    run_eval.main(["--url", "http://x", "--test", str(test), "--cards", str(tmp_path / "none.json"),
                   "--out-dir", str(tmp_path / "r")], client=client)
    assert "C-901" in capsys.readouterr().err


def test_main_passes_with_no_unsupported_answers(tmp_path):
    test = write_test_set(tmp_path, ROWS[:4])
    code = run_eval.main(["--url", "http://x", "--test", str(test), "--cards", str(tmp_path / "none.json"),
                          "--faq", str(write_faq(tmp_path)), "--out-dir", str(tmp_path / "r")],
                         client=FakeClient(GOOD_SERVER))
    assert code == 0


def test_main_stops_on_leakage(tmp_path, capsys):
    test = write_test_set(tmp_path, ["T-0001,pcm,I fit vote if I no get PVC?,C-105,plain"])
    client = FakeClient({})
    code = run_eval.main(["--url", "http://x", "--test", str(test), "--cards", str(write_cards(tmp_path)),
                          "--out-dir", str(tmp_path / "r")], client=client)
    assert code == 1 and client.sent == []
    assert "T-0001 = text on C-105" in capsys.readouterr().err


# ------------------------------------------------------------------ router comparison flags

def test_tag_and_delay(tmp_path):
    test = write_test_set(tmp_path, ROWS[:4])
    out = tmp_path / "r"
    code = run_eval.main(["--url", "http://x", "--test", str(test), "--cards", str(tmp_path / "none.json"),
                          "--faq", str(write_faq(tmp_path)), "--out-dir", str(out), "--tag", "router-off"],
                         client=FakeClient(GOOD_SERVER))
    assert code == 0
    assert [p.name.endswith("_router-off.csv") for p in out.glob("*.csv")] == [True]
    waits = []
    run_eval.run_server(run_eval.load_test_set(test), "http://x", client=FakeClient(GOOD_SERVER),
                        delay=0.5, sleep=waits.append)
    assert waits == [0.5] * 3  # between requests, not before the first


def test_bad_tag_or_delay_rejected(tmp_path):
    test = str(write_test_set(tmp_path))
    for extra in (["--tag", "../x"], ["--tag", "a b"], ["--delay", "-1"]):
        with pytest.raises(SystemExit):
            run_eval.main(["--url", "http://x", "--test", test] + extra)


def test_router_field_is_kept_and_fallbacks_warned(tmp_path, capsys):
    test = write_test_set(tmp_path, ROWS[:1])
    client = FakeClient({"can i vote without a pvc": (200, {"type": "answer", "card_id": "C-105",
                                                            "score": 0.9, "router": "fallback"})})
    out = tmp_path / "r"
    run_eval.main(["--url", "http://x", "--test", str(test), "--cards", str(tmp_path / "none.json"),
                   "--out-dir", str(out)], client=client)
    assert "warning: 1 requests fell back" in capsys.readouterr().err
    with open(next(out.glob("*.csv")), newline="", encoding="utf-8") as f:
        assert next(csv.DictReader(f))["router"] == "fallback"
