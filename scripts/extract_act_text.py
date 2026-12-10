"""Rebuild sources/inec/Electoral-Act-2026.txt from the PDF, without the margin notes.

The Act's PDF prints section headings in the right margin. Plain `pdftotext` interleaves those
headings with the body text, which breaks sentences ("...shall vest in the Proprietary rights in
the voters' card Commission."). This keeps only words that start left of the margin column
(x < 474 points; the headings start at x = 475.4), one PDF line per text line, and separates
pages with form feeds. Needs `pdftotext` (poppler-utils).

    python scripts/extract_act_text.py
"""

from __future__ import annotations

import html
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PDF = ROOT / "sources" / "inec" / "Electoral-Act-2026.pdf"
OUT = ROOT / "sources" / "inec" / "Electoral-Act-2026.txt"
MARGIN_X = 474.0


def body_text(bbox_html: str) -> str:
    pages = []
    for page in re.split(r"<page [^>]*>", bbox_html)[1:]:
        lines = []
        for line in re.findall(r"<line[^>]*>(.*?)</line>", page, re.S):
            words = re.findall(r'<word xMin="([\d.]+)"[^>]*>(.*?)</word>', line)
            keep = [html.unescape(w) for x, w in words if float(x) < MARGIN_X]
            if keep:
                lines.append(" ".join(keep))
        pages.append("\n".join(lines))
    return "\n\f".join(pages) + "\n"


def main() -> None:
    bbox = subprocess.run(["pdftotext", "-bbox-layout", str(PDF), "-"],
                          check=True, capture_output=True, text=True).stdout
    OUT.write_text(body_text(bbox), encoding="utf-8")
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
