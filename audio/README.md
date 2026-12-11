# Card audio

Muiz owns this folder. Each usable card entry can have a recorded clip:

    audio/<card_id>.<lang>.ogg     e.g. audio/C-105.pcm.ogg

- Format: Ogg Opus, mono (WhatsApp plays it as a voice note).
- Read the card's answer text exactly as written.
- A card can point at another file with the `audio_file` column.
- `GET /v1/health` reports `audio_missing`: usable entries with no clip.
- `make audio-live` (`scripts/record_live_card_audio.py`) records every live card in every live
  language: it shows the clips and characters first and asks before spending YarnGPT credits.

- `manifest.json` (written by `scripts/make_card_audio.py`) records each generated
  clip's YarnGPT job ID and Idempotency-Key. Keep it: YarnGPT can't list past jobs.

`audio/prompts/<key>.<lang>.ogg` holds the phone line's fixed prompts (`phone_greeting`,
`phone_ask`, `phone_not_heard`, `phone_menu`, `phone_menu_last`, `phone_goodbye`).
Record them by hand or run `python scripts/make_card_audio.py --prompts`. Missing
prompts are spoken instead.
