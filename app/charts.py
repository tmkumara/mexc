"""Candlestick chart images (PNG) with pattern lines and levels, for alerts."""

from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

UP, DOWN, BG, GRID, TEXT = "#26a69a", "#ef5350", "#0f1419", "#1f2933", "#c9d1d9"


def render(df: pd.DataFrame, title: str, geometry: dict | None = None, levels: dict | None = None,
           bars: int = 120) -> bytes:
    df = df.iloc[-bars:]
    t = df.index.to_numpy()
    step = (t[1] - t[0]) if len(t) > 1 else 1
    x = {int(v): i for i, v in enumerate(t)}

    def xi(ts):
        return x.get(int(ts), (int(ts) - int(t[0])) / step)

    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=110)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    for i, r in enumerate(df.itertuples()):
        col = UP if r.close >= r.open else DOWN
        ax.vlines(i, r.low, r.high, color=col, linewidth=0.8)
        ax.add_patch(plt.Rectangle((i - 0.35, min(r.open, r.close)), 0.7,
                                   max(abs(r.close - r.open), 1e-12), color=col))
    if geometry:
        for name, ((t0, p0), (t1, p1)) in geometry.get("lines", {}).items():
            trig = name == geometry.get("trigger")
            ax.plot([xi(t0), xi(t1)], [p0, p1], color="#f5c542" if trig else "#58a6ff",
                    linewidth=1.6 if trig else 1.2)
        piv = [(xi(ts), p) for ts, p, _ in geometry.get("pivots", []) if xi(ts) >= 0]
        if piv:
            ax.scatter(*zip(*piv), s=18, color="#e6edf3", zorder=5)
    for label, (price, color) in (levels or {}).items():
        if price is None:
            continue
        ax.axhline(price, color=color, linewidth=1, linestyle="--")
        ax.text(len(df) + 0.5, price, f" {label} {price:.6g}", color=color, va="center", fontsize=8)
    ax.set_xlim(-1, len(df) + 12)
    ax.grid(color=GRID, linewidth=0.5)
    ax.tick_params(colors=TEXT, labelsize=8)
    ticks = list(range(0, len(df), max(1, len(df) // 6)))
    ax.set_xticks(ticks)
    ax.set_xticklabels([pd.to_datetime(int(t[i]), unit="s").strftime("%m-%d %H:%M") for i in ticks])
    for s in ax.spines.values():
        s.set_color(GRID)
    ax.set_title(title, color=TEXT, fontsize=11, loc="left")
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", facecolor=BG)
    plt.close(fig)
    return buf.getvalue()
