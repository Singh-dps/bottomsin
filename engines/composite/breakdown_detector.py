"""
BottomSin — Breakdown Detector
Detects early warning signs that a crash/correction is about to begin.
Fires BEFORE the crash gate — gives you time to hedge or exit.
"""

import pandas as pd
import numpy as np
from datetime import datetime
from typing import Optional
import logging

from config.settings import BREAKDOWN_DETECTION as BD, GLOBAL_INDICES
from data.ingestion.nse_fetcher import NSEFetcher
from data.ingestion.fii_dii_fetcher import FIIDIIFetcher
from data.ingestion.global_fetcher import GlobalFetcher

logger = logging.getLogger(__name__)

# Nifty 50 sector classification for rotation analysis
DEFENSIVE_TICKERS = [
    "HINDUNILVR.NS", "ITC.NS", "NESTLEIND.NS", "BRITANNIA.NS",
    "TATACONSUM.NS", "SUNPHARMA.NS", "CIPLA.NS", "DRREDDY.NS",
    "POWERGRID.NS", "NTPC.NS", "COALINDIA.NS",
]

CYCLICAL_TICKERS = [
    "TATASTEEL.NS", "JSWSTEEL.NS", "HINDALCO.NS", "TATAMOTORS.NS",
    "MARUTI.NS", "BAJFINANCE.NS", "BAJAJFINSV.NS", "ADANIENT.NS",
    "M&M.NS", "EICHERMOT.NS", "SHRIRAMFIN.NS",
]


