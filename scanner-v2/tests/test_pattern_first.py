"""Synthetic causality and safety checks. No connected exchange or Telegram."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
import json

import pytest

from mexc_scanner import pattern_first as pf
from mexc_scanner.validation_evidence import BAR

CLOSE = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)
CLOCK = CLOSE + timedelta(minutes=2)
S = 'XYZ_USDT'


def fixture(short=False):
    rows = []
    for i in range(210):
        mid = 97 + (i % 8 if i % 8 <= 4 else 8 - i % 8) / 2
        high = {134: 130, 150: 120, 166: 110}.get(i, mid+1)
        rows.append([mid, high, mid-1, mid])
    rows[-1] = [98, 103, 97, 102]
    if short:
        rows = [[200-o,200-l,200-h,200-c] for o,h,l,c in rows]
    data = [[(CLOSE - (210-i)*BAR).isoformat(), *map(str, prices)] for i, prices in enumerate(rows)]
    direction = 'bearish' if short else 'bullish'
    frames = {name: dict(open_time=datetime.fromtimestamp(
        (int(CLOCK.timestamp())//step-1)*step, timezone.utc).isoformat(),
        count=220, trend='mixed', close=100, ema50=100, ema200=100)
        for name, step in [('1H', 3600), ('1D', 86400)]}
    risk = dict(symbol=S, ticker_at_ms=int(CLOCK.timestamp()*1000), priceUnit='0.1',
                estimated_oi_usdt='600000', turnover_24h_usdt='2000000', spread_pct='0.10')
    symbols = [S, *pf.BENCHMARKS]
    # Both benchmarks have the same confirmed structure; no external price data.
    return dict(as_of=CLOCK.isoformat(), publication_delay_seconds=30,
                coverage={'errors': {}}, market_regime={'regime': 'mixed'},
                ai_eligible=symbols, contract_risk={S: risk},
                dashboard_candles={name: deepcopy(data) for name in symbols},
                validation_volume_contracts={name: ['100']*210 for name in symbols},
                timeframes={name: deepcopy(frames) for name in symbols},
                ranked=[dict(symbol=S, direction=direction, score=100,
                             patterns=['range_break_down' if short else 'range_break_up'])],
                research_alerts=[])


@pytest.mark.parametrize('short', [False, True])
def test_exact_prefix_geometry_and_three_pivots(short):
    s = fixture(short)
    before = json.dumps(s, sort_keys=True)
    report = pf.screen(s)
    assert report['review_symbols'] == report['unique_symbols'] == 1
    item, = report['items']
    assert item['state'] == 'CONFIRMED' and not item['blockers']
    plan = item['hypothesis']
    assert D(plan['reference']) == 100
    assert list(map(D, plan['targets'])) == list(map(D, ['90.1','80.1','70.1'] if short
                                                        else ['109.9','119.9','129.9']))
    assert D(plan['stop']) == (D('104.1') if short else D('95.9'))
    assert D(plan['gross_r'][0]) == D('2.4146')
    assert json.dumps(s, sort_keys=True) == before
    assert pf.screen(s) == report


def test_pattern_union_no_top_three_or_candle_only():
    s = fixture()
    s['ranked'][0]['patterns'].extend(['range_break_up', 'hammer', 'choch_bullish'])
    s['research_alerts'] = [dict(symbol=S, direction='bullish', pattern='range_break_up'),
                            dict(symbol='NONE_USDT', kind='strong_move')]
    for i in range(1, 27):
        name = 'X%d_USDT' % i
        for section in ('dashboard_candles', 'validation_volume_contracts', 'timeframes'):
            s[section][name] = deepcopy(s[section][S])
        s['ai_eligible'].append(name)
        s['contract_risk'][name] = dict(s['contract_risk'][S], symbol=name)
        s['research_alerts'].append(dict(symbol=name, direction='bullish', pattern='range_break_up'))
    s['timeframes'][S]['1H'].update(trend='bearish', close=98, ema50=99)
    report = pf.screen(s)
    assert report['unique_symbols'] == report['matches'] == 27
    assert report['review_symbols'] == 26
    assert report['items'][-1]['symbol'] == S
    assert '1H_OPPOSES' in report['items'][-1]['blockers']


@pytest.mark.parametrize('case', [
    'tick', 'volume', 'last_volume', 'future', 'gap', 'short', 'no_ticker', 'tick_alignment',
    'prices', 'timeframe', 'inconsistent_ema', 'stop_distance', 'unconfirmed', 'bitcoin', 'eth', 'turnover', 'eligibility',
    'unknown_regime', 'market_opposes', 'conflict', 'symbol_mismatch', 'oi', 'weak_rr',
    'no_targets', 'already_hit', 'stop_hit', 'spread', 'geometric_error', 'scan_error'])
def test_cannot_sneak_into_review(case):
    s = fixture()
    bars = s['dashboard_candles'][S]
    contract = s['contract_risk'][S]
    if case == 'tick':
        contract['priceUnit'] = 'NaN'
    elif case == 'volume':
        s['validation_volume_contracts'].pop(S)
    elif case == 'last_volume':
        s['validation_volume_contracts'][S][-1] = '0'
    elif case == 'future':
        bars[-1][0] = CLOSE.isoformat()
    elif case == 'gap':
        bars[-6][0] = bars[-7][0]
    elif case == 'short':
        del bars[:20]
    elif case == 'no_ticker':
        contract['ticker_at_ms'] -= 121000
    elif case == 'tick_alignment':
        contract['priceUnit'] = '0.3'
    elif case == 'prices':
        bars[-1][3] = '110'
    elif case == 'timeframe':
        s['timeframes'][S]['1D']['open_time'] = CLOSE.isoformat()
    elif case == 'inconsistent_ema':
        s['timeframes'][S]['1H']['trend'] = 'bullish'
    elif case == 'stop_distance':
        for row in bars[-18:-1]:
            if D(row[3]) == 96:
                row[3] = '94.5'
    elif case == 'unconfirmed':
        bars[-1][-1] = '99'  # breakout by wick only
    elif case == 'bitcoin':
        del s['dashboard_candles']['BTC_USDT']
    elif case == 'eth':
        del s['timeframes']['ETH_USDT']['1D']
    elif case == 'turnover':
        contract['turnover_24h_usdt'] = '1000'
    elif case == 'eligibility':
        s['ai_eligible'].remove(S)
    elif case == 'unknown_regime':
        s['market_regime']['regime'] = 'unknown'
    elif case == 'market_opposes':
        s['market_regime']['regime'] = 'bearish'
    elif case == 'conflict':
        s['research_alerts'].append(dict(symbol=S, pattern='rising_wedge', direction='bearish'))
    elif case == 'symbol_mismatch':
        contract['symbol'] = 'OTH_USDT'
    elif case == 'oi':
        contract['estimated_oi_usdt'] = None
    elif case == 'weak_rr':
        bars[166][2] = '104'
    elif case == 'no_targets':
        bars[166][2] = '100'
    elif case == 'already_hit':
        bars[-1][2] = '111'
    elif case == 'stop_hit':
        bars[-1][3] = '93'
    elif case == 'spread':
        contract['spread_pct'] = '0.5'
    elif case == 'geometric_error':
        s['geometric_errors'] = {S: 'exception'}
    elif case == 'scan_error':
        s['coverage']['errors'] = {S: 'failure'}
    report = pf.screen(s)
    assert report['review_symbols'] == 0, report
    assert all(item['blockers'] for item in report['items'])
    if case == 'weak_rr':
        assert 'NEAR_OBSTACLE_BEFORE_1R' in report['blockers']
    if case == 'no_targets':
        assert 'FEWER_THAN_THREE_PIVOTS' in report['blockers']


def test_missing_screen_is_not_zero():
    s = fixture()
    s.pop('ranked')
    with pytest.raises((KeyError, ValueError)):
        pf.screen(s)


def test_forming_not_promoted_and_opposing_plans_are_blocked(monkeypatch):
    s = fixture()
    s['ranked'] = []
    s['research_alerts'] = [dict(symbol=S, direction='bullish', pattern='double_bottom')]
    monkeypatch.setattr(pf, 'detect', lambda *_: [])
    monkeypatch.setattr(pf, 'geometric', lambda bars: [
        dict(pattern='double_bottom', direction='bullish', status='forming', trigger=108)])
    r = pf.screen(s)
    assert r['review_symbols'] == 0 and r['watch_symbols'] == 1
    assert r['items'][0]['state'] == 'FORMING'
    assert 'hypothesis' not in r['items'][0]


def test_different_triggers_are_not_resolved_by_score(monkeypatch):
    s = fixture()
    s['ranked'][0]['patterns'] = ['double_bottom']
    monkeypatch.setattr(pf, 'detect', lambda *_: [])
    monkeypatch.setattr(pf, 'geometric', lambda bars: [
        dict(pattern='double_bottom', direction='bullish', status='broken_out', trigger=t)
        for t in (99,100)])
    assert pf.screen(s)['blockers'] == {'AMBIGUOUS_GEOMETRY': 1}


def test_corrupt_member_cannot_hide_other_symbol():
    s = fixture()
    s['ranked'].append(dict(symbol='AAA_USDT', direction='bullish', patterns=['range_break_up']))
    s['ai_eligible'].append('AAA_USDT')
    s['dashboard_candles']['AAA_USDT'] = [['invalid']]
    report = pf.screen(s)
    assert report['matches'] == 2 and report['review_symbols'] == 1
    assert report['items'][1]['state'] == 'UNVERIFIED'


def test_concrete_reasons_not_rank_or_label():
    s = fixture()
    s['ranked'][0]['patterns'] += ['double_bottom', 'double_bottom']
    s['ranked'][0]['score'] = 0
    r = pf.screen(s)
    assert r['unique_symbols'] == 1 and r['matches'] == 2
    assert r['items'][0]['pattern'] == 'range_break_up'
    assert r['items'][1]['blockers'] == ['NOT_REPRODUCED']


def test_block_earliest_1h_1d_data_even_at_utc_boundary():
    s = fixture()
    s['timeframes']['BTC_USDT']['1H']['open_time'] = (CLOSE-2*timedelta(hours=1)).isoformat()
    assert pf.screen(s)['global_blockers'] == ['BTC_USDT_INCOMPLETE']


def test_mcp_shadow_tool_is_get_only(monkeypatch):
    from mexc_scanner import mcp_server
    monkeypatch.delenv('MEXC_MCP_ENABLE_WRITES', raising=False)
    monkeypatch.setattr(mcp_server, 'bridge', lambda path: path)
    digest = '1'*64
    assert mcp_server.get_pattern_first_screen(digest, 10) == '/v1/pattern-shadow/' + digest + '/10'
    for invalid, offset in [('bad',0), ('../'*25,0), (digest, -1), (digest,100001)]:
        with pytest.raises(ValueError):
            mcp_server.get_pattern_first_screen(invalid, offset)


def test_publish_paged_and_pinned(tmp_path, monkeypatch):
    from mexc_scanner import ai_bridge, pattern_report as report
    monkeypatch.setattr(ai_bridge.time, 'time', CLOCK.timestamp)
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return CLOCK
    monkeypatch.setattr(report, 'datetime', Frozen)
    monkeypatch.setattr(report, 'PAGE', 1)
    snap = fixture()
    snap['ranked'][0]['patterns'].append('double_bottom')
    source = tmp_path / 'summary.json'
    data = json.dumps(snap)
    source.write_text(data)
    digest = ai_bridge.snapshot(tmp_path)[0]
    out = report.build(tmp_path)
    assert not (tmp_path / report.FILE).exists()
    assert report.build(tmp_path, publish=True) == out
    assert sorted(p.name for p in tmp_path.iterdir()) == [report.FILE, 'summary.json']
    first, last = [report.page(tmp_path, digest, i) for i in [0, 1]]
    assert first['next_offset'] == 1 and last['next_offset'] is None
    assert first['report_id'] == last['report_id']
    assert first['items'] + last['items'] == out['items']
    assert source.read_text() == data
    for position in (-1, 2):
        with pytest.raises(ValueError):
            report.page(tmp_path, digest, position)
    source.write_text(data + ' ')
    with pytest.raises(ValueError, match='snapshot mismatch'):
        report.page(tmp_path, digest, 0)
    with pytest.raises(ValueError, match='snapshot mismatch'):
        report.page(tmp_path, ai_bridge.snapshot(tmp_path)[0], 0)


def test_stale_cross_boundary_and_digest_change(tmp_path, monkeypatch):
    from mexc_scanner import ai_bridge, pattern_report as report
    snap = fixture()
    source = tmp_path / 'summary.json'
    source.write_text(json.dumps(snap))
    monkeypatch.setattr(ai_bridge.time, 'time', lambda: CLOCK.timestamp()+901)
    with pytest.raises(ValueError, match='stale snapshot'):
        report.build(tmp_path, publish=True)
    assert not (tmp_path / report.FILE).exists()
    r = dict(as_of=(CLOSE+BAR-timedelta(seconds=1)).isoformat(), close=CLOSE.isoformat(),
             publication_delay_seconds=30)
    assert report.current(r, CLOSE + BAR + timedelta(seconds=10))
    assert not report.current(r, CLOSE + BAR + timedelta(seconds=30))
    monkeypatch.setattr(ai_bridge.time, 'time', CLOCK.timestamp)
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return CLOCK
    monkeypatch.setattr(report, 'datetime', Frozen)
    original = pf.screen
    def changed(s):
        source.write_text(json.dumps(snap)+' ')
        return original(s)
    monkeypatch.setattr(pf, 'screen', changed)
    with pytest.raises(ValueError, match='snapshot mismatch'):
        report.build(tmp_path, publish=True)
    assert [p.name for p in tmp_path.iterdir()] == ['summary.json']


def test_real_http_read_scope_no_writes(tmp_path, monkeypatch):
    import httpx
    from http.server import ThreadingHTTPServer
    from threading import Thread
    from mexc_scanner import ai_bridge, pattern_report as report
    monkeypatch.setattr(ai_bridge.time, 'time', CLOCK.timestamp)
    monkeypatch.setenv('MEXC_AI_READ_TOKEN', 'local-read')
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return CLOCK
    monkeypatch.setattr(report, 'datetime', Frozen)
    (tmp_path/'summary.json').write_text(json.dumps(fixture()))
    with ThreadingHTTPServer(('127.0.0.1', 0), ai_bridge.handler(tmp_path, 'local-review')) as srv:
        thread = Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            with httpx.Client(base_url='http://127.0.0.1:%d' % srv.server_port, trust_env=False) as client:
                path = '/v1/pattern-shadow/' + ai_bridge.snapshot(tmp_path)[0] + '/0'
                read = {'Authorization': 'Bearer local-read'}
                assert client.get(path).status_code == 401
                assert client.get(path, headers=read).status_code == 503
                report.build(tmp_path, publish=True)
                response = client.get(path, headers=read)
                assert response.status_code == 200 and response.json()['shadow_only'] is True
                assert client.post(path, headers=read, json={}).status_code == 401
                assert client.get(path.replace(path.split('/')[3], '0'*64), headers=read).status_code == 409
        finally:
            srv.shutdown()
            thread.join()
    assert not list(tmp_path.glob('*.db'))


def future(short=False):
    rows = [[(CLOSE + i*BAR).isoformat(), '102','103','101','102'] for i in range(7)]
    rows[1][3] = '99'  # retest in first fully subsequent bar
    if short:
        rows = [[op, str(200-int(o)), str(200-int(l)), str(200-int(h)), str(200-int(c))]
                for op,o,h,l,c in rows]
    return rows


@pytest.mark.parametrize('short', [False, True])
@pytest.mark.parametrize('label', ['publication_ambiguous', 'same_bar_ambiguous', 'gap_or_uncertain',
                                  'tp1_first', 'stop_first', 'unresolved', 'no_retest',
                                  'retired_before_retest', 'missing_history', 'immature'])
def test_forward_measurement_never_guesses(short, label):
    from mexc_scanner.pattern_audit import event
    item = pf.screen(fixture(short))['items'][0]
    bars = future(short)
    cutoff = CLOSE + 7*BAR
    target, stop = (3, '89') if short else (2, '111'), (2, '107') if short else (3, '93')
    def touch(i, pair):
        bars[i][pair[0]] = pair[1]
    if label == 'publication_ambiguous':
        bars[0][2 if short else 3] = '100'
    elif label == 'same_bar_ambiguous':
        touch(2, target)
        touch(2, stop)
    elif label == 'gap_or_uncertain':
        bars[1][1] = '100'
    elif label == 'tp1_first':
        touch(2, target)
        touch(3, stop)
    elif label == 'stop_first':
        touch(2, stop)
        touch(3, target)
    elif label in ('no_retest', 'retired_before_retest'):
        bars[1][2 if short else 3] = '99' if short else '101'
        if label == 'retired_before_retest':
            touch(3, target)
    elif label == 'missing_history':
        bars.pop(4)
    elif label == 'immature':
        cutoff -= BAR
    assert event(item['hypothesis'], item['direction'], CLOSE, CLOCK, bars, cutoff) == label


def test_frozen_not_recomputed_on_later_sample_and_no_double_count():
    from mexc_scanner.pattern_audit import audit
    r = dict(pf.screen(fixture()), publication_delay_seconds=30, published_at=CLOCK.isoformat())
    later = dict(as_of=(CLOCK+7*BAR).isoformat(), publication_delay_seconds=30,
                 dashboard_candles={S: future()})
    later['dashboard_candles'][S][-1][2] = '111'
    r['items'].append(deepcopy(r['items'][0]))
    r['matches'] += 1
    assert audit([r], later)['after_context_filters']['resolved'] == 1
    with pytest.raises(ValueError, match='duplicate'):
        audit([r,r], later)
    r['items'][1]['hypothesis']['stop'] = '90'
    assert audit([r], later)['ambiguous_plans'] == 1
    later['dashboard_candles'].clear()
    r['items'].pop()
    r['matches'] = 1
    result = audit([r], later)['after_context_filters']
    assert result['tp1_first_among_resolved'] is None
    assert result['outcomes'] == {'missing_history': 1}


def test_holdout_rejects_partial_reports_and_same_time():
    from mexc_scanner.pattern_audit import audit
    r = dict(pf.screen(fixture()), publication_delay_seconds=30, published_at=CLOCK.isoformat())
    with pytest.raises(ValueError, match='non-forward'):
        audit([r], fixture())
    with pytest.raises(ValueError, match='incomplete'):
        audit([{**r, 'matches': 3}], fixture())


def test_cannot_overwrite_frozen_decision(tmp_path, monkeypatch):
    from mexc_scanner import ai_bridge, pattern_report as worker
    monkeypatch.setattr(ai_bridge.time, 'time', CLOCK.timestamp)

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return CLOCK
    monkeypatch.setattr(worker, 'datetime', Frozen)
    source = tmp_path / 'summary.json'
    snap = fixture()
    source.write_text(json.dumps(snap))
    with pytest.raises(ValueError):
        worker.build(tmp_path, archive=True)
    first = worker.build(tmp_path, publish=True, archive=True)
    original, = (tmp_path / 'pattern-holdout').glob('*.json')
    assert json.loads(original.read_bytes()) == first
    snap['ranked'].clear()
    source.write_text(json.dumps(snap))
    with pytest.raises(FileExistsError):
        worker.build(tmp_path, publish=True, archive=True)
    assert json.loads(original.read_bytes()) == first
    assert not list(tmp_path.glob('tmp*'))
    with pytest.raises(ValueError):
        worker.page(tmp_path, ai_bridge.snapshot(tmp_path)[0], 0)


def test_bad_direction_and_unknown_pattern_do_not_pass():
    s = fixture()
    s['ranked'][0].update(direction='bearish')
    assert pf.screen(s)['review_symbols'] == 0
    s['ranked'][0].update(patterns=['arbitrary', 'doji', 'choch_bullish'])
    report = pf.screen(s)
    assert report['unique_symbols'] == 0 and report['review_symbols'] == 0


def test_disagreeing_patterns_not_merged_into_one_plan(monkeypatch):
    s = fixture()
    s['ranked'][0]['patterns'].append('double_bottom')
    monkeypatch.setattr(pf, 'geometric', lambda _: [
        dict(pattern='double_bottom', direction='bullish', status='broken_out', trigger=101)])
    r = pf.screen(s)
    assert r['review_symbols'] == 0 and r['blockers']['AMBIGUOUS_PLAN'] == 2


def test_no_cherry_picking_apparent_victories():
    from mexc_scanner.pattern_audit import audit
    r = dict(pf.screen(fixture()), publication_delay_seconds=30, published_at=CLOCK.isoformat())
    later = dict(as_of=(CLOCK+7*BAR).isoformat(), publication_delay_seconds=30,
                 dashboard_candles={S: future()})
    with pytest.raises(ValueError, match='projection'):
        audit([dict(r, offset=0)], later)
    later['dashboard_candles'][S][2][2] = '111'
    r['items'][0]['review_only'] = False
    r['items'][0]['blockers'].append('STRUCTURE_NOT_ALIGNED')
    out = audit([r], later)
    assert out['before_context_filters']['resolved'] == 1
    assert out['after_context_filters']['resolved'] == 0
    assert out['after_context_filters']['tp1_first_among_resolved'] is None
    assert out['screened_symbol_closes'] == 1
    # Later information after the registered horizon cannot retroactively alter the result.
    later['dashboard_candles'][S].append([(CLOSE+7*BAR).isoformat(),'99','120','88','96'])
    assert audit([r], later) == out


def test_worker_times_out_during_evaluation(tmp_path, monkeypatch):
    from mexc_scanner import ai_bridge, pattern_report as worker
    monkeypatch.setattr(ai_bridge.time, 'time', CLOCK.timestamp)
    source = tmp_path / 'summary.json'
    source.write_text(json.dumps(fixture()))
    class Late(datetime):
        @classmethod
        def now(cls, tz=None):
            return CLOCK + timedelta(seconds=901)
    monkeypatch.setattr(worker, 'datetime', Late)
    with pytest.raises(ValueError, match='stale snapshot'):
        worker.build(tmp_path, publish=True)
    assert not (tmp_path / worker.FILE).exists()


def test_1r_shadow_gate_only():
    s = fixture()
    s['dashboard_candles'][S][166][2] = '104'
    r = pf.screen(s)
    assert r['shadow_only'] and r['trade_eligible'] is False and not r['liquidation_verified']
    assert 'hypothesis' in r['items'][0] and not r['items'][0]['review_only']
    assert D(r['items'][0]['hypothesis']['gross_r'][0]) < 1


def test_holdout_ranges_never_count_bad_metadata():
    from mexc_scanner.pattern_audit import audit
    report = dict(pf.screen(fixture()), publication_delay_seconds=30, published_at=CLOCK.isoformat())
    later = dict(as_of=(CLOCK+7*BAR).isoformat(), publication_delay_seconds=30,
                 dashboard_candles={S: future()})
    for change in (dict(version='old'), dict(published_at=(CLOCK+timedelta(minutes=16)).isoformat()),
                   dict(close=(CLOSE-BAR).isoformat()), dict(shadow_only=False)):
        with pytest.raises(ValueError):
            audit([{**report, **change}], later)
    report['items'][0]['blockers'].append('INCOMPLETE')
    with pytest.raises(ValueError):
        audit([report], later)
    with pytest.raises(ValueError):
        audit([], later)


def test_snapshot_to_frozen_page_to_later_measurement(tmp_path, monkeypatch):
    from mexc_scanner import ai_bridge, pattern_report as worker
    from mexc_scanner.pattern_audit import audit
    monkeypatch.setattr(ai_bridge.time, 'time', CLOCK.timestamp)

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return CLOCK
    monkeypatch.setattr(worker, 'datetime', Frozen)
    source = tmp_path / 'summary.json'
    s = fixture()
    source.write_text(json.dumps(s))
    report = worker.build(tmp_path, publish=True, archive=True)
    projection = worker.page(tmp_path, report['snapshot'], 0)
    assert projection['review_symbols'] == 1 and projection['trade_eligible'] is False
    frozen, = (tmp_path / 'pattern-holdout').glob('*.json')
    cohort = json.loads(frozen.read_bytes())
    assert report == cohort
    later = dict(as_of=(CLOCK+7*BAR).isoformat(), publication_delay_seconds=30,
                 dashboard_candles={S: future()})
    later['dashboard_candles'][S][2][3] = '91'
    result = audit([cohort], later)['after_context_filters']
    assert result['outcomes'] == {'stop_first': 1}
    assert result['tp1_first_among_all'] == 0
    assert not any(tmp_path.rglob('*.db'))
