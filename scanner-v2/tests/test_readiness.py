from mexc_scanner.readiness import risk, page

def test_long_risk():
    r=risk(dict(entry='100',stop='97',targets=['103','106','109'],direction='bullish'))
    assert r['valid_levels'] and not r['eligible'] and r['rr']==['1','2','3']

def test_short_risk():
    r=risk(dict(entry='100',stop='106',targets=['94','88','82'],direction='bearish'))
    assert r['valid_levels'] and r['reason']=='20x stop >= 5%'

def test_invalid_levels():
    assert not risk(dict(entry='100',stop='101',targets=['103','106','109'],direction='bullish'))['valid_levels']

def test_escape():
    assert '<script>' not in page({'x':'<script>'})
