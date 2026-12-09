"""Label the organisers' claims one at a time, for the rumour sorter.

    python scripts/label_claims.py --labeller 1      # Muiz
    python scripts/label_claims.py --labeller 2      # Wahab

Shows each claim's text, language and channel, but NOT the organisers'
true/false label or the other labeller's answer, so neither can sway you.
Saves after every answer to your own file
(data/training/claims_labeller_<n>.csv), so you can stop and come back, and so
the two labellers never edit the same file at the same time.

When both of you are done:

    python scripts/label_claims.py --merge

copies both files into labeller_1 / labeller_2 of claims_relabelled.csv.
Then agree on the `class` column together wherever you differ.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

CLAIMS = Path("data/training/claims_relabelled.csv")
LABELS = {
    "1": "process_question",
    "2": "event_claim",
    "3": "off_topic_or_partisan",
}
HELP = """
  1  process_question       asks how voting works          ("Abeg, I fit vote without PVC?")
  2  event_claim            says something happened / will  ("Materials arrived late in Ogun")
  3  off_topic_or_partisan  parties, candidates, or not about voting
  b  back one    s  skip    q  save and quit
"""


def mine(n: int) -> Path:
    return CLAIMS.with_name(f"claims_labeller_{n}.csv")


def read_claims(path: Path = CLAIMS) -> list[dict]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def read_labels(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {r["claim_id"]: r["label"] for r in csv.DictReader(f) if r.get("label")}


def write_labels(path: Path, labels: dict[str, str], order: list[str]) -> None:
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["claim_id", "label"])
        for cid in order:
            if cid in labels:
                w.writerow([cid, labels[cid]])
    os.replace(tmp, path)  # never leaves a half-written file


def label(n: int, claims: list[dict], ask=input, out=print) -> dict[str, str]:
    path = mine(n)
    order = [c["claim_id"] for c in claims]
    labels = read_labels(path)
    out(HELP)
    i = next((k for k, cid in enumerate(order) if cid not in labels), len(order))
    history: list[int] = []
    while i < len(order):
        c = claims[i]
        done = sum(cid in labels for cid in order)
        out(f"\n[{done}/{len(order)} labelled]  {c['claim_id']}  ({c.get('language', '')}, {c.get('channel', '')})")
        out(f"  {c['text']}")
        if c["claim_id"] in labels:
            out(f"  (your current label: {labels[c['claim_id']]})")
        key = ask("  1/2/3, b, s, q > ").strip().lower()
        if key == "q":
            break
        if key == "b":
            if history:
                i = history.pop()
            continue
        if key == "s":
            history.append(i)
            i += 1
            continue
        if key not in LABELS:
            out(HELP)
            continue
        labels[c["claim_id"]] = LABELS[key]
        write_labels(path, labels, order)
        history.append(i)
        i += 1
        while i < len(order) and order[i] in labels:  # jump past ones already done
            i += 1
    done = sum(cid in labels for cid in order)
    out(f"\nSaved {done}/{len(order)} labels to {path}.")
    if done < len(order):
        missing = [cid for cid in order if cid not in labels]
        out(f"Still to do: {len(missing)} (first: {missing[0]}). Run the same command to continue.")
    return labels


def merge(claims_path: Path = CLAIMS) -> int:
    claims = read_claims(claims_path)
    fields = list(claims[0].keys())
    l1, l2 = read_labels(mine(1)), read_labels(mine(2))
    for c in claims:
        if c["claim_id"] in l1:
            c["labeller_1"] = l1[c["claim_id"]]
        if c["claim_id"] in l2:
            c["labeller_2"] = l2[c["claim_id"]]
        if c.get("labeller_1") and c["labeller_1"] == c.get("labeller_2") and not c.get("class"):
            c["class"] = c["labeller_1"]  # agreed: fill class; disagreements stay blank to settle together
    tmp = claims_path.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(claims)
    os.replace(tmp, claims_path)
    both = [c for c in claims if c.get("labeller_1") and c.get("labeller_2")]
    agree = sum(c["labeller_1"] == c["labeller_2"] for c in both)
    print(f"labeller_1: {len(l1)}  labeller_2: {len(l2)}  both: {len(both)}  agree: {agree}")
    if both:
        print(f"agreement: {100 * agree / len(both):.1f}%  -> settle the {len(both) - agree} disagreements in `class`")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--labeller", type=int, choices=(1, 2))
    g.add_argument("--merge", action="store_true")
    args = p.parse_args(argv)
    if not CLAIMS.is_file():
        print(f"{CLAIMS} not found; run this from the repo root.", file=sys.stderr)
        return 1
    if args.merge:
        return merge()
    try:
        label(args.labeller, read_claims())
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Everything answered so far is saved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
