# Requirements

- Active USDT-settled USDT perpetual crypto contracts; dynamic discovery. Manual override first, noncrypto tags next, crypto tags next, unknown review. Normalize tags case-insensitively. Exclude tradfi, stock, etf, metals, metalsfutures, commodities, stockindex, usstocks, jpstocks, twstocks, hkstocks, forex, oil, preipo. Crypto tags: mainly, layer2, web3, meme, defi, gamefi, pow, nft, metaverse, perpdex, depin, ton, cex. Neutral tags do not classify.
- Heatmap all data-valid crypto; pattern universe turnover >= 1M USDT, estimated OI >= 500K USDT, spread <= 0.20%, 200 completed candles, zero gaps in analysis window, ticker age <=120s. BTC benchmark even if liquidity fails; quality required.
- RSI14 Wilder, ATR14, UTC 4H closed candles only; forming candles display only. Heatmap logarithmic OI x-axis, RSI y-axis, color 24h change; distinguish live and closed metrics. Track RSI changes 4h/24h and zones.
- All 15 pattern contexts, structure, explainable LONG/SHORT/WATCH, persistent candidate tracking and original projections. No execution. Missing evidence never fabricated.
- Dashboard secure single administrator, responsive dark/light themes, full market and BTC, charts, history, research, health and settings. Telegram private testing before approved public alerts.
- Research thresholds are initial defaults, not validated rules. Historical and live validation mandatory.

<!-- planning-supplement-v1 -->
## Detailed acceptance requirements
FR-01 Discover hourly, reconcile tickers every 60 seconds; retain classification reasons and overrides. Unknown assets require review. Tokenized commodity underlying is excluded. Heatmap includes all valid crypto, pattern screening uses liquidity gates. Historical membership must be point-in-time.
FR-02 Track current/previous RSI, 4h/24h delta, zone transitions, price changes and OI change where available. Display timestamps and missing values; zero OI cannot appear on logarithmic axis.
FR-03 Analyze BTC first at each boundary; stale BTC blocks new qualification, not historical display. Track relative strength, breadth and correlation without automatic opposite-BTC rejection.
FR-04 Preserve all pattern detections for research, group overlaps and suppress duplicate notifications. Persist original projections and failed outcomes. No forming-candle actionable signals.
FR-05 Restore state, reconcile gaps and replay chronologically after restart. Never silently skip missing candles or fabricate values.
FR-06 Authenticated dashboard and private Telegram; no order execution. Public alerts require approval.
