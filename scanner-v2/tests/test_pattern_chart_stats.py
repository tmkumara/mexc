from mexc_scanner.pattern_refresh import stats
def test_stats():
    assert stats([dict(patterns=["double_bottom","double_bottom"],outcome="target"),dict(patterns=["double_bottom"],outcome="stop")])["double_bottom"]==dict(won=1,resolved=2,total=2)
    assert stats([dict(outcome="target")])=={}
