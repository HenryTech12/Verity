"""Fetch the public datasets the trained models use into data/external/ (not committed).

    pip install -r training/requirements.txt
    huggingface-cli login            # FLORES+ is gated: accept its terms on the dataset page first
    python training/download_data.py --flores
    python training/download_data.py --naijasenti   # research variant of the language detector only

Eng-PidginEdu: download it from its dataset page and save it as
data/external/eng_pidginedu.csv with the columns `english,pidgin` (or `en,pcm`).

Before running, check the dataset IDs, configuration names and column names
below against each dataset's page: they are written from memory of those pages
and datasets get renamed. The script prints what it wrote, so a wrong name shows
up as an error or an empty file.

Licences (Models and data tab): FLORES-200 CC BY-SA 4.0 (share-alike);
Eng-PidginEdu CC BY 4.0; NaijaSenti CC BY-NC-SA 4.0, and the AfriSenti authors
forbid commercial use and use by state actors without their approval, so it goes
only into the research variant and is never shipped.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/external"

# Check these against the dataset pages before relying on them.
FLORES_DATASET = "openlanguagedata/flores_plus"
FLORES_CONFIGS = {"eng_Latn": "eng_Latn.txt", "yor_Latn": "yor_Latn.txt", "hau_Latn": "hau_Latn.txt",
                  "ibo_Latn": "ibo_Latn.txt"}
FLORES_SPLITS = ("dev", "devtest")
FLORES_TEXT_COLUMN = "text"
NAIJASENTI_DATASET = "HausaNLP/NaijaSenti-Twitter"
NAIJASENTI_CONFIGS = {"hau": "hau.txt", "ibo": "ibo.txt", "pcm": "pcm.txt", "yor": "yor.txt"}
NAIJASENTI_TEXT_COLUMN = "tweet"

URL = re.compile(r"https?://\S+|www\.\S+")
HANDLE = re.compile(r"@\w+")


def _load(dataset: str, config: str, split: str):
    from datasets import load_dataset

    return load_dataset(dataset, config, split=split)


def download_flores(out: Path = OUT / "flores") -> None:
    out.mkdir(parents=True, exist_ok=True)
    for config, name in FLORES_CONFIGS.items():
        lines = []
        for split in FLORES_SPLITS:
            lines += [row[FLORES_TEXT_COLUMN].strip() for row in _load(FLORES_DATASET, config, split)]
        # Same order in every language, so line i is the same sentence everywhere
        # (train_langid.py keeps translations of one sentence on one side of the split).
        (out / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{out / name}: {len(lines)} sentences")


def download_naijasenti(out: Path = OUT / "naijasenti") -> None:
    out.mkdir(parents=True, exist_ok=True)
    for config, name in NAIJASENTI_CONFIGS.items():
        lines = []
        for row in _load(NAIJASENTI_DATASET, config, "train"):
            text = " ".join(HANDLE.sub(" ", URL.sub(" ", row[NAIJASENTI_TEXT_COLUMN])).split())
            if text:
                lines.append(text)  # usernames and links removed before anything is saved
        (out / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{out / name}: {len(lines)} tweets")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Download the training datasets into data/external/.")
    p.add_argument("--flores", action="store_true")
    p.add_argument("--naijasenti", action="store_true")
    args = p.parse_args(argv)
    if not (args.flores or args.naijasenti):
        p.error("choose --flores and/or --naijasenti")
    try:
        import datasets  # noqa: F401
    except ImportError:
        print("Install the training requirements first: pip install -r training/requirements.txt", file=sys.stderr)
        return 1
    if args.flores:
        download_flores()
    if args.naijasenti:
        download_naijasenti()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    note = OUT / "DOWNLOADED.txt"
    with open(note, "a", encoding="utf-8") as f:
        if args.flores:
            f.write(f"{stamp} {FLORES_DATASET} {sorted(FLORES_CONFIGS)}\n")
        if args.naijasenti:
            f.write(f"{stamp} {NAIJASENTI_DATASET} {sorted(NAIJASENTI_CONFIGS)}\n")
    print(f"dataset versions recorded in {note}")
    if not (OUT / "eng_pidginedu.csv").is_file():
        print("Eng-PidginEdu is not downloaded yet: save it as data/external/eng_pidginedu.csv "
              "(columns english,pidgin).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
