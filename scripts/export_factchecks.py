"""Export the fact-check cards sheet (CSV) to the JSON the engine loads.

Usage:
    python scripts/export_factchecks.py [--in data/factchecks/factcheck_cards.csv]
        [--out data/factchecks/factcheck_cards.json] [--publishers data/factchecks/publishers.csv] [--include-drafts]

Every card must come from an IFCN-verified publisher whose terms a teammate has read and whose
permission is not_needed or granted (publishers.csv), with verified_on_page set: the reviewer
confirmed the date and rating on the publisher's own page. The rules are in scripts/claim_cards.py.
Nothing is written if any row has an error.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.claim_cards import run_export  # noqa: E402


def main(argv=None) -> int:
    return run_export(argv, "factcheck", str(ROOT / "data/factchecks/factcheck_cards.csv"),
                      str(ROOT / "data/factchecks/factcheck_cards.json"), __doc__)


if __name__ == "__main__":
    sys.exit(main())
