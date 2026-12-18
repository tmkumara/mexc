# UI and notifications

Attractive lightweight trading terminal; dark default/light alternative, collapsible sidebar, responsive desktop/tablet/mobile, green bullish/red bearish/amber watch. Canvas Lightweight Charts, zoom/pan/crosshair/tooltips, lazy historical loading, bounded tables, throttled updates, locally hosted assets.

Pages: login, overview, RSI heatmap, BTC analysis, market screener, candidates, coin analysis, signals, candidate history, research, health, settings. BTC always prominent on overview. Heatmap all valid crypto with qualified toggle. Coin chart shows actual candles, structure, pattern, entry/targets/invalidation, dashed hypothetical paths and alternative scenario; original projections preserved. Evidence and freshness visible. Market index methodology pending.

SQLite single admin, Argon2id, bootstrap via environment/setup CLI, server-side sessions, HttpOnly/Secure under HTTPS/SameSite cookies, 12h expiry, rate limiting, logout, password change, no public registration. No hardcoded secrets. Protect API and live connection.

Telegram private test chat initially. Forming/ready dashboard only; qualified, retest, target, stop and invalidation notifications. Include symbol, timeframe, pattern, score, reference levels, BTC/RSI/volume context and research disclaimer. Persistent outbox, retries and dedup; delivery ambiguity acknowledged. Public alerts only after approval.

<!-- planning-supplement-v1 -->
## Page acceptance checklist
UI01 login: session and rate-limit feedback. UI02 overview: BTC, breadth, freshness, candidate counts. UI03 heatmap: logarithmic OI, RSI bands, price-change color and qualified toggle. UI04 BTC: structure, RSI, correlation context. UI05 screener: filters, eligibility reasons, liquidity. UI06 candidates: lifecycle, score breakdown, conflict and missing evidence. UI07 coin analysis: candle chart, overlays, hypothetical dashed paths, RSI/RVOL/RR and BTC correlation. UI08 signals: frozen levels and outcomes. UI09 history: transitions and failed candidates. UI10 research: experiments and metrics. UI11 health: feed age, gaps, jobs, resources. UI12 settings: approved configuration and password change. All pages responsive; authenticated live updates and bounded queries. No secrets in responses.
