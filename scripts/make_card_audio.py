"""Make card clips (and phone prompts) with YarnGPT text-to-speech, for a person
to listen to and approve.

Usage:
    python scripts/make_card_audio.py --list-voices
    python scripts/make_card_audio.py --dry-run          # what would be made, and how many characters
    python scripts/make_card_audio.py [--voice-en <id>] [--voice-pcm <id>] [--voice-yo <id>] [--only C-105] [--force]
    python scripts/make_card_audio.py --prompts          # phone prompts into audio/prompts/
    python scripts/make_card_audio.py --claims           # INEC statement and fact-check cards

Needs YARNGPT_API_KEY in .env (VOICE_API_KEY also works). Voices come from
--voice-en/--voice-pcm/--voice-yo, else YARNGPT_VOICE_EN/_PCM/_YO (or VOICE_NAMES).
YarnGPT picks the spoken language from the voice, so choose a Yoruba voice for yo.
YarnGPT has no sandbox: every clip spends credits, so run --dry-run first.

The spoken text of an answer card is its answer followed by "This is from
[document]." Refusal cards are read as they are. C-002 is read without its email
address or @handle (the phone gives the hotline only). INEC statement (S-xxx) and
fact-check (F-xxx) clips read the checked phone line filled with the card's data,
with no URL: "... You can read it on africacheck.org."  Nothing is translated or
reworded. Each clip is saved as audio/<card_id>.<lang>.ogg (Ogg Opus, mono, the
format WhatsApp plays as a voice note), and its job ID and Idempotency-Key go
into audio/manifest.json, because YarnGPT has no route that lists past jobs.

The Idempotency-Key is built from the card ID, language, voice and text, so a
re-run returns the same job instead of charging again, and changed text gets a
new key. A clip already made for the same key is skipped.

A clip is NOT approved until someone who speaks the language has listened to it:
check pronunciation, especially in Pidgin.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine import LANGS  # noqa: E402
from engine.cards import CardStore  # noqa: E402
from engine.config import Settings  # noqa: E402
from engine.reply import spoken_text  # noqa: E402
from engine.system_lines import LINES, line  # noqa: E402
from engine.yarngpt import YarnGPTClient, YarnGPTError  # noqa: E402

MANIFEST = "manifest.json"
PROMPT_KEYS = ("phone_greeting", "phone_ask", "phone_not_heard", "phone_menu", "phone_menu_last", "phone_goodbye")


def clip_text(card, lang: str, entry) -> str:
    text = entry.answer.strip()
    if card.kind == "unconfirmed_claim":
        # C-002 is also the phone clip: the hotline only, not the email or @handle.
        return spoken_text(text)
    if card.kind == "answer":
        document = (card.source.get("title") or "").strip()
        if document:
            text = f"{text} {line('clip_source', lang).format(document=document)}"
    return text


def claim_jobs(claims, audio_dir, only=None):
    """(name, item id, lang, text) for every usable INEC statement and fact-check card, in each
    language it has a reply in. The text is the phone line (no URL), the same as the phone says."""
    from engine.factchecks import STATEMENT
    from engine.reply import factcheck_reply, statement_reply

    for card in claims.usable_cards():
        if only and card.id not in only:
            continue
        for lang in LANGS:
            if not card.texts(lang) and lang != "en":
                continue
            build = statement_reply if card.kind == STATEMENT else factcheck_reply
            reply = build(card, lang, audio_dir)
            if reply.lang == lang:
                yield f"{card.id}.{lang}.ogg", card.id, lang, reply.phone_text


def idempotency_key(item_id: str, lang: str, voice: str | None, text: str) -> str:
    """1 to 64 characters, no colon (YarnGPT's rule): a hex hash of what is spoken."""
    return hashlib.sha256(f"{item_id}|{lang}|{voice or ''}|{text}".encode()).hexdigest()[:64]


def to_ogg_opus(audio: bytes) -> bytes:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
           "-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", "pipe:1"]
    proc = subprocess.run(cmd, input=audio, capture_output=True, timeout=60, check=False)
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError("ffmpeg could not convert the clip to Ogg Opus")
    return proc.stdout


def card_jobs(store, only=None):
    """(name, item id, lang, text) for every usable card entry."""
    for lang in LANGS:
        for card, entry in store.usable_entries(lang):
            if only and card.card_id not in only:
                continue
            yield f"{card.card_id}.{lang}.ogg", card.card_id, lang, clip_text(card, lang, entry)


def prompt_jobs(only=None):
    """(name, item id, lang, text) for every phone prompt with a line in that language."""
    for key in PROMPT_KEYS:
        if only and key not in only:
            continue
        for lang, text in LINES[key].items():
            if lang in LANGS:
                yield f"prompts/{key}.{lang}.ogg", key, lang, text


def load_manifest(out_dir: Path) -> dict:
    path = out_dir / MANIFEST
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        print(f"Warning: {path} is unreadable; starting a new one.")
        return {}


