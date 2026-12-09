"""Poll Verity's Instagram posts for new comments and reply, by hand.

Usage:
    python scripts/instagram_poll.py --once                    # one poll, then exit
    python scripts/instagram_poll.py                           # keep polling every IG_POLL_SECONDS
    python scripts/instagram_poll.py --once --answer-backlog   # also answer comments that existed
                                                               # before the first poll (for a demo)

Needs IG_USER_ID, IG_TOKEN and IG_HANDLE in .env. Don't run this while the server's own
poller is running (IG_POLL_SECONDS > 0): both share the same seen-store, so nothing is
answered twice, but they would compete for Meta's rate limit.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from channels.instagram import InstagramHandler, SeenStore  # noqa: E402
from channels.instagram_api import InstagramClient  # noqa: E402
from engine.config import Settings  # noqa: E402
from engine.service import Verity  # noqa: E402


def main(argv=None, client=None, verity=None, settings=None, sleep=time.sleep) -> int:
    parser = argparse.ArgumentParser(description="Reply to new comments on Verity's Instagram posts.")
    parser.add_argument("--once", action="store_true", help="poll once and exit")
    parser.add_argument("--answer-backlog", action="store_true",
                        help="on the first run, answer existing comments instead of skipping them")
    args = parser.parse_args(argv)

    settings = settings or Settings.from_env()
    if not settings.instagram_enabled:
        print("Set IG_USER_ID and IG_TOKEN in .env first.")
        return 1
    verity = verity or Verity(settings)
    handler = InstagramHandler(verity, client or InstagramClient(settings), settings, SeenStore(settings.log_db))
    handler.answer_backlog = args.answer_backlog
    while True:
        counts = handler.poll_once()
        print(json.dumps(counts, sort_keys=True))
        if args.once:
            return 0
        sleep(handler.interval)


if __name__ == "__main__":
    sys.exit(main())
