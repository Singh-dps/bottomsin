"""
BottomSin — Composite Bottom Scorer & Signal Generator
Combines Technical, Fundamental, and Sentiment scores into a unified bottom signal.
"""

import json
from datetime import datetime
from typing import Optional
import logging

from config.settings import (
    COMPOSITE_WEIGHTS,
    CONSENSUS_BOOST,
    DIVERGENCE_PENALTY,
    SIGNAL_THRESHOLDS,
)

logger = logging.getLogger(__name__)


class BottomScorer:
    """
    Aggregates scores from all three engines into a final bottom signal.

    Weights:
        Technical:   40%
        Fundamental: 35%
        Sentiment:   25%

    Confidence Multipliers:
        All 3 engines > 60 → 1.15x boost (consensus)
        Any engine < 20 → 0.85x penalty (divergence)
    """

    SIGNAL_NAMES = {
        "no_signal": ("⚪ NO SIGNAL", "No actionable signal"),
        "watch": ("🟡 WATCH", "Early signs — build watchlist, prepare capital"),
        "prepare": ("🟠 PREPARE", "Bottom forming — deploy 25% capital"),
        "scale_in": ("🔴 SCALE IN", "Strong bottom — deploy 50% capital"),
        "full_deploy": ("🟢 FULL DEPLOY", "High conviction — deploy remaining capital"),
    }

    def calculate(
        self,
        technical_result: dict,
        fundamental_result: dict,
        sentiment_result: dict,
        crash_data: Optional[dict] = None,
    ) -> dict:
        """
        Calculate composite bottom score and generate signal.

        Args:
            technical_result: Output from TechnicalScorer.calculate_score()
            fundamental_result: Output from FundamentalScorer.calculate_score()
            sentiment_result: Output from SentimentScorer.calculate_score()
            crash_data: Output from CrashDetector.evaluate()

        Returns:
            Complete bottom signal with score, level, and action plan
        """
        tech_score = technical_result.get("total_score", 0)
        fund_score = fundamental_result.get("total_score", 0)
        sent_score = sentiment_result.get("total_score", 0)

        # ── Weighted Composite ──
        composite = (
            tech_score * COMPOSITE_WEIGHTS["technical"]
            + fund_score * COMPOSITE_WEIGHTS["fundamental"]
            + sent_score * COMPOSITE_WEIGHTS["sentiment"]
        )

        # ── Confidence Multiplier ──
        multiplier = 1.0
        multiplier_reasons = []

        # Consensus boost: all engines agree
        if tech_score > 60 and fund_score > 60 and sent_score > 60:
            multiplier *= CONSENSUS_BOOST
            multiplier_reasons.append(f"Consensus boost: all engines > 60 (×{CONSENSUS_BOOST})")

        # Divergence penalty: any engine disagrees strongly
        if tech_score < 20 or fund_score < 20 or sent_score < 20:
            multiplier *= DIVERGENCE_PENALTY
            low_engine = (
                "Technical" if tech_score < 20
                else "Fundamental" if fund_score < 20
                else "Sentiment"
            )
            multiplier_reasons.append(
                f"Divergence penalty: {low_engine} < 20 (×{DIVERGENCE_PENALTY})"
            )

        final_score = min(100, max(0, composite * multiplier))

        # ── Signal Level ──
        signal_level = self._determine_signal_level(final_score)
        signal_name, signal_action = self.SIGNAL_NAMES[signal_level]

        # ── Allocation Suggestion ──
        allocation = self._suggest_allocation(signal_level)

        # ── Key Signals Summary ──
        key_signals = self._extract_key_signals(
            technical_result, fundamental_result, sentiment_result
        )

        # ── Crash Context ──
        crash_context = {}
        if crash_data:
            crash_context = {
                "crash_active": crash_data.get("crash_active", False),
                "crash_day_count": crash_data.get("crash_day_count", 0),
                "criteria_count": crash_data.get("criteria_count", 0),
                "drawdown": crash_data.get("details", {}).get("drawdown", ""),
            }

        return {
            "final_score": round(final_score, 1),
            "composite_raw": round(composite, 1),
            "confidence_multiplier": round(multiplier, 2),
            "multiplier_reasons": multiplier_reasons,

            "technical_score": round(tech_score, 1),
            "fundamental_score": round(fund_score, 1),
            "sentiment_score": round(sent_score, 1),

            "signal_level": signal_level,
            "signal_name": signal_name,
            "signal_action": signal_action,
            "suggested_allocation": allocation,

            "key_signals": key_signals,
            "crash_context": crash_context,

            "timestamp": datetime.now().isoformat(),
        }

    def _determine_signal_level(self, score: float) -> str:
        """Map score to signal level."""
        if score >= SIGNAL_THRESHOLDS["scale_in"]:
            return "full_deploy"
        elif score >= SIGNAL_THRESHOLDS["prepare"]:
            return "scale_in"
        elif score >= SIGNAL_THRESHOLDS["watch"]:
            return "prepare"
        elif score >= SIGNAL_THRESHOLDS["no_signal"]:
            return "watch"
        else:
            return "no_signal"

    def _suggest_allocation(self, signal_level: str) -> dict:
        """Suggest capital allocation based on signal level."""
        allocations = {
            "no_signal": {
                "total_pct": 0,
                "strategy": "Stay in cash / existing positions. No action needed.",
                "instruments": [],
            },
            "watch": {
                "total_pct": 0,
                "strategy": "Build watchlist. Prepare capital. No deployment yet.",
                "instruments": [
                    "Start tracking: Nifty BeES, quality large-caps",
                    "Set limit orders 2-3% below current levels",
                ],
            },
            "prepare": {
                "total_pct": 25,
                "strategy": "Deploy 25% of crash allocation via STP/staggered buying.",
                "instruments": [
                    "Nifty BeES / Nifty 50 Index Fund (10%)",
                    "Top 5 Nifty stocks by weight (10%)",
                    "Liquid Fund → Equity STP over 2 weeks (5%)",
                ],
            },
            "scale_in": {
                "total_pct": 50,
                "strategy": "Deploy 50% of crash allocation. Add mid-caps selectively.",
                "instruments": [
                    "Nifty 50 ETF (15%)",
                    "Bank Nifty ETF (10%)",
                    "Quality large-caps: HDFC Bank, Reliance, TCS, Infy (15%)",
                    "Select mid-caps showing strength (10%)",
                ],
            },
            "full_deploy": {
                "total_pct": 100,
                "strategy": "Deploy remaining capital. Aggressive positioning.",
                "instruments": [
                    "Nifty 50 ETF (20%)",
                    "Bank Nifty ETF (15%)",
                    "Sectoral leaders — IT, Pharma, FMCG (25%)",
                    "Quality mid & small-caps (20%)",
                    "High-beta recovery plays (20%)",
                ],
            },
        }

        return allocations.get(signal_level, allocations["no_signal"])

    def _extract_key_signals(
        self,
        tech: dict,
        fund: dict,
        sent: dict,
    ) -> list:
        """Extract the most important signals from all three engines."""
        signals = []

        # Technical signals
        tech_scores = tech.get("individual_scores", {})
        tech_details = tech.get("details", {})

        for indicator, score in tech_scores.items():
            if score >= 60:
                detail = tech_details.get(indicator, "")
                signals.append({
                    "type": "technical",
                    "indicator": indicator,
                    "score": score,
                    "detail": str(detail)[:100],
                    "status": "✅",
                })
            elif score >= 30:
                signals.append({
                    "type": "technical",
                    "indicator": indicator,
                    "score": score,
                    "detail": str(tech_details.get(indicator, ""))[:100],
                    "status": "⚠️",
                })

        # Fundamental signals
        fund_scores = fund.get("individual_scores", {})
        fund_details = fund.get("details", {})

        for indicator, score in fund_scores.items():
            if score >= 60:
                signals.append({
                    "type": "fundamental",
                    "indicator": indicator,
                    "score": score,
                    "detail": str(fund_details.get(indicator, ""))[:100],
                    "status": "✅",
                })

        # Sentiment signals
        sent_scores = sent.get("individual_scores", {})
        sent_details = sent.get("details", {})

        for indicator, score in sent_scores.items():
            if score >= 50:
                signals.append({
                    "type": "sentiment",
                    "indicator": indicator,
                    "score": score,
                    "detail": str(sent_details.get(indicator, ""))[:100],
                    "status": "✅",
                })

        # Sort by score descending
        signals.sort(key=lambda x: x["score"], reverse=True)

        return signals[:10]  # Top 10 signals

    def format_console_output(self, result: dict) -> str:
        """Format the bottom signal for console display."""
        lines = []
        lines.append("")
        lines.append("╔" + "═" * 58 + "╗")
        lines.append("║" + "  🔻 BottomSin — Market Bottom Analysis".ljust(58) + "║")
        lines.append("║" + f"  {datetime.now().strftime('%d %b %Y, %H:%M IST')}".ljust(58) + "║")
        lines.append("╠" + "═" * 58 + "╣")

        # Crash status
        crash = result.get("crash_context", {})
        if crash.get("crash_active"):
            lines.append("║" + f"  📉 CRASH STATUS: ACTIVE (Day {crash.get('crash_day_count', '?')})".ljust(58) + "║")
        else:
            lines.append("║" + "  📊 MARKET STATUS: Monitoring Mode".ljust(58) + "║")

        lines.append("╠" + "═" * 58 + "╣")

        # Main score
        score = result["final_score"]
        signal = result["signal_name"]
        bar_filled = int(score / 100 * 20)
        bar = "█" * bar_filled + "░" * (20 - bar_filled)

        lines.append("║" + f"  BOTTOM SCORE: {score}/100  {signal}".ljust(58) + "║")
        lines.append("║" + f"  [{bar}]".ljust(58) + "║")
        lines.append("║" + "".ljust(58) + "║")

        # Individual engine scores
        tech = result["technical_score"]
        fund = result["fundamental_score"]
        sent = result["sentiment_score"]

        tech_bar = "█" * int(tech / 10) + "░" * (10 - int(tech / 10))
        fund_bar = "█" * int(fund / 10) + "░" * (10 - int(fund / 10))
        sent_bar = "█" * int(sent / 10) + "░" * (10 - int(sent / 10))

        lines.append("║" + f"  🔧 Technical:    {tech:5.1f}/100  [{tech_bar}]".ljust(58) + "║")
        lines.append("║" + f"  📊 Fundamental:  {fund:5.1f}/100  [{fund_bar}]".ljust(58) + "║")
        lines.append("║" + f"  📰 Sentiment:    {sent:5.1f}/100  [{sent_bar}]".ljust(58) + "║")

        # Confidence multiplier
        mult = result["confidence_multiplier"]
        if mult != 1.0:
            lines.append("║" + f"  🎯 Confidence:   ×{mult:.2f}".ljust(58) + "║")
            for reason in result.get("multiplier_reasons", []):
                lines.append("║" + f"     └─ {reason[:48]}".ljust(58) + "║")

        lines.append("╠" + "═" * 58 + "╣")

        # Key signals
        signals = result.get("key_signals", [])
        if signals:
            lines.append("║" + "  🔑 KEY SIGNALS:".ljust(58) + "║")
            for sig in signals[:6]:
                status = sig["status"]
                name = sig["indicator"].replace("_", " ").title()
                lines.append("║" + f"  {status} {name}: {sig['score']:.0f}/100".ljust(58) + "║")
        
        lines.append("╠" + "═" * 58 + "╣")

        # Action
        alloc = result["suggested_allocation"]
        lines.append("║" + f"  📋 ACTION: {result['signal_action'][:45]}".ljust(58) + "║")
        if alloc["total_pct"] > 0:
            lines.append("║" + f"  💰 Deploy: {alloc['total_pct']}% of crash capital".ljust(58) + "║")
            for inst in alloc["instruments"][:3]:
                lines.append("║" + f"     • {inst[:49]}".ljust(58) + "║")

        lines.append("╚" + "═" * 58 + "╝")

        return "\n".join(lines)