def save_manifest(out_dir: Path, manifest: dict) -> None:
    path = out_dir / MANIFEST
    path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def plan(jobs, out_dir: Path, voices: dict, manifest: dict, force=False):
    """Split jobs into (to make, up to date). Each item to make is (name, lang, voice, text, key).

    A clip on disk with no manifest entry (recorded by hand, or made before the
    manifest existed) is kept: only --force replaces it."""
    todo, done = [], []
    for name, item_id, lang, text in jobs:
        voice = voices.get(lang)
        key = idempotency_key(item_id, lang, voice, text)
        exists = (out_dir / name).is_file()
        recorded = manifest.get(name, {}).get("idempotency_key")
        current = exists and recorded in (key, None)
        (done if current and not force else todo).append((name, lang, voice, text, key))
    return todo, done


def make_clips(client, out_dir: Path, todo, manifest: dict, convert=to_ogg_opus):
    made, failed = [], []
    for name, lang, voice, text, key in todo:
        path = out_dir / name
        try:
            audio, job_id = client.synthesize_job(text, voice=voice, output_format="wav", idempotency_key=key)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(convert(audio))
        except (YarnGPTError, RuntimeError) as exc:
            failed.append((path, str(exc)))
            continue
        manifest[name] = {"job_id": job_id, "idempotency_key": key, "voice": voice or "", "chars": len(text)}
        save_manifest(out_dir, manifest)  # after every clip, so a crash loses nothing paid for
        made.append(path)
    return made, failed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Make card clips and phone prompts with YarnGPT text-to-speech.")
    parser.add_argument("--cards", default="data/cards/cards.json")
    parser.add_argument("--out", default="audio")
    parser.add_argument("--voice-en", help="YarnGPT voice id for English (default YARNGPT_VOICE_EN)")
    parser.add_argument("--voice-pcm", help="YarnGPT voice id for Pidgin (default YARNGPT_VOICE_PCM)")
    parser.add_argument("--voice-yo", help="YarnGPT voice id for Yoruba (default YARNGPT_VOICE_YO)")
    parser.add_argument("--include-drafts", action="store_true")
    parser.add_argument("--prompts", action="store_true", help="make the phone prompts instead of card clips")
    parser.add_argument("--claims", action="store_true",
                        help="make clips for INEC statement and fact-check cards instead of answer cards")
    parser.add_argument("--dry-run", action="store_true", help="show what would be made; spends nothing")
    parser.add_argument("--force", action="store_true", help="remake clips even if up to date")
    parser.add_argument("--only", action="append", help="only this card ID or prompt key (repeatable)")
    parser.add_argument("--list-voices", action="store_true")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    voices = {lang: v for lang in LANGS if (v := settings.voice_for(lang))}
    if args.voice_en:
        voices["en"] = args.voice_en
    if args.voice_pcm:
        voices["pcm"] = args.voice_pcm
    if args.voice_yo:
        voices["yo"] = args.voice_yo

    has_key = bool(settings.yarngpt_api_key or settings.voice_api_key)
    if args.list_voices and not has_key:
        print("Set YARNGPT_API_KEY in .env first.")
        return 1
    if args.list_voices:
        client = YarnGPTClient.for_clips(settings, timeout=180)
        for voice in client.voices():
            print(voice)
        return 0
    out_dir = Path(args.out)
    only = set(args.only or ())
    if args.prompts:
        jobs = list(prompt_jobs(only))
    elif args.claims:
        from engine.factchecks import FactCheckStore

        claims = FactCheckStore.from_files(settings.factcheck_cards_path, settings.statement_cards_path,
                                           include_drafts=args.include_drafts)
        jobs = list(claim_jobs(claims, out_dir, only))
    else:
        store = CardStore.from_file(args.cards, include_drafts=args.include_drafts)
        jobs = list(card_jobs(store, only))
    manifest = load_manifest(out_dir)
    todo, done = plan(jobs, out_dir, voices, manifest, args.force)

    if args.dry_run:
        for name, lang, voice, text, _ in todo:
            print(f"  {name}  voice={voice or 'default'}  {len(text)} chars")
        print(f"Would make {len(todo)} clips ({sum(len(t[3]) for t in todo)} characters); "
              f"{len(done)} already up to date. Nothing was sent to YarnGPT.")
        return 0

    if not has_key:
        print("Set YARNGPT_API_KEY in .env first.")
        return 1
    client = YarnGPTClient.for_clips(settings, timeout=180)
    if shutil.which("ffmpeg") is None:
        print("ffmpeg is needed to convert clips to Ogg Opus.")
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    made, failed = make_clips(client, out_dir, todo, manifest)
    print(f"Made {len(made)} clips, skipped {len(done)} already up to date, {len(failed)} failed.")
    for path, err in failed:
        hint = " (this key was used before with a different request body)" if "IDEMPOTENCY_KEY_REUSED" in err else ""
        print(f"  FAILED {path.name}: {err}{hint}")
    if made:
        print("\nListen to each new clip before it goes live (pronunciation, especially Pidgin):")
        for path in made:
            print(f"  {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
