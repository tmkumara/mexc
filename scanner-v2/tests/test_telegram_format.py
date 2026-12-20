from mexc_scanner.telegram_format import format_signal

def test_ai_telegram_format():
    c=dict(id='a'*64,symbol='BTC_USDT',direction='bullish',signal_time='2026-12-20T20:00:00+00:00',entry='100',stop='95',targets=['105','110','120'],reason='Research <test>')
    m=format_signal(c)
    for value in (c['id'],'LONG','BTC/USDT','Entry: 100','TP1: 105','TP2: 110','TP3: 120','Stop Loss: 95','4.00R','Not verified','Research <test>'):
        assert value in m
    assert 'SHORT' in format_signal(dict(c,direction='bearish',stop='105',targets=['95','90','80']))
