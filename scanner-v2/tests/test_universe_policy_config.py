import pytest
from pydantic import ValidationError
from mexc_scanner.config.settings import UniverseSettings, load_settings


def test_default_universe_policy():
    u = load_settings('config/default.yaml').universe
    assert (u.turnover, u.oi, u.spread_pct, u.candles, u.age_seconds) == ('1000000', '500000', '0.20', 200, 120)


@pytest.mark.parametrize('kwargs', [{'turnover':'NaN'}, {'oi':'-1'}, {'spread_pct':'invalid'}, {'candles':199}, {'age_seconds':0}, {'overrides':{'X_USDT':'unknown'}}])
def test_invalid_policy(kwargs):
    with pytest.raises(ValidationError):
        UniverseSettings(**kwargs)
