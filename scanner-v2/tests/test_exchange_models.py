from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError
from mexc_scanner.exchange.models import Candle, Contract, Ticker
from mexc_scanner.config.settings import load_settings


def candle(**changes):
    values = dict(symbol="BTC_USDT", open_time=datetime(2026, 12, 18, 16, tzinfo=timezone.utc),
                  open=Decimal("100"), high=Decimal("110"), low=Decimal("90"),
                  close=Decimal("105"), volume_contracts=Decimal("0"))
    return Candle(**(values | changes))


def test_close_boundary():
    c = candle()
    assert not c.eligible_for_verification(c.close_time)
    assert c.eligible_for_verification(c.close_time + timedelta(seconds=30))


@pytest.mark.parametrize("changes", [dict(high=Decimal("99")), dict(volume_contracts=Decimal("-1")),
    dict(open_time=datetime(2026, 12, 18, 17, tzinfo=timezone.utc)),
    dict(open_time=datetime(2026, 12, 18, 16)), dict(close=Decimal("NaN"))])
def test_invalid_candle(changes):
    with pytest.raises(ValidationError):
        candle(**changes)


def test_missing_ticker_fields():
    t = Ticker(symbol="BTC_USDT", timestamp_ms=1, last_price=Decimal("100"))
    assert t.open_interest_contracts is None and t.turnover_24h is None


def test_contract_size():
    with pytest.raises(ValidationError):
        Contract(symbol="BTC_USDT", base_coin="BTC", quote_coin="USDT", settle_coin="USDT",
                 contract_size=Decimal("0"), future_type=1, state=0)


def test_exchange_config():
    market = load_settings("config/default.yaml").market
    assert market.requests_per_second == 5
    assert market.close_verification_delay_seconds == 30
