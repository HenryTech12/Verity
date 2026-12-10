"""Language detector: the model wrapper, the training script, and how the pipeline uses it."""

import importlib.util
from pathlib import Path

import pytest

from engine import langid
from engine.config import ConfigError, Settings
from engine.langid import LanguageDetector, load_detector
from engine.service import Verity

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("train_langid", ROOT / "training" / "train_langid.py")
train_langid = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(train_langid)


class FixedDetector:
    """Says whatever the test sets."""

    def __init__(self, lang, conf):
        self.lang, self.conf, self.seen = lang, conf, []

    def detect(self, text):
        self.seen.append(text)
        return self.lang, self.conf


@pytest.fixture(scope="module")
def faq_detector():
    """A small real model trained on the organisers' FAQ (all five languages)."""
    items = train_langid.augment(train_langid.from_faq(), __import__("random").Random(13))
    return train_langid.train(items)


def test_detects_each_language_from_faq_model(faq_detector):
    assert faq_detector.detect("How do I check if I am registered to vote?")[0] == "en"
    assert faq_detector.detect("Wetin I go carry to register?")[0] == "pcm"
    lang, conf = faq_detector.detect("Ta ya zan duba ko na yi rajistar zaɓe?")
    assert lang == "ha" and 0 < conf <= 1
    assert faq_detector.detect("") == (None, None)


def test_save_load_and_fallback(faq_detector, tmp_path):
    path = tmp_path / "langid.joblib"
    faq_detector.save(path)
    langid.clear_cache()
    loaded = load_detector(path)
    assert loaded is not None and loaded.detect("Wetin I go carry to register?")[0] == "pcm"
    assert load_detector(tmp_path / "missing.joblib") is None
    assert langid.detect("anything", tmp_path / "missing.joblib") == (None, None)
    bad = tmp_path / "bad.joblib"
    bad.write_bytes(b"not a model")
    assert load_detector(bad) is None  # a broken file never stops the service
    assert load_detector(None) is None


def test_rejects_unknown_labels():
    class Pipe:
        classes_ = ["en", "fr"]

    with pytest.raises(ValueError, match="fr"):
        LanguageDetector(Pipe())


def test_lang_min_needed_when_model_exists(tmp_path):
    model = tmp_path / "langid.joblib"
    Settings(threshold=0.3, langid_model=str(model)).require_engine()  # no file: fallback, no LANG_MIN
    model.write_bytes(b"x")
    with pytest.raises(ConfigError, match="LANG_MIN must be set"):
        Settings(threshold=0.3, langid_model=str(model)).require_engine()
    Settings(threshold=0.3, langid_model=str(model), lang_min=0.7).require_engine()
    assert Settings(langid_model="off").langid_path is None


# -- the pipeline --------------------------------------------------------------


@pytest.fixture
def verity_with(settings):
    def make(detector, lang_min=0.6):
        v = Verity(settings.with_overrides(lang_min=lang_min, langid_model="off"))
        v.detector = detector
        return v

    return make


def test_confident_detection_picks_the_reply_language(verity_with):
    v = verity_with(FixedDetector("pcm", 0.9))
    reply = v.ask("Can I vote without a PVC?")
    assert reply.lang == "pcm" and reply.type == "answer"


def test_unsure_detection_asks_english_or_pidgin(verity_with):
    v = verity_with(FixedDetector("en", 0.4))
    reply = v.ask("Can I vote without a PVC?")
    assert reply.type == "language_check" and reply.refused


def test_unsure_detection_skips_the_question_when_nothing_matches(verity_with):
    # "Hu" matches no card in any language: C-000 straight away, no "English or Pidgin?".
    v = verity_with(FixedDetector("en", 0.4))
    reply = v.ask("Hu")
    assert reply.type == "cant_confirm" and reply.card_id == "C-000" and reply.lang == "en"
    assert v.ask("Hu", lang_hint="pcm").lang == "pcm"


def test_unsure_detection_uses_the_users_earlier_choice(verity_with):
    v = verity_with(FixedDetector("en", 0.4))
    assert v.ask("Can I vote without a PVC?", lang_hint="pcm").lang == "pcm"


