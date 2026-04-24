"""
BottomSin — Fundamental Score Aggregator
Assesses market valuation and macro conditions for bottom detection.
"""

import pandas as pd
import numpy as np
import requests
from datetime import datetime
from typing import Optional
import logging

from config.settings import FUNDAMENTAL_WEIGHTS, FUNDAMENTAL_THRESHOLDS as FT
from data.ingestion.fii_dii_fetcher import FIIDIIFetcher

logger = logging.getLogger(__name__)


class FundamentalScorer:
    """
    Generates a Fundamental Score (0-100) based on:
    - Nifty P/E, P/B, Dividend Yield
    - Earnings Yield vs Bond Yield (India Fed Model)
    - FII/DII flow dynamics
    - Buffett Indicator (Market Cap / GDP)
    - Macro indicators (RBI rate, crude, INR)
    """

    # Historical Nifty P/E data points (approximate)
    # Source: niftyindices.com / Trendlyne
    HISTORICAL_PE = {
        "2008_bottom": 12.0,
        "2013_bottom": 16.5,
        "2016_demon": 20.5,
        "2020_covid_bottom": 17.2,
        "2022_correction": 19.5,
        "long_term_avg": 22.0,
        "long_term_median": 21.0,
    }

    def __init__(self):
        self.fii_fetcher = FIIDIIFetcher()
        self.weights = FUNDAMENTAL_WEIGHTS

    def calculate_score(
        self,
        nifty_pe: Optional[float] = None,
        nifty_pb: Optional[float] = None,
        dividend_yield: Optional[float] = None,
        bond_yield_10y: Optional[float] = None,
        fii_df: Optional[pd.DataFrame] = None,
        macro_data: Optional[dict] = None,
    ) -> dict:
        """
        Calculate composite fundamental score.

        Args:
            nifty_pe: Current Nifty P/E ratio
            nifty_pb: Current Nifty P/B ratio
            dividend_yield: Current Nifty dividend yield (%)
            bond_yield_10y: 10-year G-Sec yield (%)
            fii_df: FII/DII flow DataFrame
            macro_data: Dict with macro indicators

        Returns:
            dict with total_score, individual scores, details
        """
        scores = {}
        details = {}

        # ── 1. Nifty P/E Score (20%) ──
        scores["nifty_pe"], details["nifty_pe"] = self._score_pe(nifty_pe)

        # ── 2. Nifty P/B Score (15%) ──
        scores["nifty_pb"], details["nifty_pb"] = self._score_pb(nifty_pb)

        # ── 3. Dividend Yield Score (10%) ──
        scores["dividend_yield"], details["dividend_yield"] = self._score_div_yield(
            dividend_yield
        )

        # ── 4. Earnings Yield vs Bond Yield (15%) ──
        scores["earnings_vs_bond"], details["earnings_vs_bond"] = self._score_earnings_vs_bond(
            nifty_pe, bond_yield_10y
        )

        # ── 5. FII/DII Dynamics (15%) ──
        scores["fii_dii_dynamics"], details["fii_dii_dynamics"] = self._score_fii_dii(
            fii_df
        )

        # ── 6. SIP Flows (5%) ──
        scores["sip_flows"], details["sip_flows"] = self._score_sip()

        # ── 7. Earnings Revisions (10%) ──
        scores["earnings_revisions"], details["earnings_revisions"] = self._score_earnings_revisions()

        # ── 8. Buffett Indicator (10%) ──
        scores["buffett_indicator"], details["buffett_indicator"] = self._score_buffett()

        # ── Macro Overlay (bonus) ──
        macro_bonus, details["macro_overlay"] = self._macro_overlay(macro_data)

        # ── Weighted Total ──
        total = sum(
            scores[key] * self.weights[key]
            for key in scores
            if key in self.weights
        )
        total = min(100, max(0, total + macro_bonus))

        return {
            "total_score": round(total, 1),
            "individual_scores": {k: round(v, 1) for k, v in scores.items()},
            "macro_bonus": round(macro_bonus, 1),
            "details": details,
            "timestamp": datetime.now().isoformat(),
        }

    # ═══════════════════════════════════════════
    #  INDIVIDUAL SCORERS
    # ═══════════════════════════════════════════

    def _score_pe(self, pe: Optional[float]) -> tuple:
        """P/E scoring — lower P/E = higher bottom signal."""
        if pe is None:
            return 0, "P/E data not available"

        if pe <= 15:
            score = 100  # Historically extreme — like 2008
        elif pe <= FT["pe_undervalued"]:
            score = 80
        elif pe <= 20:
            score = 50
        elif pe <= FT["pe_historical_avg"]:
            score = 20
        else:
            score = 0  # Overvalued — not a bottom

        detail = f"Nifty P/E: {pe:.1f} (undervalued: <{FT['pe_undervalued']}, avg: {FT['pe_historical_avg']})"
        return score, detail

    def _score_pb(self, pb: Optional[float]) -> tuple:
        """P/B scoring — lower P/B = deeper value."""
        if pb is None:
            return 0, "P/B data not available"

        if pb <= 2.0:
            score = 100
        elif pb <= FT["pb_undervalued"]:
            score = 70
        elif pb <= 3.0:
            score = 40
        elif pb <= FT["pb_historical_avg"]:
            score = 15
        else:
            score = 0

        detail = f"Nifty P/B: {pb:.2f} (undervalued: <{FT['pb_undervalued']}, avg: {FT['pb_historical_avg']})"
        return score, detail

    def _score_div_yield(self, div_yield: Optional[float]) -> tuple:
        """Dividend yield — higher yield during crash = more attractive."""
        if div_yield is None:
            return 0, "Dividend yield not available"

        if div_yield >= 2.5:
            score = 100
        elif div_yield >= FT["dividend_yield_high"]:
            score = 70
        elif div_yield >= FT["dividend_yield_avg"]:
            score = 30
        else:
            score = 0

        detail = f"Div Yield: {div_yield:.2f}% (attractive: >{FT['dividend_yield_high']}%, avg: {FT['dividend_yield_avg']}%)"
        return score, detail

    def _score_earnings_vs_bond(
        self, pe: Optional[float], bond_yield: Optional[float]
    ) -> tuple:
        """
        India Fed Model: Compare earnings yield (1/PE * 100) to 10Y G-Sec yield.
        If earnings yield > bond yield, equities are attractive.
        """
        if pe is None or bond_yield is None or pe == 0:
            return 0, "Insufficient data for Fed Model"

        earnings_yield = (1 / pe) * 100  # Convert P/E to earnings yield %

        spread = earnings_yield - bond_yield  # Positive = equities attractive

        if spread > 2:
            score = 100  # Equities massively undervalued vs bonds
        elif spread > 1:
            score = 70
        elif spread > 0:
            score = 40
        elif spread > -1:
            score = 15
        else:
            score = 0  # Bonds more attractive

        detail = (
            f"Earnings Yield: {earnings_yield:.2f}%, "
            f"10Y G-Sec: {bond_yield:.2f}%, "
            f"Spread: {spread:+.2f}%"
        )
        return score, detail

    def _score_fii_dii(self, fii_df: Optional[pd.DataFrame]) -> tuple:
        """
        FII/DII dynamics scoring:
        - FII selling decelerating + DII buying up = bottom forming
        """
        if fii_df is None:
            fii_df = self.fii_fetcher.fetch_fii_dii_data(days=15)

        fii_decel = self.fii_fetcher.is_fii_selling_decelerating(fii_df)
        dii_accel = self.fii_fetcher.is_dii_buying_accelerating(fii_df)
        fii_net_5d = self.fii_fetcher.get_fii_net_5day(fii_df)

        score = 0
        if fii_decel:
            score += 40  # FII selling slowing
        if dii_accel:
            score += 30  # DII buying picking up
        if fii_decel and dii_accel:
            score += 30  # Both — strong signal

        detail = (
            f"FII Net 5D: ₹{fii_net_5d:.0f} Cr, "
            f"FII Decelerating: {fii_decel}, "
            f"DII Accelerating: {dii_accel}"
        )
        return min(100, score), detail

    def _score_sip(self) -> tuple:
        """
        SIP flow scoring.
        TODO: Fetch actual AMFI SIP data.
        """
        return 0, "SIP flow data not yet implemented (needs AMFI data)"

    def _score_earnings_revisions(self) -> tuple:
        """
        Earnings revision scoring.
        TODO: Scrape analyst revision data from Trendlyne/Screener.
        """
        return 0, "Earnings revision data not yet implemented"

    def _score_buffett(self) -> tuple:
        """
        Buffett Indicator: Market Cap / GDP.
        TODO: Fetch BSE market cap and GDP data.
        """
        return 0, "Buffett indicator not yet implemented (needs BSE market cap + GDP data)"

    def _macro_overlay(self, macro_data: Optional[dict]) -> tuple:
        """
        Macro bonus/penalty points (not weighted, added directly).

        Possible bonuses:
        - RBI cutting rates: +10
        - Crude falling: +5
        - US Fed dovish pivot: +10
        """
        if macro_data is None:
            return 0, "No macro data available"

        bonus = 0
        signals = []

        if macro_data.get("rbi_cutting", False):
            bonus += 10
            signals.append("RBI rate cut (+10)")

        if macro_data.get("crude_falling", False):
            bonus += 5
            signals.append("Crude oil declining (+5)")

        if macro_data.get("fed_dovish", False):
            bonus += 10
            signals.append("US Fed dovish (+10)")

        if macro_data.get("inr_stabilizing", False):
            bonus += 3
            signals.append("INR stabilizing (+3)")

        detail = ", ".join(signals) if signals else "No macro signals"
        return bonus, detail

    def fetch_live_fundamentals(self) -> dict:
        """
        Attempt to fetch live fundamental data.
        Returns dict with pe, pb, dividend_yield, bond_yield_10y.
        Falls back to reasonable estimates if APIs fail.
        """
        data = {
            "nifty_pe": None,
            "nifty_pb": None,
            "dividend_yield": None,
            "bond_yield_10y": None,
        }

        # Try fetching from NSE India
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
                "Accept": "application/json",
            }

            # NSE P/E data endpoint
            session = requests.Session()
            session.get("https://www.nseindia.com", headers=headers, timeout=10)

            response = session.get(
                "https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%2050",
                headers={**headers, "Referer": "https://www.nseindia.com/"},
                timeout=10,
            )

            if response.status_code == 200:
                nse_data = response.json()
                # Extract P/E from index data
                if "metadata" in nse_data:
                    meta = nse_data["metadata"]
                    data["nifty_pe"] = float(meta.get("pe", 0)) or None
                    data["nifty_pb"] = float(meta.get("pb", 0)) or None
                    data["dividend_yield"] = float(meta.get("dy", 0)) or None

        except Exception as e:
            logger.warning(f"Could not fetch live fundamentals from NSE: {e}")

        # Use reasonable defaults if data not available
        if data["nifty_pe"] is None:
            data["nifty_pe"] = 21.5  # Use a reasonable current estimate
            logger.info("Using estimated P/E: 21.5")

        if data["nifty_pb"] is None:
            data["nifty_pb"] = 3.2
            logger.info("Using estimated P/B: 3.2")

        if data["dividend_yield"] is None:
            data["dividend_yield"] = 1.3
            logger.info("Using estimated Div Yield: 1.3%")

        if data["bond_yield_10y"] is None:
            data["bond_yield_10y"] = 7.1  # Approximate 10Y G-Sec yield
            logger.info("Using estimated 10Y yield: 7.1%")

        return data


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    scorer = FundamentalScorer()

    print("📊 Fetching live fundamental data...")
    fund_data = scorer.fetch_live_fundamentals()
    print(f"  P/E: {fund_data['nifty_pe']}")
    print(f"  P/B: {fund_data['nifty_pb']}")
    print(f"  Div Yield: {fund_data['dividend_yield']}%")
    print(f"  10Y Bond: {fund_data['bond_yield_10y']}%")

    print("\n⚙️ Calculating fundamental score...")
    result = scorer.calculate_score(**fund_data)

    print(f"\n{'='*50}")
    print(f"  📊 FUNDAMENTAL SCORE: {result['total_score']}/100")
    print(f"  Macro Bonus: +{result['macro_bonus']}")
    print(f"{'='*50}")
    for indicator, score in result["individual_scores"].items():
        weight = FUNDAMENTAL_WEIGHTS.get(indicator, 0) * 100
        print(f"    {indicator:22s}: {score:5.1f}/100  (weight: {weight:.0f}%)")
        if indicator in result["details"]:
            print(f"      └─ {result['details'][indicator]}")
