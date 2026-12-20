"""Plain-text Telegram research notification; no markup injection."""
from decimal import Decimal

def format_signal(c):
    def price(v):
        return format(Decimal(str(v)), 'f')
    entry, stop = Decimal(c['entry']), Decimal(c['stop'])
    risk = abs(entry-stop)
    direction = '\U0001f7e2 LONG' if c['direction']=='bullish' else '\U0001f534 SHORT'
    lines = ['\U0001f4ca MEXC AI SIGNAL ENGINE', '',
             f"{direction} | {c['symbol'].replace('_','/')}",
             '4H | AI research signal', f"Signal ID: {c['id']}",
             f"Candle close: {c['signal_time']}", '',
             f'\U0001f3af Entry: {price(entry)} USDT', '', '\U0001f4b0 TAKE PROFIT']
    for i,t in enumerate(c['targets'],1):
        rr=abs(Decimal(t)-entry)/risk
        lines.append(f'TP{i}: {price(t)} USDT | {rr:.2f}R')
    lines += ['', f'\U0001f6d1 Stop Loss: {price(stop)} USDT',
              f'Stop distance: {risk/entry*100:.2f}%',
              'Liquidation: Not verified', '', '\U0001f9e0 AI ANALYSIS',
              c['reason'][:1800], '', '\u26a0 Research only. No automatic orders.']
    message='\n'.join(lines)
    if len(message.encode('utf-16-le'))//2>4096: raise ValueError('Telegram message too long')
    return message
