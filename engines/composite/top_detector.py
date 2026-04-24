"""
BottomSin — Top Detector
Detects when the market is overheated and a correction/crash is likely.
Inverse logic of the crash detector — looks for euphoria, complacency, and overvaluation.
"""

import pandas as pd
import numpy as np
import json
from datetime import datetime
from typing import Optional
import logging

from config.settings import TOP_DETECTION as TD
from data.ingestion.nse_fetcher import NSEFetcher
from data.ingestion.fii_dii_fetcher import FIIDIIFetcher
from data.ingestion.global_fetcher import GlobalFetcher

logger = logging.getLogger(__name__)


class TopDetector:
    """
    Detects overheated market conditions — when a top/correction is likely.

    Criteria (need 3 of 6):
    1. RSI overbought (>75 daily, >70 weekly)
    2. VIX extremely low (<12 = complacency)
    3. 5 out of 7 sessions green (exhaustion rally)
    4. Breadth euphoria: >85% stocks above 200 DMA
    5. P/E overvalued (>26)
    6. FII buying frenzy (>₹5,000 Cr net in 5 days)
    """

    def __init__(self):
        self.nse_fetcher = NSEFetcher()
        self.fii_fetcher = FIIDIIFetcher()
        self.global_fetcher = GlobalFetcher()
        self._top_active = False
        self._top_start_date = None
        self._top_day_count = 0

    def evaluate(
        self,
        nifty_df: pd.DataFrame,
        vix_df: pd.DataFrame,
        constituent_data: Optional[dict] = None,
        fii_df: Optional[pd.DataFrame] = None,
        nifty_pe: Optional[float] = None,
        global_data: Optional[dict] = None,
    ) -> dict:
        """
        Evaluate all top detection criteria.

        Returns:
            dict with is_top, criteria_met, details, severity
        """
        criteria = {}
        details = {}

        # ── 1. RSI Overbought ──
        criteria["rsi_overbought"], details["rsi_overbought"] = self._check_rsi(nifty_df)

        # ── 2. VIX Complacency ──
        criteria["vix_complacency"], details["vix_complacency"] = self._check_vix(vix_df)

        # ── 3. Consecutive Green Days ──
        criteria["green_streak"], details["green_streak"] = self._check_green_days(nifty_df)

        # ── 4. Breadth Euphoria ──
        criteria["breadth_euphoria"], details["breadth_euphoria"] = self._check_breadth(
            constituent_data
        )

        # ── 5. Valuation Extreme ──
        criteria["overvalued"], details["overvalued"] = self._check_valuation(nifty_pe)

        # ── 6. FII Buying Frenzy ──
        criteria["fii_frenzy"], details["fii_frenzy"] = self._check_fii_frenzy(fii_df)

        # ── 7. Global Euphoria ──
        criteria["global_euphoria"], details["global_euphoria"] = self._check_global_euphoria()

        count = sum(1 for v in criteria.values() if v)
        is_top = count >= TD["min_criteria_for_top"]

        # Severity assessment
        severity = self._assess_severity(criteria, nifty_df, vix_df)

        # State machine
        if is_top and not self._top_active:
            self._top_active = True
            self._top_start_date = datetime.now()
            self._top_day_count = 1
            logger.warning(f"🔺 TOP DETECTED! {count}/6 criteria met. Severity: {severity}")
        elif is_top:
            self._top_day_count += 1
        elif not is_top and self._top_active:
            self._top_active = False
            self._top_day_count = 0

        return {
            "is_top": is_top,
            "criteria_met": criteria,
            "criteria_count": count,
            "details": details,
            "severity": severity,
            "top_active": self._top_active,
            "top_day_count": self._top_day_count,
            "top_start_date": self._top_start_date.isoformat() if self._top_start_date else None,
            "timestamp": datetime.now().isoformat(),
        }

    def _check_rsi(self, df: pd.DataFrame) -> tuple:
        """Check if RSI is in overbought territory."""
        if df.empty or len(df) < 20:
            return False, "Insufficient data"

        # Calculate RSI manually
        delta = df["Close"].diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.ewm(alpha=1 / 14, min_periods=14).mean()
        avg_loss = loss.ewm(alpha=1 / 14, min_periods=14).mean()
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        current_rsi = rsi.iloc[-1]

        triggered = current_rsi > TD["rsi_overbought"]
        detail = f"RSI(14): {current_rsi:.1f} (overbought: >{TD['rsi_overbought']})"
        return triggered, detail

    def _check_vix(self, vix_df: pd.DataFrame) -> tuple:
        """Check for extreme VIX complacency (dangerously low VIX)."""
        if vix_df.empty or len(vix_df) < 20:
            return False, "Insufficient VIX data"

        current_vix = vix_df["Close"].iloc[-1]
        vix_20_avg = vix_df["Close"].tail(20).mean()
        relative = current_vix / vix_20_avg if vix_20_avg > 0 else 1

        triggered = (
            current_vix < TD["vix_complacency"]
            or relative < TD["vix_complacency_relative"]
        )

        detail = f"VIX: {current_vix:.1f} (complacent: <{TD['vix_complacency']}), Relative: {relative:.2f}x"
        return triggered, detail

    def _check_green_days(self, df: pd.DataFrame) -> tuple:
        """Check for exhaustion rally — too many consecutive green days."""
        window = TD["consecutive_green_window"]
        threshold = TD["consecutive_green_days"]

        if len(df) < window:
            return False, "Insufficient data"

        recent = df.tail(window)
        green_count = int((recent["Close"] > recent["Open"]).sum())

        triggered = green_count >= threshold
        detail = f"Green days: {green_count}/{window} (threshold: {threshold}/{window})"
        return triggered, detail

    def _check_breadth(self, constituent_data: Optional[dict]) -> tuple:
        """Check for breadth euphoria — nearly everything going up."""
        if not constituent_data:
            return False, "No constituent data"

        breadth = self.nse_fetcher.calculate_breadth(constituent_data)
        pct_above_200 = breadth.get("pct_above_200dma", 0.5)

        triggered = pct_above_200 > TD["breadth_euphoria_pct"]
        detail = f"Above 200DMA: {pct_above_200*100:.0f}% (euphoria: >{TD['breadth_euphoria_pct']*100:.0f}%)"
        return triggered, detail

    def _check_valuation(self, pe: Optional[float]) -> tuple:
        """Check for fundamental overvaluation."""
        if pe is None:
            return False, "P/E not available"

        triggered = pe > TD["pe_overvalued"]
        extreme = pe > TD["pe_extreme"]

        label = "⚠️ BUBBLE" if extreme else "Expensive" if triggered else "Fair"
        detail = f"P/E: {pe:.1f} ({label}, threshold: {TD['pe_overvalued']})"
        return triggered, detail

    def _check_fii_frenzy(self, fii_df: Optional[pd.DataFrame]) -> tuple:
        """Check for FII buying frenzy."""
        if fii_df is None:
            fii_df = self.fii_fetcher.fetch_fii_dii_data(days=10)

        net_5d = self.fii_fetcher.get_fii_net_5day(fii_df)
        triggered = net_5d > TD["fii_buying_frenzy"]

        detail = f"FII Net 5D: ₹{net_5d:.0f} Cr (frenzy: >₹{TD['fii_buying_frenzy']} Cr)"
        return triggered, detail

    def _assess_severity(
        self, criteria: dict, nifty_df: pd.DataFrame, vix_df: pd.DataFrame
    ) -> str:
        """Assess how dangerous the top signal is."""
        score = sum(1 for v in criteria.values() if v)

        # Check for especially dangerous patterns
        if not nifty_df.empty:
            close = nifty_df["Close"]
            # Parabolic rise: >15% gain in 30 days
            if len(close) >= 30:
                monthly_return = (close.iloc[-1] - close.iloc[-30]) / close.iloc[-30]
                if monthly_return > 0.15:
                    score += 2

        if score >= 5:
            return "CRITICAL"
        elif score >= 4:
            return "HIGH"
        elif score >= 3:
            return "MODERATE"
        else:
            return "LOW"

    def _check_global_euphoria(self) -> tuple:
        """Check if all global markets are green simultaneously (risk-on overstretch)."""
        snapshot = self.global_fetcher.get_global_snapshot()
        summary = snapshot["summary"]

        pct_green = summary["green_count"] / summary["fetched"] if summary["fetched"] > 0 else 0
        us_vix = snapshot["indices"].get("us_vix", {}).get("price", 20)

        triggered = pct_green >= 0.80 and us_vix < 15

        detail = (
            f"Global green: {summary['green_count']}/{summary['fetched']} "
            f"({pct_green*100:.0f}%), US VIX: {us_vix:.1f}"
        )
        return triggered, detail

    @property
    def is_top_active(self) -> bool:
        return self._top_active
