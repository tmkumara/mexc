"""Logging to stdout (systemd/journald picks it up)."""

import logging
import sys


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
        force=True,
    )
    for noisy in ("aiohttp", "apscheduler", "httpx", "telegram"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
