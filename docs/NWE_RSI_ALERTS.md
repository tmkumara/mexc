# Fixed 80-contract 1H NWE-RSI public alerts

The fixed basket lives in `nwe_fixed80.json`. The scanner uses 1,040 completed hourly candles per symbol, a trailing Gaussian endpoint envelope with bandwidth 6 and multiplier 3, and Wilder RSI(14). It considers a long after a lower-band excursion at RSI 35 or below, or a short after an upper-band excursion at RSI 65 or above, once the close returns inside the bands.

The latest 24 closed hourly candles must have rising confirmed swing highs and lows for a long, or falling confirmed swing highs and lows for a short. A swing requires two closed bars on each side.

The first or second closed 15-minute candle after the setup must close beyond the previous 15-minute candle range in the trade direction. The second attempt is invalid if either observed candle breached the hourly setup low for a long or high for a short. First and second confirmations use the :30 and :45 UTC candle opens respectively, with publisher runs at :32 and :47 UTC. These prices are entry references for a manual alert.

The target is modeled +50% net margin ROI at 20× before funding. Alerts specify no price stop or trade expiry. Existing daily limits, deduplication, pause controls and manual position reminders remain in effect. The publisher sends alerts only.
