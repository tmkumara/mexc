# API design

Public MEXC REST: contract/detail/country tested, contract/ticker, contract/kline/{symbol}?interval=Hour4 tested; ping and funding endpoints require verification. Public WS all-market ticker, BTC individual ticker, 4H kline and ping/pong tested. Pagination, exchange time semantics, rate/subscription limits and sustained reconnect tests pending.

Dashboard API groups (exact routes and schemas pending): authentication login/logout/password, market overview, screener, RSI heatmap, BTC context, coin candles/overlays, candidates/history, projections, signals/outcomes, research, health, settings. Authenticated bounded/paginated responses and authenticated live updates. No trading endpoints. CSRF protection for mutations, input validation and no secret exposure.

<!-- planning-supplement-v1 -->
## Contract design gates
REST adapter must verify pagination, timestamp units, interval alignment, contract units, rate limits and response errors before acceptance. Initial history up to 2000 candles per request; proposed throttle 5 requests/s subject to verification. WS partial updates must merge without deleting absent fields; reconnect must reconcile via REST. maxBidPrice/minAskPrice are not best bid/ask. Dashboard route names and schemas are to be finalized before Phase 11; require pagination, freshness, stable IDs, evidence breakdown, explicit missing values and authenticated mutations. No order endpoints.
