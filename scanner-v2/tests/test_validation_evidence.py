from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json

import pytest

from mexc_scanner.batch_context import overview
from mexc_scanner.indicators import rsi_series
from mexc_scanner.validation_evidence import BAR, expected_open, focused


def sample(clock):
    last = expected_open(clock)
    closes = [str(100 + i % 13 - i % 7) for i in range(210)]
    rows = [[(last - BAR * (209 - i)).isoformat(), close, str(int(close) + 1),
             str(int(close) - 1), close] for i, close in enumerate(closes)]
    return dict(as_of=clock.isoformat(), dashboard_candles={'BTC_USDT': rows},
                validation_volume_contracts={'BTC_USDT': ['0'] * len(rows)}), closes


def test_history_uses_warmup_and_preserves_measured_zero():
    clock = datetime(2026, 12, 28, 4, 0, 30, tzinfo=timezone.utc)
    s, closes = sample(clock)
    result = focused(s, 'BTC_USDT')
    assert not result['blockers']
    assert result['expected_close'] == '2026-12-28T04:00:00+00:00'
    expected = rsi_series(map(Decimal, closes))
    assert [r[1] for r in result['data']] == list(map(str, expected[-60:]))
    assert result['data'][-1][-1] == '0'
    assert result['volume_units'] == 'contracts'
    del s['validation_volume_contracts']
    result = focused(s, 'BTC_USDT')
    assert result['volume_units'] is None and result['data'][-1][-1] is None
    for point in result['structure']['swings']:
        assert datetime.fromisoformat(point['confirmed_at']) == datetime.fromisoformat(point['pivot_time']) + 3 * BAR


@pytest.mark.parametrize('change,code', [
    (lambda rows: rows.pop(-2), 'CANDLE_ORDER_OR_GAP'),
    (lambda rows: rows.pop(), 'LATEST_CANDLE_MISSING'),
    (lambda rows: rows.insert(-1, rows[-2]), 'DUPLICATE_CANDLE'),
    (lambda rows: rows[-1].__setitem__(2, 'NaN'), 'INVALID_CANDLE'),
    (lambda rows: rows[-1].__setitem__(0, '2026-12-28T04:00:00+00:00'), 'INCOMPLETE_CANDLE'),
])
def test_invalid_history_blocks_derived_evidence(change, code):
    s, _ = sample(datetime(2026, 12, 28, 4, 0, 30, tzinfo=timezone.utc))
    change(s['dashboard_candles']['BTC_USDT'])
    result = focused(s, 'BTC_USDT')
    assert code in result['blockers']
    assert result['data'] is result['divergences'] is None


def test_compact_size_preserves_complete_screening(tmp_path):
    clock = datetime.now(timezone.utc)
    rows = [{'symbol': f'S{i}_USDT', 'score': i} for i in range(100)]
    frames = {row['symbol']: {'1H': {'detail': 'x' * 200}} for row in rows}
    snapshot = dict(as_of=clock.isoformat(), ranked=rows, research_alerts=rows[::2],
                    ai_eligible=list(frames), timeframes=frames)
    (tmp_path / 'summary.json').write_text(json.dumps(snapshot))
    old = overview(tmp_path)
    compact = overview(tmp_path, compact=True)
    assert compact['ranked'] == rows and compact['research_alerts'] == rows[::2]
    assert compact['unique_symbol_count'] == 100
    assert len(json.dumps(compact)) < len(json.dumps(old)) / 2

def test_verified_tick_uses_exact_decimal_alignment():
    from mexc_scanner.validation_evidence import check_tick

    snapshot = {'contract_risk': {'BTC_USDT': {'priceUnit': '0.05'}}}
    assert check_tick(snapshot, 'BTC_USDT', ['100.10', '99.90'])
    assert not check_tick(snapshot, 'ETH_USDT', ['1'])
    with pytest.raises(ValueError, match='invalid tick alignment'):
        check_tick(snapshot, 'BTC_USDT', ['100.100000000000000001'])

@pytest.mark.parametrize('second_price,second_rsi,expected', [
    ('88', '40', 'regular_bullish'),
    ('92', '20', 'hidden_bullish'),
    ('88', '20', None),
    ('90', '40', None),
])
def test_divergence_requires_confirmed_pivots_and_opposing_rsi(
    monkeypatch, second_price, second_rsi, expected
):
    from mexc_scanner import validation_evidence as module

    clock = datetime(2026, 12, 28, 4, 0, 30, tzinfo=timezone.utc)
    s, _ = sample(clock)
    rows = s['dashboard_candles']['BTC_USDT']
    for row in rows:
        row[1:] = ['100', '105', '95', '100']
    rows[200][3], rows[206][3] = '90', second_price
    rows[209][3] = '80'  # Has no right-hand confirmation bars.
    values = [Decimal('50')] * len(rows)
    values[200], values[206], values[209] = map(Decimal, ('30', second_rsi, '99'))
    monkeypatch.setattr(module, 'rsi_series', lambda _: values)
    result = focused(s, 'BTC_USDT')
    swings = result['structure']['swings']
    assert [point['pivot_time'] for point in swings] == [rows[200][0], rows[206][0]]
    assert [item['kind'] for item in result['divergences']] == ([expected] if expected else [])
