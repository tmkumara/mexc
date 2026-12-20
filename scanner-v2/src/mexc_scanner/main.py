"""Application initialization only."""
import logging
from mexc_scanner.config.settings import Settings
from mexc_scanner.core.logging import configure_logging


def initialize(settings: Settings) -> None:
    configure_logging(settings.app.log_level)
    logging.getLogger(__name__).info("Application initialized; scanner runtime not implemented")
