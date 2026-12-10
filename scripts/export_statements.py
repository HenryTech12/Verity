"""Export the INEC statement cards sheet (CSV) to the JSON the engine loads.

Usage:
    python scripts/export_statements.py [--in data/inec_statements/statement_cards.csv]
        [--out data/inec_statements/statement_cards.json] [--include-drafts]

Each card summarises, in our own words, a press release or statement INEC published on
inecnigeria.org, with its date and link. The rules are in scripts/claim_cards.py. Nothing is
written if any row has an error.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.claim_cards import run_export  # noqa: E402


def main(argv=None) -> int:
    return run_export(argv, "statement", str(ROOT / "data/inec_statements/statement_cards.csv"),
                      str(ROOT / "data/inec_statements/statement_cards.json"), __doc__)


if __name__ == "__main__":
    sys.exit(main())
