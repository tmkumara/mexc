import json
import subprocess
import sys
import tomllib
from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError
from mexc_scanner.config.settings import Settings, load_settings

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "config/default.yaml"


def run(*args):
    return subprocess.run([sys.executable, "-m", "mexc_scanner", *args],
                          cwd=ROOT, capture_output=True, text=True, timeout=30)


def test_default_settings():
    settings = load_settings(DEFAULT)
    assert settings.market.exchange == "MEXC"
    assert settings.market.timeframe == "4h"


@pytest.mark.parametrize("key,value", [("timeframe", "1h"), ("unknown", True), ("exchange", "OTHER")])
def test_invalid_settings(key, value):
    data = load_settings(DEFAULT).model_dump(mode="json")
    data["market"][key] = value
    with pytest.raises(ValidationError):
        Settings.model_validate(data)


def test_version():
    result = run("--version")
    assert result.returncode == 0
    with (ROOT / "pyproject.toml").open("rb") as project:
        expected = tomllib.load(project)["project"]["version"]
    assert result.stdout.strip() == expected


@pytest.mark.parametrize("command", ["--help", "check-config", "health"])
def test_cli_success(command):
    result = run(command)
    assert result.returncode == 0, result.stderr


def test_start_json_logging():
    result = run("start")
    assert result.returncode == 0, result.stderr
    rows = [json.loads(line) for line in result.stderr.splitlines()]
    assert len(rows) == 1
    assert rows[0]["level"] == "INFO"
    assert datetime.fromisoformat(rows[0]["timestamp"]).utcoffset().total_seconds() == 0


def test_custom_config(tmp_path):
    path = tmp_path / "custom.yaml"
    path.write_bytes(DEFAULT.read_bytes())
    assert run("--config", str(path), "check-config").returncode == 0


@pytest.mark.parametrize("content", ["invalid: true", "market: [", ""])
def test_invalid_config_file(tmp_path, content):
    path = tmp_path / "invalid.yaml"
    path.write_text(content, encoding="utf-8")
    assert run("--config", str(path), "check-config").returncode == 1


def test_missing_config(tmp_path):
    assert run("--config", str(tmp_path / "missing.yaml"), "health").returncode == 1


def test_unknown_command():
    assert run("unknown").returncode == 2


def test_logging_filter_and_exceptions():
    code = """import logging
from mexc_scanner.core.logging import configure_logging
configure_logging('INFO')
configure_logging('INFO')
logger = logging.getLogger('test')
logger.debug('hidden')
logger.info('visible')
try:
    raise RuntimeError('sample')
except RuntimeError:
    logger.exception('failure')
"""
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    rows = [json.loads(line) for line in result.stderr.splitlines()]
    assert len(rows) == 2
    assert rows[0]["message"] == "visible"
    assert "RuntimeError: sample" in rows[1]["exception"]


def test_invalid_log_level():
    from mexc_scanner.core.logging import configure_logging
    with pytest.raises(ValueError):
        configure_logging("INVALID")
