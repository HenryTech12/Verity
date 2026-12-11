"""Record a clip for every live card, in every live language, with YarnGPT.

One command for the whole job:

    python scripts/record_live_card_audio.py            # shows the plan, asks before spending
    python scripts/record_live_card_audio.py --yes      # no question (for a second run)
    python scripts/record_live_card_audio.py --voice-yo <id> ...   # pick voices (see --list-voices)

Steps:
1. Exports the live cards from data/cards/cards.csv to data/cards/cards.json (drafts are
   never included, so no unchecked answer is recorded).
2. Dry run: lists each clip still to make and the characters it will cost. Clips already
   made for the same text and voice are skipped, so a second run only makes what changed.
3. Asks before sending anything to YarnGPT (every clip spends credits; there is no sandbox).
4. Makes the clips with scripts/make_card_audio.py: audio/<card_id>.<lang>.ogg plus
   audio/manifest.json.

Needs YARNGPT_API_KEY in .env and ffmpeg. Voices: YARNGPT_VOICE_EN, _PCM and _YO in .env,
or --voice-en/--voice-pcm/--voice-yo. YarnGPT picks the spoken language from the voice,
so use a Yoruba voice for Yoruba.

Afterwards a speaker of each language must listen to every new clip before it is used.
Then commit audio/*.ogg and audio/manifest.json and push: Render serves the clips from audio/.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import export_cards, make_card_audio  # noqa: E402

SHEET = ROOT / "data" / "cards" / "cards.csv"
LIVE_JSON = ROOT / "data" / "cards" / "cards.json"
AUDIO = ROOT / "audio"


def main(argv=None, ask=input) -> int:
    parser = argparse.ArgumentParser(description="Record a YarnGPT clip for every live card.")
    parser.add_argument("--voice-en")
    parser.add_argument("--voice-pcm")
    parser.add_argument("--voice-yo")
    parser.add_argument("--only", action="append", help="only this card ID (repeatable)")
    parser.add_argument("--yes", action="store_true", help="don't ask before spending credits")
    parser.add_argument("--list-voices", action="store_true")
    parser.add_argument("--out", default=str(AUDIO))
    args = parser.parse_args(argv)

    if args.list_voices:
        return make_card_audio.main(["--list-voices"])

    print("1. Exporting the live cards (drafts are left out)...")
    if export_cards.main(["--in", str(SHEET), "--out", str(LIVE_JSON)]) != 0:
        print("The card sheet has errors; fix them first. Nothing was recorded.")
        return 1

    common = ["--cards", str(LIVE_JSON), "--out", args.out]
    for flag, value in (("--voice-en", args.voice_en), ("--voice-pcm", args.voice_pcm), ("--voice-yo", args.voice_yo)):
        if value:
            common += [flag, value]
    for card_id in args.only or ():
        common += ["--only", card_id]

    print("\n2. Clips still to make:")
    make_card_audio.main(["--dry-run", *common])

    store = make_card_audio.CardStore.from_file(LIVE_JSON)
    todo, _done = make_card_audio.plan(
        make_card_audio.card_jobs(store, set(args.only or ())), Path(args.out), {}, make_card_audio.load_manifest(Path(args.out))
    )
    if not todo:
        print("\nEvery live card already has a clip. Nothing to do.")
        return 0

    if not args.yes:
        try:
            answer = ask("\n3. Send these to YarnGPT now? This spends credits. [y/N] ").strip().lower()
        except EOFError:  # no one to answer (piped or scheduled run): treat as no
            answer = ""
        if answer not in ("y", "yes"):
            print("Stopped. Nothing was sent to YarnGPT.")
            return 0

    print("\n4. Making the clips...")
    code = make_card_audio.main(common)
    if code == 0:
        print("\nNext:\n"
              "  - A speaker of each language listens to every new clip (pronunciation, numbers,\n"
              "    'This is from ...' at the end). Remake a bad one with --only <card_id>.\n"
              "  - git add audio/*.ogg audio/manifest.json, commit and push. Render serves them from audio/,\n"
              "    and GET /v1/health then shows audio_missing going down.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