def test_detected_language_without_cards(verity_with):
    reply = verity_with(FixedDetector("yo", 0.95)).ask("Ṣé mo lè dìbò láìsí káàdì?")
    assert reply.type == "info" and "still learning" in reply.text.lower()


def test_given_language_and_greetings_skip_the_detector(verity_with):
    det = FixedDetector("en", 0.1)
    v = verity_with(det)
    assert v.ask("Can I vote without a PVC?", lang="en").type == "answer"
    assert v.ask("hello").type == "info"
    assert det.seen == []


def test_no_model_every_language_competes(verity_with):
    reply = verity_with(None).ask("I fit vote if I no get PVC?")
    assert reply.type == "answer" and reply.lang == "pcm"


def test_yarngpt_transcripts_go_through_the_detector(verity_with, settings, fake_stt, monkeypatch):
    from engine import speech

    det = FixedDetector("pcm", 0.95)
    v = verity_with(det)
    monkeypatch.setattr(speech, "_NO_LANGUAGE_DETECTION", {"fake"})
    monkeypatch.setattr(
        speech, "transcribe",
        lambda audio, mime, s, lang_hint=None: speech.Transcript("Can I vote without a PVC?", None, None, 3.0),
    )
    reply, _ = v.ask_audio(b"audio", "audio/ogg")
    assert det.seen == ["Can I vote without a PVC?"] and reply.lang == "pcm"


# -- the training script ---------------------------------------------------------


def test_split_keeps_groups_together():
    from training.common import split_by_group

    items = [{"text": f"{g}-{i}", "group": g} for g in "abcdefghij" for i in range(3)]
    train, test = split_by_group(items, 0.1, 13)
    assert {it["group"] for it in train}.isdisjoint({it["group"] for it in test})
    assert len(test) == 3
    assert split_by_group(items, 0.1, 13) == (train, test)  # fixed seed


def test_augment_adds_bare_yoruba_and_fragments():
    import random

    items = [{"text": "Báwo ni mo ṣe lè mọ̀ bóyá mo ti forúkọsílẹ̀", "lang": "yo", "group": "g", "source": "faq"}]
    out = train_langid.augment(items, random.Random(1))
    sources = {it["source"] for it in out}
    assert {"faq", "faq+no_marks", "faq+fragment"} <= sources
    bare = next(it["text"] for it in out if it["source"] == "faq+no_marks")
    assert "ṣ" not in bare and "s" in bare


def test_naijasenti_strips_usernames_and_links(tmp_path):
    (tmp_path / "pcm.txt").write_text("@user1 abeg see am https://t.co/x wetin dey happen\n", encoding="utf-8")
    items = train_langid.from_naijasenti(tmp_path)
    assert items[0]["text"] == "abeg see am wetin dey happen"


def test_suggest_lang_min():
    scored = [(0.9, True)] * 97 + [(0.95, False)] * 3 + [(0.4, False)] * 10
    assert train_langid.suggest_lang_min(scored) == 0.41
    assert train_langid.suggest_lang_min([(0.9, False)]) is None


