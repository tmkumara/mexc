"""Entry point kept for the server's existing `mexc-bot` systemd service
(ExecStart=python main.py). Runs the pattern worker."""

import asyncio

from worker import main

if __name__ == "__main__":
    asyncio.run(main(once=False))
