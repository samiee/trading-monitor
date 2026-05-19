"""Risk scoring engine — daily composite risk score from leading indicators."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

from .config import settings

log = logging.getLogger(__name__)

INDICATOR_TICKERS = [
    "^VIX", "^VIX3M", "QQQ", "^TNX",
    "DX-Y.NYB", "^N225", "^HSI", "^GDAXI",
    "RSP", "SPY",
]

WEIGHTS = {
    "vix_level": 0.25,
    "vix_5d_change": 0.10,
    "qqq_return": 0.10,
    "yield_10y": 0.10,
    "dxy_change": 0.10,
    "asia_europe": 0.15,
    "breadth": 0.10,
    "term_structure": 0.10,
}


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def _lerp(val: float, in_lo: float, in_hi: float, out_lo: float = 0.0, out_hi: float = 100.0) -> float:
    if in_hi == in_lo:
        return (out_lo + out_hi) / 2
    t = (val - in_lo) / (in_hi - in_lo)
    return _clamp(out_lo + t * (out_hi - out_lo))


class RiskScorer:
    def __init__(self) -> None:
        self._cache: dict[str, Any] | None = None
        self._cache_time: datetime | None = None

    def invalidate_cache(self) -> None:
        self._cache = None
        self._cache_time = None

    def _is_cache_fresh(self) -> bool:
        if self._cache is None or self._cache_time is None:
            return False
        age = (datetime.now(timezone.utc) - self._cache_time).total_seconds()
        return age < settings.risk_score_cache_minutes * 60

    def fetch_signals(self, days: int = 30) -> dict[str, Any]:
        if self._is_cache_fresh():
            return self._cache

        tickers = " ".join(INDICATOR_TICKERS)
        df = yf.download(tickers, period=f"{days}d", group_by="ticker", progress=False, threads=True)

        signals: dict[str, Any] = {}

        try:
            vix = df["^VIX"]["Close"].dropna()
            signals["vix_level"] = float(vix.iloc[-1])
            signals["vix_5d_change"] = float((vix.iloc[-1] / vix.iloc[-5] - 1) * 100) if len(vix) >= 5 else 0.0
        except Exception:
            signals["vix_level"] = 20.0
            signals["vix_5d_change"] = 0.0

        try:
            vix3m = df["^VIX3M"]["Close"].dropna()
            signals["term_structure_ratio"] = float(vix.iloc[-1] / vix3m.iloc[-1])
        except Exception:
            signals["term_structure_ratio"] = 0.9

        try:
            qqq = df["QQQ"]["Close"].dropna()
            signals["qqq_1d_return"] = float((qqq.iloc[-1] / qqq.iloc[-2] - 1) * 100) if len(qqq) >= 2 else 0.0
            signals["qqq_5d_return"] = float((qqq.iloc[-1] / qqq.iloc[-5] - 1) * 100) if len(qqq) >= 5 else 0.0
        except Exception:
            signals["qqq_1d_return"] = 0.0
            signals["qqq_5d_return"] = 0.0

        try:
            tnx = df["^TNX"]["Close"].dropna()
            signals["yield_10y"] = float(tnx.iloc[-1])
            signals["yield_10y_5d_change"] = float(tnx.iloc[-1] - tnx.iloc[-5]) if len(tnx) >= 5 else 0.0
        except Exception:
            signals["yield_10y"] = 4.0
            signals["yield_10y_5d_change"] = 0.0

        try:
            dxy = df["DX-Y.NYB"]["Close"].dropna()
            signals["dxy_5d_change"] = float((dxy.iloc[-1] / dxy.iloc[-5] - 1) * 100) if len(dxy) >= 5 else 0.0
        except Exception:
            signals["dxy_5d_change"] = 0.0

        overnight_returns = []
        for idx_ticker, name in [("^N225", "nikkei"), ("^HSI", "hang_seng"), ("^GDAXI", "dax")]:
            try:
                idx = df[idx_ticker]["Close"].dropna()
                ret = float((idx.iloc[-1] / idx.iloc[-2] - 1) * 100) if len(idx) >= 2 else 0.0
                signals[f"{name}_1d"] = ret
                overnight_returns.append(ret)
            except Exception:
                signals[f"{name}_1d"] = 0.0
        signals["asia_europe_avg"] = float(np.mean(overnight_returns)) if overnight_returns else 0.0

        try:
            rsp = df["RSP"]["Close"].dropna()
            spy = df["SPY"]["Close"].dropna()
            ratio_now = float(rsp.iloc[-1] / spy.iloc[-1])
            ratio_5d = float(rsp.iloc[-5] / spy.iloc[-5]) if len(rsp) >= 5 and len(spy) >= 5 else ratio_now
            signals["breadth_ratio_change"] = (ratio_now / ratio_5d - 1) * 100
        except Exception:
            signals["breadth_ratio_change"] = 0.0

        signals["fetched_at"] = datetime.now(timezone.utc).isoformat()
        self._cache = signals
        self._cache_time = datetime.now(timezone.utc)
        return signals

    def compute_score(self, signals: dict[str, Any] | None = None) -> dict[str, Any]:
        if signals is None:
            signals = self.fetch_signals()

        sub: dict[str, float] = {}

        sub["vix_level"] = _lerp(signals["vix_level"], 12, 40)
        sub["vix_5d_change"] = _lerp(signals["vix_5d_change"], -20, 30)
        sub["qqq_return"] = _lerp(-signals["qqq_1d_return"], -2, 3)
        sub["yield_10y"] = _lerp(signals["yield_10y_5d_change"], -0.15, 0.20)
        sub["dxy_change"] = _lerp(signals["dxy_5d_change"], -1, 1)
        sub["asia_europe"] = _lerp(-signals["asia_europe_avg"], -1.5, 2)
        sub["breadth"] = _lerp(-signals["breadth_ratio_change"], -1, 1)
        sub["term_structure"] = _lerp(signals["term_structure_ratio"], 0.80, 1.10)

        composite = sum(sub[k] * WEIGHTS[k] for k in WEIGHTS)
        composite = _clamp(composite)

        if composite < 25:
            level = "low"
        elif composite < 50:
            level = "moderate"
        elif composite < 75:
            level = "elevated"
        else:
            level = "high"

        return {
            "composite_score": round(composite, 1),
            "risk_level": level,
            "sub_scores": {k: round(v, 1) for k, v in sub.items()},
            "weights": WEIGHTS,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    def get_current_score(self) -> dict[str, Any]:
        signals = self.fetch_signals()
        score = self.compute_score(signals)
        score["raw_signals"] = signals
        return score

    def backtest_risk_score(
        self, portfolio_symbols: list[str], days: int | None = None
    ) -> dict[str, Any]:
        days = days or settings.risk_backtest_days
        all_tickers = INDICATOR_TICKERS + portfolio_symbols
        tickers_str = " ".join(all_tickers)
        df = yf.download(tickers_str, period=f"{days}d", group_by="ticker", progress=False, threads=True)

        if df.empty:
            return {"error": "no data returned from yfinance"}

        port_returns = pd.DataFrame()
        for sym in portfolio_symbols:
            try:
                close = df[sym]["Close"].dropna()
                port_returns[sym] = close.pct_change()
            except Exception:
                continue

        if port_returns.empty:
            return {"error": "could not compute portfolio returns"}

        equal_weight_return = port_returns.mean(axis=1).dropna()

        scores = []
        for i in range(20, len(df)):
            window = df.iloc[max(0, i - 30):i + 1]
            try:
                sig = self._compute_signals_from_df(window)
                sc = self.compute_score(sig)
                scores.append(sc["composite_score"])
            except Exception:
                scores.append(50.0)

        score_series = pd.Series(scores, index=df.index[20:])

        aligned = pd.DataFrame({
            "score": score_series,
            "next_day_return": equal_weight_return.shift(-1),
        }).dropna()

        buckets = {}
        for label, lo, hi in [("low", 0, 25), ("moderate", 25, 50), ("elevated", 50, 75), ("high", 75, 100)]:
            mask = (aligned["score"] >= lo) & (aligned["score"] < hi)
            subset = aligned.loc[mask, "next_day_return"]
            if len(subset) > 0:
                buckets[label] = {
                    "count": int(len(subset)),
                    "avg_return_pct": round(float(subset.mean()) * 100, 4),
                    "total_return_pct": round(float(subset.sum()) * 100, 2),
                    "worst_day_pct": round(float(subset.min()) * 100, 2),
                    "best_day_pct": round(float(subset.max()) * 100, 2),
                }
            else:
                buckets[label] = {"count": 0}

        bh_cum = (1 + equal_weight_return.iloc[20:]).cumprod()

        strat_returns = []
        for idx in aligned.index:
            s = aligned.loc[idx, "score"]
            r = aligned.loc[idx, "next_day_return"]
            if s < 50:
                strat_returns.append(r)
            elif s < 75:
                strat_returns.append(r * 0.5)
            else:
                strat_returns.append(0.0)

        strat_series = pd.Series(strat_returns, index=aligned.index)
        strat_cum = (1 + strat_series).cumprod()

        def _max_dd(cum: pd.Series) -> float:
            peak = cum.cummax()
            dd = (cum - peak) / peak
            return float(dd.min()) * 100

        bh_total = float((bh_cum.iloc[-1] - 1) * 100) if len(bh_cum) > 0 else 0.0
        strat_total = float((strat_cum.iloc[-1] - 1) * 100) if len(strat_cum) > 0 else 0.0

        return {
            "portfolio_symbols": portfolio_symbols,
            "days_analyzed": int(len(aligned)),
            "buckets": buckets,
            "strategy_vs_buyhold": {
                "buy_hold_return_pct": round(bh_total, 2),
                "buy_hold_max_drawdown_pct": round(_max_dd(bh_cum), 2),
                "strategy_return_pct": round(strat_total, 2),
                "strategy_max_drawdown_pct": round(_max_dd(strat_cum), 2),
            },
            "recent_scores": [
                {"date": str(aligned.index[i].date()), "score": round(aligned["score"].iloc[i], 1)}
                for i in range(max(0, len(aligned) - 30), len(aligned))
            ],
        }

    def _compute_signals_from_df(self, df: pd.DataFrame) -> dict[str, Any]:
        signals: dict[str, Any] = {}

        try:
            vix = df["^VIX"]["Close"].dropna()
            signals["vix_level"] = float(vix.iloc[-1])
            signals["vix_5d_change"] = float((vix.iloc[-1] / vix.iloc[-5] - 1) * 100) if len(vix) >= 5 else 0.0
        except Exception:
            signals["vix_level"] = 20.0
            signals["vix_5d_change"] = 0.0

        try:
            vix3m = df["^VIX3M"]["Close"].dropna()
            signals["term_structure_ratio"] = float(vix.iloc[-1] / vix3m.iloc[-1])
        except Exception:
            signals["term_structure_ratio"] = 0.9

        try:
            qqq = df["QQQ"]["Close"].dropna()
            signals["qqq_1d_return"] = float((qqq.iloc[-1] / qqq.iloc[-2] - 1) * 100) if len(qqq) >= 2 else 0.0
        except Exception:
            signals["qqq_1d_return"] = 0.0

        try:
            tnx = df["^TNX"]["Close"].dropna()
            signals["yield_10y_5d_change"] = float(tnx.iloc[-1] - tnx.iloc[-5]) if len(tnx) >= 5 else 0.0
        except Exception:
            signals["yield_10y_5d_change"] = 0.0

        try:
            dxy = df["DX-Y.NYB"]["Close"].dropna()
            signals["dxy_5d_change"] = float((dxy.iloc[-1] / dxy.iloc[-5] - 1) * 100) if len(dxy) >= 5 else 0.0
        except Exception:
            signals["dxy_5d_change"] = 0.0

        overnight = []
        for ticker in ["^N225", "^HSI", "^GDAXI"]:
            try:
                idx = df[ticker]["Close"].dropna()
                ret = float((idx.iloc[-1] / idx.iloc[-2] - 1) * 100) if len(idx) >= 2 else 0.0
                overnight.append(ret)
            except Exception:
                pass
        signals["asia_europe_avg"] = float(np.mean(overnight)) if overnight else 0.0

        try:
            rsp = df["RSP"]["Close"].dropna()
            spy = df["SPY"]["Close"].dropna()
            ratio_now = float(rsp.iloc[-1] / spy.iloc[-1])
            ratio_5d = float(rsp.iloc[-5] / spy.iloc[-5]) if len(rsp) >= 5 and len(spy) >= 5 else ratio_now
            signals["breadth_ratio_change"] = (ratio_now / ratio_5d - 1) * 100
        except Exception:
            signals["breadth_ratio_change"] = 0.0

        return signals

    def format_risk_alert(self, score_data: dict[str, Any]) -> str:
        s = score_data["composite_score"]
        level = score_data["risk_level"]

        emoji = {"low": "\U0001f7e2", "moderate": "\U0001f7e1", "elevated": "\U0001f7e0", "high": "\U0001f534"}.get(level, "⚪")

        lines = [
            f"{emoji} <b>Risk Score: {s}/100 — {level.upper()}</b>",
            "",
        ]

        subs = score_data.get("sub_scores", {})
        for k, v in sorted(subs.items(), key=lambda x: -x[1]):
            bar = "█" * int(v / 10) + "░" * (10 - int(v / 10))
            lines.append(f"  {k}: {bar} {v}")

        if s >= 75:
            lines.append("\n⚠️ <b>HIGH RISK — consider reducing exposure</b>")
        elif s >= 60:
            lines.append("\n⚠️ <b>Elevated risk — stay alert</b>")

        return "\n".join(lines)


risk_scorer = RiskScorer()
