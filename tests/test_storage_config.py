import pytest
from pydantic import ValidationError
from mexc_scanner.config.settings import StorageSettings, load_settings


def test_storage_defaults():
    s = StorageSettings(directory="data")
    assert s.market_db == "market.db" and s.research_db == "research.db"
    assert s.journal_mode == "WAL" and s.synchronous == "FULL"
    assert s.foreign_keys is True and s.writer_queue_capacity == 1000


def test_storage_yaml():
    assert load_settings("config/default.yaml").storage == StorageSettings(directory="data")


@pytest.mark.parametrize("changes", [
    {"market_db": "../market.db"}, {"research_db": "MARKET.db"},
    {"backup_directory": ".."}, {"journal_mode": "DELETE"},
    {"synchronous": "OFF"}, {"foreign_keys": False},
    {"busy_timeout_ms": 0}, {"writer_queue_capacity": 0},
    {"priority_snapshot_retention_days": 0}, {"directory": " "},
])
def test_invalid_storage(changes):
    with pytest.raises(ValidationError):
        StorageSettings.model_validate({"directory": "data", **changes})