if __name__ == "__main__":
    # Demo with sample scores
    scorer = BottomScorer()

    # Simulate a moderate bottom scenario
    tech_result = {
        "total_score": 65,
        "individual_scores": {
            "rsi": 80, "macd_divergence": 50, "bollinger_bands": 70,
            "india_vix": 60, "volume_climax": 75, "market_breadth": 55,
            "advance_decline": 40, "put_call_ratio": 0, "delivery_pct": 0,
            "supertrend": 30,
        },
        "details": {
            "rsi": "RSI(14)=28, Weekly RSI≈31",
            "india_vix": "VIX=27.5, Peak=34.2, Declining=True",
            "volume_climax": "Volume climax: 3.2x avg on red candle",
        },
    }

    fund_result = {
        "total_score": 55,
        "individual_scores": {
            "nifty_pe": 70, "nifty_pb": 50, "dividend_yield": 30,
            "earnings_vs_bond": 60, "fii_dii_dynamics": 45,
            "sip_flows": 0, "earnings_revisions": 0, "buffett_indicator": 0,
        },
        "details": {
            "nifty_pe": "P/E: 18.5 (undervalued: <18, avg: 22)",
            "earnings_vs_bond": "EY: 5.4%, 10Y: 7.1%, Spread: -1.7%",
        },
    }

    sent_result = {
        "total_score": 45,
        "individual_scores": {
            "news_sentiment": 65, "social_media_fear": 30,
            "google_trends": 50, "youtube_panic": 40,
            "fii_selling_pace": 0, "mf_redemptions": 0,
        },
        "details": {
            "news_sentiment": "Fear score: 42, Headlines: 60",
        },
    }

    crash_data = {
        "crash_active": True,
        "crash_day_count": 8,
        "criteria_count": 4,
    }

    result = scorer.calculate(tech_result, fund_result, sent_result, crash_data)
    print(scorer.format_console_output(result))
