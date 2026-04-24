"""
BottomSin — Crash Detector (Phase 0 Gate)
Determines whether the market is in a crash state before activating bottom detection.
"""

import pandas as pd
import numpy as np
import json
from datetime import datetime
from typing import Optional
import logging

from config.settings import CRASH_DETECTION as CD
from data.ingestion.nse_fetcher import NSEFetcher
from data.ingestion.fii_dii_fetcher import FIIDIIFetcher

logger = logging.getLogger(__name__)


class CrashDetector:
    """
    Gate module: determines if the market is in crash mode.
    Requires 3 out of 5 criteria to be met for crash confirmation.

    Criteria:
    1. Nifty 50 drawdown >= 10% within 30 days
    2. India VIX > 25 or > 1.5x its 20-day average
    3. 5 out of 7 sessions are red
    4. > 80% of Nifty 500 stocks below 200 DMA
    5. FII net selling > ₹5,000 Cr in 5 days
    """

    def __init__(self):
        self.nse_fetcher = NSEFetcher()
        self.fii_fetcher = FIIDIIFetcher()
        self._crash_active = False
        self._crash_start_date = None
        self._crash_day_count = 0

    def evaluate(
        self,
        nifty_df: pd.DataFrame,
        vix_df: pd.DataFrame,
        constituent_data: Optional[dict] = None,
        fii_df: Optional[pd.DataFrame] = None,
    ) -> dict:
        """
        Evaluate all 5 crash criteria.

        Returns:
            dict with:
                - is_crash: bool
                - criteria_met: dict of {criterion: bool}
                - criteria_count: int (how many triggered)
                - details: dict with supporting data
                - crash_day_count: int (days since crash started)
        """
        criteria = {}
        details = {}

        # ── Criterion 1: Drawdown ──
        criteria["drawdown"], details["drawdown"] = self._check_drawdown(nifty_df)

        # ── Criterion 2: VIX Spike ──
        criteria["vix_spike"], details["vix_spike"] = self._check_vix(vix_df)

        # ── Criterion 3: Consecutive Red Days ──
        criteria["red_days"], details["red_days"] = self._check_red_days(nifty_df)

        # ── Criterion 4: Breadth Collapse ──
        criteria["breadth_collapse"], details["breadth_collapse"] = self._check_breadth(
            constituent_data
        )

        # ── Criterion 5: FII Selling ──
        criteria["fii_selling"], details["fii_selling"] = self._check_fii_selling(fii_df)

        # Count how many criteria are met
        count = sum(1 for v in criteria.values() if v)
        is_crash = count >= CD["min_criteria_for_crash"]

        # Update state machine
        if is_crash and not self._crash_active:
            self._crash_active = True
            self._crash_start_date = datetime.now()
            self._crash_day_count = 1
            logger.warning(f"🔴 CRASH DETECTED! {count}/5 criteria met.")
        elif is_crash and self._crash_active:
            self._crash_day_count += 1
        elif not is_crash and self._crash_active:
            # Crash ended — need sustained improvement (3 consecutive non-crash checks)
            # For simplicity, we end crash if criteria drop below threshold
            self._crash_active = False
            logger.info(f"🟢 Crash ended after {self._crash_day_count} checks.")
            self._crash_day_count = 0

        result = {
            "is_crash": is_crash,
            "criteria_met": criteria,
            "criteria_count": count,
            "details": details,
            "crash_active": self._crash_active,
            "crash_day_count": self._crash_day_count,
            "crash_start_date": self._crash_start_date.isoformat() if self._crash_start_date else None,
            "timestamp": datetime.now().isoformat(),
        }

        return result

    # ═══════════════════════════════════════════
    #  INDIVIDUAL CRITERIA CHECKS
    # ═══════════════════════════════════════════

    def _check_drawdown(self, nifty_df: pd.DataFrame) -> tuple:
        """
        Criterion 1: Nifty 50 drawdown >= 10% from recent high within 30 days.
        """
        if nifty_df.empty or len(nifty_df) < CD["drawdown_lookback_days"]:
            return False, "Insufficient data"

        lookback = nifty_df.tail(CD["drawdown_lookback_days"])
        peak = lookback["High"].max()
        current = nifty_df["Close"].iloc[-1]
        drawdown = (current - peak) / peak

        triggered = drawdown <= CD["drawdown_threshold"]

        detail = f"Drawdown: {drawdown*100:.1f}% (threshold: {CD['drawdown_threshold']*100:.0f}%), Peak: {peak:.0f}, Current: {current:.0f}"
        return triggered, detail

    def _check_vix(self, vix_df: pd.DataFrame) -> tuple:
        """
        Criterion 2: India VIX > 25 OR VIX > 1.5x its 20-day average.
        """
        if vix_df.empty or len(vix_df) < 20:
            return False, "Insufficient VIX data"

        current_vix = vix_df["Close"].iloc[-1]
        vix_20_avg = vix_df["Close"].tail(20).mean()
        relative_spike = current_vix / vix_20_avg if vix_20_avg > 0 else 0

        triggered = (
            current_vix > CD["vix_absolute_threshold"]
            or relative_spike > CD["vix_relative_spike"]
        )

        detail = f"VIX: {current_vix:.1f} (threshold: {CD['vix_absolute_threshold']}), Relative: {relative_spike:.2f}x avg ({vix_20_avg:.1f})"
        return triggered, detail

    def _check_red_days(self, nifty_df: pd.DataFrame) -> tuple:
        """
        Criterion 3: 5+ out of 7 sessions are red.
        """
        window = CD["consecutive_red_window"]
        threshold = CD["consecutive_red_days"]

        if len(nifty_df) < window:
            return False, "Insufficient data"

        red_count = self.nse_fetcher.calculate_consecutive_red_days(nifty_df, window)
        triggered = red_count >= threshold

        detail = f"Red days: {red_count}/{window} (threshold: {threshold}/{window})"
        return triggered, detail

    def _check_breadth(self, constituent_data: Optional[dict]) -> tuple:
        """
        Criterion 4: >80% of stocks below 200 DMA.
        """
        if not constituent_data:
            return False, "No constituent data available"

        breadth = self.nse_fetcher.calculate_breadth(constituent_data)
        pct_below_200 = 1 - breadth.get("pct_above_200dma", 0.5)

        triggered = pct_below_200 > CD["breadth_collapse_pct"]

        detail = (
            f"Below 200DMA: {pct_below_200*100:.0f}% "
            f"(threshold: {CD['breadth_collapse_pct']*100:.0f}%), "
            f"Stocks: {breadth.get('total_stocks', 0)}"
        )
        return triggered, detail

    def _check_fii_selling(self, fii_df: Optional[pd.DataFrame]) -> tuple:
        """
        Criterion 5: FII net selling > ₹5,000 Cr in 5 days.
        """
        if fii_df is None:
            fii_df = self.fii_fetcher.fetch_fii_dii_data(days=10)

        net_5day = self.fii_fetcher.get_fii_net_5day(fii_df)

        triggered = net_5day < CD["fii_selling_threshold"]

        detail = f"FII Net (5-day): ₹{net_5day:.0f} Cr (threshold: ₹{CD['fii_selling_threshold']} Cr)"
        return triggered, detail

    # ═══════════════════════════════════════════
    #  STATE ACCESS
    # ═══════════════════════════════════════════

    @property
    def is_crash_active(self) -> bool:
        return self._crash_active

    @property
    def crash_day_count(self) -> int:
        return self._crash_day_count

    def reset(self):
        """Reset crash state."""
        self._crash_active = False
        self._crash_start_date = None
        self._crash_day_count = 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    detector = CrashDetector()
    fetcher = NSEFetcher()

    print("🔍 Running Crash Detection...")
    print("=" * 60)

    nifty = fetcher.fetch_nifty50(period="3mo")
    vix = fetcher.fetch_india_vix(period="3mo")

    print("Fetching constituents (15 stocks for speed)...")
    constituents = fetcher.fetch_constituent_data(
        tickers=fetcher.NIFTY50_CONSTITUENTS[:15], period="1y"
    )

    result = detector.evaluate(nifty, vix, constituents)

    print(f"\n{'='*60}")
    crash_emoji = "🔴 CRASH ACTIVE" if result["is_crash"] else "🟢 NO CRASH"
    print(f"  Status: {crash_emoji}")
    print(f"  Criteria Met: {result['criteria_count']}/5 (need {CD['min_criteria_for_crash']})")
    print(f"{'='*60}")

    for criterion, met in result["criteria_met"].items():
        icon = "✅" if met else "❌"
        print(f"\n  {icon} {criterion.upper()}")
        print(f"     {result['details'][criterion]}")
