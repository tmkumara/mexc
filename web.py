"""Dashboard server.

    python web.py      # http://localhost:8080, password from DASHBOARD_PASSWORD
"""

import logging

from aiohttp import web

from app import db
from app.config import load_settings
from app.logging_setup import setup_logging
from app.webapi import make_app


def main() -> None:
    s = load_settings()
    setup_logging(s.log_level)
    if not s.dashboard_password:
        raise SystemExit("Set DASHBOARD_PASSWORD in .env first")
    conn = db.connect(s.db_path)
    db.init_db(conn)
    logging.getLogger("web").info("Dashboard on port %d", s.dashboard_port)
    web.run_app(make_app(conn, s.dashboard_password, s.dashboard_secret), port=s.dashboard_port)


if __name__ == "__main__":
    main()