def test_training_main_refuses_to_ship_on_too_little_data(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(train_langid, "write_report", lambda name, report: tmp_path / "report.json")
    code = train_langid.main(["--save", "--out", str(tmp_path / "m.joblib"), "--cards", str(tmp_path / "none.json"),
                              "--external", str(tmp_path / "no_external")])  # ignore any real downloaded data
    out = capsys.readouterr().out
    assert code == 1 and "does NOT pass" in out and "too little held-out data" in out
    assert not (tmp_path / "m.joblib").exists()


def _write(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_wikipedia_groups_keep_article_blocks_together(tmp_path):
    _write(tmp_path / "yo.txt", [f"Ojo ro lana ni ilu kan nọmba {chr(97 + i % 26)}{i // 26}." for i in range(40)])
    items = train_langid.from_wikipedia(tmp_path)
    assert {it["lang"] for it in items} == {"yo"} and len(items) == 40
    assert items[0]["group"] == items[14]["group"] != items[15]["group"]


def test_pidginedu_sample_is_seeded_and_capped(tmp_path):
    path = tmp_path / "pe.csv"
    _write(path, ["en,pcm"] + [f"this is sentence {chr(97 + i % 26)} here,dis na sentence {chr(97 + i % 26)} {i // 26} dey" for i in range(50)])
    a = train_langid.from_pidginedu(path, max_pairs=10, seed=13)
    assert len(a) == 20 and a == train_langid.from_pidginedu(path, max_pairs=10, seed=13)
    assert {it["lang"] for it in a} == {"en", "pcm"}


def test_flores_is_test_only_and_never_trained_on(tmp_path, monkeypatch, capsys):
    ext = tmp_path / "external"
    shared = "Ilu Eko tobi pupo ni orile ede Naijiria"
    _write(ext / "wikipedia" / "yo.txt", [shared + "."] + [f"Ojo ro lana ni ilu Ibadan {chr(97 + i)}." for i in range(25)])
    _write(ext / "flores_test" / "yo.txt", ["Ìlú Èkó tóbi púpọ̀ ní orílẹ̀-èdè Nàìjíríà", "Omi po ni odo naa"])
    _write(ext / "flores_test" / "en.txt", ["The river is very full today."])
    seen = {}
    real_train = train_langid.train

    def spy(items, seed=13):
        seen["texts"] = [it["text"] for it in items]
        return real_train(items, seed)

    monkeypatch.setattr(train_langid, "train", spy)
    monkeypatch.setattr(train_langid, "write_report", lambda name, report: seen.setdefault("report", report))
    train_langid.main(["--cards", str(tmp_path / "none.json"), "--external", str(ext)])
    out = capsys.readouterr().out
    flores = {train_langid.overlap_key(t) for t in ["Ìlú Èkó tóbi púpọ̀ ní orílẹ̀-èdè Nàìjíríà",
                                                     "Omi po ni odo naa", "The river is very full today."]}
    assert not flores & {train_langid.overlap_key(t) for t in seen["texts"]}  # tone marks ignored
    assert seen["report"]["flores_overlap_removed"] == 1
    assert seen["report"]["flores_plus_test"]["n"] == {"en": 1, "yo": 2}
    assert "FLORES+ test (independent, test only)" in out


def test_show_errors_prints_misclassified_held_out(capsys):
    det = FixedDetector("en", 0.9)
    train_langid.print_errors(det, [{"text": "Kedu ka i mere", "lang": "ig", "source": "wikipedia"},
                                    {"text": "Hello there", "lang": "en", "source": "pidginedu"}], 5)
    out = capsys.readouterr().out
    assert "labelled ig: 1 wrong" in out and "Kedu ka i mere" in out and "Hello there" not in out


@pytest.mark.parametrize("line, keep", [
    ("Ojo ro lana ni ilu Ibadan pupo.", True),
    ("Many workers have up to 10 days off.", False),          # English in the Igbo file
    ("Grabación de un suicidio en Corea del Sur abre el debate.", False),  # Spanish
    ("We Should All Be Feminists, 2014", False),              # title, no full stop
    ("CR Kosta Rika", False),                                 # list item
    ("it:Parentela#Altri gradi di parentela.", False),        # link fragment
])
def test_wikipedia_cleaning(line, keep):
    assert train_langid.usable_wiki_line(line) is keep


@pytest.mark.parametrize("en, pcm, keep", [
    ("Teachers and students can get the materials free.", "Teachers and students fit get the materials for free.", True),
    ("Journal of Women's Health, 17(9), 1437-1444.", "Journal of Women's Health, 17(9), 1437-1444.", False),
    ("Burt, L. & Batalova, J. (2014) wrote this.", "Burt, L. & Batalova, J. (2014) write am.", False),
    ("Powell filed a concurring opinion here.", "Powell filed a concurring opinion here.", False),  # untranslated
    ("Emphasis added.", "Emphasis add).", False),                                               # too short
])
def test_pidginedu_cleaning(en, pcm, keep):
    assert train_langid.usable_pair(en, pcm) is keep
