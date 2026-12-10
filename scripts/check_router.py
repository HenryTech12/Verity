"""Run the real Groq router on tests/dev_router.csv and print how its labels compare.

    python scripts/check_router.py --live [--file tests/dev_router.csv] [--delay 0.5]

For writing and checking the router prompt by hand. It is not a test: it calls
Groq (needs ROUTER-ready settings in .env: GROQ_API_KEY and GROQ_MODEL). It prints
a confusion table for `kind`, and the agreement on `area` (question rows only),
`two_questions` and fallbacks. It prints the labels only, never the clean version.

Never run it on eval/test_set.csv: the test set measures, it doesn't tune.
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engine.config import Settings  # noqa: E402
from engine.groq_client import GroqClient  # noqa: E402
from engine.router import KINDS, PROMPT_VERSION, route_status  # noqa: E402


def confusion(pairs: list[tuple[str, str]], labels: tuple[str, ...]) -> str:
    """Rows: expected; columns: what the router said ("none" is a fallback)."""
    cols = list(labels) + ["none"]
    counts = Counter(pairs)
    width = max(len(c) for c in cols + ["expected"]) + 1
    out = ["expected".ljust(width) + "".join(c[:10].rjust(11) for c in cols)]
    for want in labels:
        out.append(want.ljust(width) + "".join(str(counts[(want, got)]).rjust(11) for got in cols))
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--live", action="store_true", help="really call Groq (required)")
    p.add_argument("--file", default="tests/dev_router.csv")
    p.add_argument("--delay", type=float, default=0.5, help="seconds between calls")
    args = p.parse_args(argv)
    if not args.live:
        p.error("this calls Groq; pass --live to confirm")
    if Path(args.file).resolve() == (ROOT / "eval" / "test_set.csv").resolve():
        p.error("never tune the router on the test set")

    settings = Settings.from_env().with_overrides(router="groq")
    if not (settings.groq_api_key and settings.groq_model):
        p.error("set GROQ_API_KEY and GROQ_MODEL in .env")
    client = GroqClient(settings)
    with open(args.file, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    kinds, errors = [], Counter()
    area_ok = area_n = two_ok = 0
    for i, row in enumerate(rows):
        if i and args.delay > 0:
            time.sleep(args.delay)
        start = time.monotonic()
        labels, error = route_status(row["text"], client, settings)
        ms = int((time.monotonic() - start) * 1000)
        got = labels.kind if labels else "none"
        kinds.append((row["kind"], got))
        if error:
            errors[error] += 1
        if labels:
            if row["kind"] == "question":
                area_n += 1
                area_ok += labels.area == row["area"]
            two_ok += labels.two_questions == (row["two_questions"] == "true")
        mark = "" if got == row["kind"] else "  <-- expected " + row["kind"]
        detail = f"{labels.kind}/{labels.area}/{labels.lang}/two={labels.two_questions}" if labels else f"none ({error})"
        print(f"{ms:5d} ms  {detail:45s} {row['text'][:60]}{mark}")

    n = len(rows)
    labelled = n - sum(errors.values())
    print(f"\nmodel {settings.groq_model}, prompt {PROMPT_VERSION}, {n} examples\n")
    print(confusion(kinds, KINDS))
    print(f"\nkind correct: {sum(a == b for a, b in kinds)}/{n}")
    print(f"area correct (question rows with labels): {area_ok}/{area_n}")
    print(f"two_questions correct (rows with labels): {two_ok}/{labelled}")
    print(f"fallbacks: {sum(errors.values())} {dict(errors) if errors else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
