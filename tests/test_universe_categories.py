import pytest
from types import SimpleNamespace
from mexc_scanner.universe import classify

@pytest.mark.parametrize('tags,expected', [
    (['mc-trade-zone-Stock'], 'non_crypto'),
    (['mc-trade-zone-tradfi', 'mc-trade-zone-DeFi'], 'non_crypto'),
    (['mc-trade-zone-layer2'], 'crypto'),
    (['mc-trade-zone-MEME'], 'crypto'),
    (['mc-trade-zone-0fees'], 'review'),
    (['mc-trade-zone-mainly'], 'review'),
    (['mc-trade-zone-ai'], 'review'),
    ([], 'review'),
])
def test_categories(tags, expected):
    c = SimpleNamespace(symbol='XYZ_USDT', base_coin='XYZ', categories=tags)
    assert classify(c, {}) == expected

def test_override():
    c = SimpleNamespace(symbol='XYZ_USDT', base_coin='XYZ', categories=[])
    assert classify(c, {'XYZ_USDT': 'crypto'}) == 'crypto'
    c.categories = ['mc-trade-zone-Stock']
    assert classify(c, {'XYZ_USDT': 'crypto'}) == 'non_crypto'
