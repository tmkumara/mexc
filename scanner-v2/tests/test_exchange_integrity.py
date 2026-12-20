from decimal import Decimal
from datetime import timedelta
import pytest
from mexc_scanner.exchange.candles import parse_candles
from mexc_scanner.exchange.integrity import validate_series

ROWS = parse_candles("BTC_USDT", dict(time=[1797609600, 1797624000], open=[100,101], high=[110,111], low=[90,91], close=[105,106], vol=[0,12]))
CLOCK = ROWS[-1].close_time + timedelta(seconds=30)


def test_valid():
    validate_series(ROWS, "BTC_USDT", CLOCK, min_count=2)


@pytest.mark.parametrize("rows,symbol,clock,count,delay", [
    ((), "BTC_USDT", CLOCK, 1, 30),
    (ROWS, "BTC_USDT", CLOCK, 3, 30),
    (ROWS, "ETH_USDT", CLOCK, 2, 30),
    (ROWS, "BTC_USDT", CLOCK-timedelta(seconds=1), 2, 30),
    (ROWS, "BTC_USDT", CLOCK.replace(tzinfo=None), 2, 30),
    (ROWS, "BTC_USDT", CLOCK, 0, 30),
    (ROWS, "BTC_USDT", CLOCK, 2, -1),
    (ROWS[::-1], "BTC_USDT", CLOCK, 2, 30),
    ((ROWS[0], ROWS[0]), "BTC_USDT", CLOCK, 2, 30),
    ((ROWS[0], ROWS[1].model_copy(update={"open_time": ROWS[1].open_time+timedelta(hours=4)})), "BTC_USDT", CLOCK+timedelta(hours=4), 2, 30),
    ((ROWS[0].model_copy(update={"high": Decimal("1")}), ROWS[1]), "BTC_USDT", CLOCK, 2, 30),
])
def test_invalid(rows, symbol, clock, count, delay):
    with pytest.raises(ValueError):
        validate_series(rows, symbol, clock, count, delay)
