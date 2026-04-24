"""
BottomSin — Technical Score Aggregator
Combines all technical indicator signals into a single weighted score (0-100).
"""

import pandas as pd
import numpy as np
import json
from datetime import datetime
from typing import Optional
import logging

from config.settings import TECHNICAL_WEIGHTS, TECHNICAL_PARAMS as TP
from engines.technical.indicators import TechnicalIndicators
from data.ingestion.nse_fetcher import NSEFetcher

logger = logging.getLogger(__name__)


class TechnicalScorer:
    """
    Aggregates all technical indicators into a bottom detection score.
    Score of 0 = no bottom signal, 100 = maximum bottom signal.
    """

    def __init__(self):
        self.indicators = TechnicalIndicators()
        self.fetcher = NSEFetcher()
        self.weights = TECHNICAL_WEIGHTS

    def calculate_score(
        self,
        nifty_df: pd.DataFrame,
        vix_df: pd.DataFrame,
        constituent_data: Optional[dict] = None,
    ) -> dict:
        """
        Calculate the composite technical score.

        Args:
            nifty_df: Nifty 50 OHLCV DataFrame
            vix_df: India VIX DataFrame
            constituent_data: Dict of constituent DataFrames for breadth

        Returns:
            dict with total_score, individual_scores, and details
        """
        # Compute all indicators on Nifty data
        df = self.indicators.compute_all(nifty_df)

        if df.empty:
            return self._empty_result()

        scores = {}
        details = {}

        # ── 1. RSI Score (12%) ──
        scores["rsi"], details["rsi"] = self._score_rsi(df)

        # ── 2. MACD Divergence Score (10%) ──
        scores["macd_divergence"], details["macd_divergence"] = self._score_macd(df)

        # ── 3. Bollinger Bands Score (8%) ──
        scores["bollinger_bands"], details["bollinger_bands"] = self._score_bollinger(df)

        # ── 4. India VIX Score (15%) ──
        scores["india_vix"], details["india_vix"] = self._score_vix(vix_df)

        # ── 5. Volume Climax Score (12%) ──
        scores["volume_climax"], details["volume_climax"] = self._score_volume_climax(df)

        # ── 6. Market Breadth Score (10%) ──
        scores["market_breadth"], details["market_breadth"] = self._score_breadth(
            constituent_data
        )

        # ── 7. Advance/Decline Score (8%) ──
        scores["advance_decline"], details["advance_decline"] = self._score_ad_ratio(
            constituent_data
        )

        # ── 8. Put/Call Ratio Score (10%) ──
        # PCR data requires options chain — use proxy for now
        scores["put_call_ratio"], details["put_call_ratio"] = self._score_pcr()

        # ── 9. Delivery % Score (8%) ──
        scores["delivery_pct"], details["delivery_pct"] = self._score_delivery()

        # ── 10. Supertrend Score (7%) ──
        scores["supertrend"], details["supertrend"] = self._score_supertrend(df)

        # ── Weighted Total ──
        total = sum(
            scores[key] * self.weights[key]
            for key in scores
            if key in self.weights
        )
        total = min(100, max(0, total))

        return {
            "total_score": round(total, 1),
            "individual_scores": {k: round(v, 1) for k, v in scores.items()},
            "details": details,
            "timestamp": datetime.now().isoformat(),
            "nifty_close": float(df["Close"].iloc[-1]),
        }

    # ═══════════════════════════════════════════
    #  INDIVIDUAL SCORERS
    # ═══════════════════════════════════════════

    def _score_rsi(self, df: pd.DataFrame) -> tuple:
        """Score RSI — lower RSI during a crash = higher bottom probability."""
        rsi_col = f"rsi_{TP['rsi_period']}"
        if rsi_col not in df.columns:
            return 0, "RSI not available"

        rsi = df[rsi_col].iloc[-1]

        if pd.isna(rsi):
            return 0, "RSI is NaN"

        # Linear mapping: RSI 40→0 maps to score 0, RSI 0→0 maps to score 100
        if rsi >= 40:
            score = 0
        elif rsi <= 15:
            score = 100
        else:
            score = ((40 - rsi) / 25) * 100

        # Bonus: Check weekly RSI (approximate via 5-day resample)
        weekly_rsi = df[rsi_col].tail(5).mean()
        if weekly_rsi < 30:
            score = min(100, score + 15)

        detail = f"RSI(14)={rsi:.1f}, Weekly RSI≈{weekly_rsi:.1f}"
        return score, detail

    def _score_macd(self, df: pd.DataFrame) -> tuple:
        """Score MACD — bullish divergence is a strong bottom signal."""
        divergence = self.indicators.detect_bullish_divergence(df)

        score = 0
        if divergence["detected"]:
            score = min(100, 50 + divergence["strength"])

        # Also check histogram slope (turning up from deep negative)
        if "macd_histogram" in df.columns:
            hist = df["macd_histogram"].dropna()
            if len(hist) >= 3:
                if hist.iloc[-1] > hist.iloc[-2] and hist.iloc[-2] < hist.iloc[-3]:
                    score = min(100, score + 25)

        detail = divergence["details"]
        if "macd_histogram" in df.columns:
            detail += f" | Histogram: {df['macd_histogram'].iloc[-1]:.2f}"

        return score, detail

    def _score_bollinger(self, df: pd.DataFrame) -> tuple:
        """Score Bollinger Bands — price at/below lower band = oversold extremes."""
        if "bb_lower" not in df.columns:
            return 0, "Bollinger Bands not available"

        close = df["Close"].iloc[-1]
        bb_lower = df["bb_lower"].iloc[-1]
        bb_mid = df["bb_mid"].iloc[-1]

        if pd.isna(bb_lower) or pd.isna(bb_mid):
            return 0, "BB values are NaN"

        score = 0

        # Price below lower band
        if close < bb_lower:
            distance_pct = (bb_lower - close) / bb_lower * 100
            score = min(100, 50 + distance_pct * 10)
        elif close < bb_mid:
            # Price between lower and mid
            range_pct = (bb_mid - close) / (bb_mid - bb_lower) if (bb_mid - bb_lower) > 0 else 0
            score = range_pct * 40

        detail = f"Close={close:.0f}, BB Lower={bb_lower:.0f}, BB Mid={bb_mid:.0f}"
        return score, detail

    def _score_vix(self, vix_df: pd.DataFrame) -> tuple:
        """Score India VIX — high VIX declining = bottom forming."""
        vix_analysis = self.indicators.get_vix_analysis(vix_df)

        detail = (
            f"VIX={vix_analysis['current']:.1f}, "
            f"Peak={vix_analysis['peak']:.1f}, "
            f"Avg20={vix_analysis.get('avg_20', 0):.1f}, "
            f"Declining={vix_analysis['declining']}"
        )

        return vix_analysis["score"], detail

    def _score_volume_climax(self, df: pd.DataFrame) -> tuple:
        """Score volume climax — selling exhaustion signal."""
        climax = self.indicators.detect_volume_climax(df)
        capitulation = self.indicators.detect_capitulation_candle(df)

        score = 0
        if climax["detected"]:
            score = min(100, climax["strength"])
        if capitulation["detected"]:
            score = min(100, score + capitulation["strength"] * 0.5)

        detail = climax["details"]
        if capitulation["detected"]:
            detail += f" | {capitulation['details']}"

        return score, detail

    def _score_breadth(self, constituent_data: Optional[dict]) -> tuple:
        """Score market breadth — extreme breadth collapse starting to recover."""
        if not constituent_data:
            return 0, "No constituent data available"

        breadth = self.fetcher.calculate_breadth(constituent_data)

        pct_above_50 = breadth.get("pct_above_50dma", 0.5)
        pct_above_200 = breadth.get("pct_above_200dma", 0.5)

        score = 0

        # Extreme breadth collapse
        if pct_above_50 < 0.15:
            score = 80  # Extreme fear — very few stocks above 50 DMA
        elif pct_above_50 < 0.25:
            score = 60
        elif pct_above_50 < 0.40:
            score = 30

        # 200 DMA breadth collapse
        if pct_above_200 < 0.20:
            score = min(100, score + 20)

        detail = (
            f"Above 50DMA: {pct_above_50*100:.0f}%, "
            f"Above 200DMA: {pct_above_200*100:.0f}% "
            f"({breadth.get('total_stocks', 0)} stocks)"
        )

        return score, detail

    def _score_ad_ratio(self, constituent_data: Optional[dict]) -> tuple:
        """Score Advance/Decline ratio."""
        if not constituent_data:
            return 0, "No constituent data"

        ad = self.fetcher.calculate_advance_decline(constituent_data)

        score = 0
        if ad < 0.3:
            score = 80  # Extreme — very few advancers
        elif ad < 0.5:
            score = 50
        elif ad < 0.8:
            score = 20

        detail = f"A/D Ratio: {ad:.2f}"
        return score, detail

    def _score_pcr(self) -> tuple:
        """
        Score Put/Call Ratio.
        TODO: Implement actual PCR fetching from NSE options chain.
        For now, returns neutral score.
        """
        # Placeholder — PCR data needs options chain access
        return 0, "PCR data not yet implemented (needs NSE options chain)"

    def _score_delivery(self) -> tuple:
        """
        Score Delivery % on down days.
        TODO: Implement actual delivery % from NSE bhav copy.
        """
        # Placeholder — delivery data needs NSE bhav copy
        return 0, "Delivery % not yet implemented (needs NSE bhav copy)"

    def _score_supertrend(self, df: pd.DataFrame) -> tuple:
        """Score Supertrend flip."""
        flip = self.indicators.detect_supertrend_flip(df)

        score = flip["strength"] if flip["detected"] else 0

        # Also give partial score if supertrend is bearish but price is approaching
        if not flip["detected"] and "supertrend" in df.columns:
            close = df["Close"].iloc[-1]
            st = df["supertrend"].iloc[-1]
            if not pd.isna(st) and st > 0:
                distance_pct = (st - close) / st * 100 if st > close else 0
                if distance_pct < 1:  # Within 1% of flip
                    score = 40

        return score, flip["details"]

    def _empty_result(self) -> dict:
        return {
            "total_score": 0,
            "individual_scores": {},
            "details": {},
            "timestamp": datetime.now().isoformat(),
            "nifty_close": 0,
        }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    fetcher = NSEFetcher()
    scorer = TechnicalScorer()

    print("📊 Fetching data for technical scoring...")
    nifty_df = fetcher.fetch_nifty50(period="1y")
    vix_df = fetcher.fetch_india_vix(period="3mo")

    print("🏗️ Fetching constituent data (first 15 for speed)...")
    constituents = fetcher.fetch_constituent_data(
        tickers=fetcher.NIFTY50_CONSTITUENTS[:15], period="1y"
    )

    print("\n⚙️ Calculating technical score...")
    result = scorer.calculate_score(nifty_df, vix_df, constituents)

    print(f"\n{'='*50}")
    print(f"  🔧 TECHNICAL SCORE: {result['total_score']}/100")
    print(f"{'='*50}")
    print(f"  Nifty Close: {result['nifty_close']:.0f}")
    print(f"\n  Individual Scores:")
    for indicator, score in result["individual_scores"].items():
        weight = TECHNICAL_WEIGHTS.get(indicator, 0) * 100
        print(f"    {indicator:20s}: {score:5.1f}/100  (weight: {weight:.0f}%)")
        if indicator in result["details"]:
            print(f"      └─ {result['details'][indicator]}")