class BreakdownDetector:
    """
    Early warning system for market breakdowns.
    Fires BEFORE a crash is confirmed — gives lead time to act.

    Criteria (need 3 of 6):
    1. Death Cross: 50 EMA crossing below 200 EMA
    2. Support Break: Price closing >2% below key support on high volume
    3. Sector Rotation: Defensives outperforming cyclicals for 10+ days
    4. FII Selling Acceleration: Selling pace 1.5x vs prior week
    5. Global Contagion: >70% of major global indices red
    6. Volume Expansion on down days: Increasing sell volume
    """

    def __init__(self):
        self.nse_fetcher = NSEFetcher()
        self.fii_fetcher = FIIDIIFetcher()
        self.global_fetcher = GlobalFetcher()
        self._breakdown_active = False
        self._breakdown_day_count = 0

    def evaluate(
        self,
        nifty_df: pd.DataFrame,
        vix_df: pd.DataFrame,
        constituent_data: Optional[dict] = None,
        fii_df: Optional[pd.DataFrame] = None,
        global_data: Optional[dict] = None,
    ) -> dict:
        """Evaluate all breakdown criteria."""
        criteria = {}
        details = {}

        # ── 1. Death Cross ──
        criteria["death_cross"], details["death_cross"] = self._check_death_cross(nifty_df)

        # ── 2. Support Break ──
        criteria["support_break"], details["support_break"] = self._check_support_break(nifty_df)

        # ── 3. Sector Rotation ──
        criteria["sector_rotation"], details["sector_rotation"] = self._check_sector_rotation(
            constituent_data
        )

        # ── 4. FII Selling Acceleration ──
        criteria["fii_acceleration"], details["fii_acceleration"] = self._check_fii_acceleration(
            fii_df
        )

        # ── 5. Global Contagion (weighted via GlobalFetcher) ──
        criteria["global_contagion"], details["global_contagion"] = self._check_global_contagion()

        # ── 6. Sell Volume Expansion ──
        criteria["sell_volume"], details["sell_volume"] = self._check_sell_volume(nifty_df)

        # ── 7. Overnight Gap Risk (bonus criterion) ──
        criteria["overnight_gap_risk"], details["overnight_gap_risk"] = self._check_overnight_gap_risk()

        count = sum(1 for v in criteria.values() if v)
        is_breakdown = count >= BD["min_criteria_for_breakdown"]

        # State machine
        if is_breakdown and not self._breakdown_active:
            self._breakdown_active = True
            self._breakdown_day_count = 1
            logger.warning(f"⚡ BREAKDOWN WARNING! {count}/6 criteria met")
        elif is_breakdown:
            self._breakdown_day_count += 1
        elif not is_breakdown and self._breakdown_active:
            self._breakdown_active = False
            self._breakdown_day_count = 0

        return {
            "is_breakdown": is_breakdown,
            "criteria_met": criteria,
            "criteria_count": count,
            "details": details,
            "breakdown_active": self._breakdown_active,
            "breakdown_day_count": self._breakdown_day_count,
            "timestamp": datetime.now().isoformat(),
        }

    def _check_death_cross(self, df: pd.DataFrame) -> tuple:
        """
        Check for EMA death cross: 50 EMA crossing below 200 EMA.
        Also checks 20/50 EMA cross as an earlier warning.
        """
        if len(df) < 200:
            return False, "Insufficient data for 200 EMA"

        ema_20 = df["Close"].ewm(span=20, adjust=False).mean()
        ema_50 = df["Close"].ewm(span=50, adjust=False).mean()
        ema_200 = df["Close"].ewm(span=200, adjust=False).mean()

        # 50/200 death cross (classic)
        death_cross_50_200 = (
            ema_50.iloc[-1] < ema_200.iloc[-1]
            and ema_50.iloc[-2] >= ema_200.iloc[-2]
        )

        # 20/50 cross (earlier warning)
        death_cross_20_50 = (
            ema_20.iloc[-1] < ema_50.iloc[-1]
            and ema_20.iloc[-2] >= ema_50.iloc[-2]
        )

        # Also check if 50 EMA is already below 200 EMA (bearish regime)
        bearish_regime = ema_50.iloc[-1] < ema_200.iloc[-1]

        triggered = death_cross_50_200 or (death_cross_20_50 and bearish_regime)

        status_parts = []
        if death_cross_50_200:
            status_parts.append("🔴 50/200 DEATH CROSS")
        if death_cross_20_50:
            status_parts.append("⚠️ 20/50 Cross")
        if bearish_regime:
            status_parts.append("Bearish regime (50<200)")
        if not status_parts:
            status_parts.append(f"EMA50: {ema_50.iloc[-1]:.0f}, EMA200: {ema_200.iloc[-1]:.0f}")

        detail = " | ".join(status_parts)
        return triggered, detail

    def _check_support_break(self, df: pd.DataFrame) -> tuple:
        """Check if price has broken below key support levels."""
        lookback = BD["key_support_lookback"]
        if len(df) < lookback:
            return False, "Insufficient data"

        close = df["Close"].iloc[-1]
        recent = df.tail(lookback)

        # Find swing lows as support levels
        lows = recent["Low"]
        # Simple: find the minimum of rolling 5-day windows
        swing_lows = lows.rolling(5, center=True).min()
        # Get unique significant support levels
        support_level = swing_lows.dropna().quantile(0.25)  # Lower quartile = strong support

        if support_level == 0:
            return False, "No support level identified"

        break_pct = (close - support_level) / support_level

        # Check if price broke support with volume confirmation
        avg_vol = df["Volume"].tail(20).mean()
        last_vol = df["Volume"].iloc[-1]
        vol_confirm = last_vol > avg_vol * BD["breakdown_volume_mult"]

        triggered = break_pct < -BD["support_break_pct"] and vol_confirm

        detail = (
            f"Close: {close:.0f}, Support: {support_level:.0f}, "
            f"Break: {break_pct*100:.1f}%, Vol confirm: {vol_confirm}"
        )
        return triggered, detail

    def _check_sector_rotation(self, constituent_data: Optional[dict]) -> tuple:
        """
        Check if defensive sectors are outperforming cyclicals.
        This is a classic early warning: smart money rotates to defensives before a sell-off.
        """
        if not constituent_data:
            return False, "No constituent data"

        def avg_return(tickers, period=10):
            """Calculate average return of a sector over N days."""
            returns = []
            for t in tickers:
                if t in constituent_data and len(constituent_data[t]) >= period + 1:
                    df = constituent_data[t]
                    ret = (df["Close"].iloc[-1] - df["Close"].iloc[-period - 1]) / df["Close"].iloc[-period - 1]
                    returns.append(ret)
            return np.mean(returns) if returns else 0

        lookback = BD["defensive_outperform_days"]
        defensive_return = avg_return(DEFENSIVE_TICKERS, lookback)
        cyclical_return = avg_return(CYCLICAL_TICKERS, lookback)

        # Defensives outperforming cyclicals = rotation to safety
        outperformance = defensive_return - cyclical_return
        triggered = outperformance > 0.02  # Defensives outperforming by >2%

        detail = (
            f"Defensive {lookback}D: {defensive_return*100:+.1f}%, "
            f"Cyclical {lookback}D: {cyclical_return*100:+.1f}%, "
            f"Rotation: {outperformance*100:+.1f}%"
        )
        return triggered, detail

    def _check_fii_acceleration(self, fii_df: Optional[pd.DataFrame]) -> tuple:
        """Check if FII selling is accelerating vs prior period."""
        if fii_df is None:
            fii_df = self.fii_fetcher.fetch_fii_dii_data(days=15)

        if len(fii_df) < 10 or "fii_net" not in fii_df.columns:
            return False, "Insufficient FII data"

        recent_5 = fii_df["fii_net"].tail(5).mean()
        previous_5 = fii_df["fii_net"].iloc[-10:-5].mean()

        # Acceleration: current selling > 1.5x previous selling
        if previous_5 < 0 and recent_5 < 0:
            acceleration = recent_5 / previous_5 if previous_5 != 0 else 0
            triggered = acceleration > BD["fii_selling_acceleration"]
        else:
            acceleration = 0
            triggered = False

        detail = (
            f"FII Avg Recent 5D: ₹{recent_5:.0f} Cr, "
            f"Previous 5D: ₹{previous_5:.0f} Cr, "
            f"Acceleration: {acceleration:.2f}x"
        )
        return triggered, detail

    def _check_global_contagion(self) -> tuple:
        """Check if global markets are in risk-off mode using weighted contagion score."""
        contagion = self.global_fetcher.get_contagion_score()

        score = contagion.get("score", 0)
        level = contagion.get("level", "NONE")
        red_count = contagion.get("red_count", 0)
        total = contagion.get("total_fetched", 0)
        pct_red = contagion.get("pct_red", 0)

        # Trigger if contagion score is moderate+ OR >70% of indices are red
        triggered = score >= 30 or pct_red >= BD["global_indices_red_pct"]

        detail = (
            f"Contagion score: {score:.0f}/100 ({level}) | "
            f"Global red: {red_count}/{total} ({pct_red*100:.0f}%)"
        )
        if contagion.get("details"):
            detail += f" | Top: {', '.join(contagion['details'][:2])}"
        return triggered, detail

    def _check_overnight_gap_risk(self) -> tuple:
        """
        Check if US closed sharply negative AND Asia opened negative.
        If both are true, India will likely gap down at open.
        """
        overnight = self.global_fetcher.get_overnight_signal()

        signal = overnight["signal"]
        strength = overnight["strength"]
        us_avg = overnight["us_close"]["avg_return"]
        asia_avg = overnight["asia_open"]["avg_return"]

        # Trigger if overnight signal is bearish with decent strength
        triggered = signal == "BEARISH" and strength >= 40

        detail = (
            f"Overnight: {signal} (str={strength}) | "
            f"US close: {us_avg*100:+.1f}% | Asia: {asia_avg*100:+.1f}%"
        )
        return triggered, detail

    def _check_sell_volume(self, df: pd.DataFrame) -> tuple:
        """Check for expanding volume on down days — institutional distribution."""
        if len(df) < 20:
            return False, "Insufficient data"

        recent_5 = df.tail(5)
        avg_vol = df["Volume"].tail(20).mean()

        # Count high-volume red days
        high_vol_red = 0
        for _, row in recent_5.iterrows():
            is_red = row["Close"] < row["Open"]
            is_high = row["Volume"] > avg_vol * 1.5
            if is_red and is_high:
                high_vol_red += 1

        triggered = high_vol_red >= 3  # 3 out of 5 days = distribution

        detail = f"High-volume red days (last 5): {high_vol_red}/5"
        return triggered, detail

    @property
    def is_breakdown_active(self) -> bool:
        return self._breakdown_active
