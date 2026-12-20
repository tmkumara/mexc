"""Research-only BTC and cross-sectional market context."""
from decimal import Decimal as D, localcontext
from statistics import median
from mexc_scanner.indicators import breadth, zone


def context(indicators):
    items = sorted(indicators, key=lambda i: i.symbol)
    counts = breadth(items)
    btc = next((i for i in items if i.symbol == 'BTC_USDT'), None)
    if btc is None:
        raise ValueError('BTC benchmark required')
    for i in items:
        values = (i.rsi, i.atr_pct, i.price_change_4h, i.price_change_24h)
        if not all(v.is_finite() for v in values) or i.atr_pct < 0 or i.zone != zone(i.rsi):
            raise ValueError('Invalid indicator')
        if min(i.price_change_4h, i.price_change_24h) <= -100:
            raise ValueError('Invalid return')
    alts = [i for i in items if i.symbol != btc.symbol]
    with localcontext() as ctx:
        ctx.prec = 34
        trend = 'bullish' if btc.rsi >= 60 and btc.price_change_24h > 0 else 'bearish' if btc.rsi <= 40 and btc.price_change_24h < 0 else 'neutral'
        volatility = 'high' if btc.atr_pct >= 3 else 'low' if btc.atr_pct < 1 else 'normal'
        relative = [dict(symbol=i.symbol, relative_4h=((100+i.price_change_4h)/(100+btc.price_change_4h)-1)*100, relative_24h=((100+i.price_change_24h)/(100+btc.price_change_24h)-1)*100) for i in alts]
        n = len(alts)
        positive = sum(i.price_change_24h > 0 for i in alts)
        participation = D(positive)/n*100 if n else None
        risk = 'insufficient_data' if n < 20 else 'risk_off' if trend == 'bearish' or participation < 30 else 'risk_on' if trend == 'bullish' and participation >= 60 and volatility != 'high' else 'mixed'
        return dict(open_time=btc.open_time, btc_trend=trend, btc_volatility=volatility, btc_rsi=btc.rsi, btc_atr_pct=btc.atr_pct, breadth=counts, alt_count=n, alt_positive_pct=participation, alt_median_return_24h=median([i.price_change_24h for i in alts]) if n else None, risk_context=risk, relative=relative)
