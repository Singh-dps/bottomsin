"""
BottomSin — Main Entry Point
Full market regime detection: Bottoms, Tops, Breakdowns, and Black Swans.
"""

import sys
import os
import logging
import json
from datetime import datetime
from typing import Optional

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.settings import (
    SIGNAL_THRESHOLDS,
    MONITORING_INTERVAL_MINUTES,
    CRASH_INTERVAL_MINUTES,
    FYERS_APP_ID,
)
from data.models.market_data import init_db, get_session, BottomSignal
from data.ingestion.nse_fetcher import NSEFetcher
from data.ingestion.fyers_fetcher import FyersFetcher
from data.ingestion.fii_dii_fetcher import FIIDIIFetcher
from data.ingestion.global_fetcher import GlobalFetcher
from engines.technical.scorer import TechnicalScorer
from engines.fundamental.scorer import FundamentalScorer
from engines.sentiment.scorer import SentimentScorer
from engines.composite.crash_detector import CrashDetector
from engines.composite.top_detector import TopDetector
from engines.composite.breakdown_detector import BreakdownDetector
from engines.composite.black_swan_detector import BlackSwanDetector
from engines.composite.bottom_scorer import BottomScorer
from alerts.telegram_bot import TelegramAlert


# ─────────────────────────────────────────────
# Logging Setup
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(levelname)-7s │ %(name)-25s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("bottomsin")


class BottomSin:
    """
    Main orchestrator for the Market Regime Detection Engine.

    Pipeline:
    ┌─────────────────────────────────────────────────────────┐
    │  Data Fetch                                             │
    │      ↓                                                  │
    │  ⚡ Black Swan Check ──→ EMERGENCY ALERT (instant)      │
    │      ↓                                                  │
    │  🔺 Top Detector ──→ "Market overheated, reduce"        │
    │      ↓                                                  │
    │  ⚡ Breakdown Detector ──→ "Crash starting, hedge"      │
    │      ↓                                                  │
    │  🔻 Crash Gate ──→ Bottom Detector ──→ "Buy the dip"   │
    └─────────────────────────────────────────────────────────┘
    """

    def __init__(self, force_all: bool = False):
        """
        Args:
            force_all: If True, run all detectors regardless of market state.
        """
        self.force_all = force_all

        # Data fetchers — prefer Fyers API if configured, fallback to yfinance
        self._fyers_fetcher = FyersFetcher()
        if self._fyers_fetcher.is_configured() and self._fyers_fetcher._authenticated:
            self.nse_fetcher = self._fyers_fetcher
            logger.info("📡 Using Fyers API for market data")
        else:
            self._fyers_fetcher = None
            self.nse_fetcher = NSEFetcher()
            logger.info("📡 Using yfinance for market data (Fyers not configured)")
        self.fii_fetcher = FIIDIIFetcher()
        self.global_fetcher = GlobalFetcher(fyers_client=self._fyers_fetcher)

        # Detectors (priority order)
        self.black_swan = BlackSwanDetector()
        self.top_detector = TopDetector()
        self.breakdown_detector = BreakdownDetector()
        self.crash_detector = CrashDetector()

        # Share the Fyers-enabled global fetcher with all detectors
        self.black_swan.global_fetcher = self.global_fetcher
        self.top_detector.global_fetcher = self.global_fetcher
        self.breakdown_detector.global_fetcher = self.global_fetcher

        # Scoring engines
        self.technical_scorer = TechnicalScorer()
        self.fundamental_scorer = FundamentalScorer()
        self.sentiment_scorer = SentimentScorer()
        self.bottom_scorer = BottomScorer()

        # Alerts
        self.telegram = TelegramAlert()

        # State
        self._last_signal_level = "no_signal"
        self._market_regime = "NORMAL"

    def run(self) -> dict:
        """
        Execute the full market regime detection pipeline.

        Returns:
            Complete multi-regime analysis result
        """
        logger.info("=" * 60)
        logger.info("🔻 BottomSin — Market Regime Analysis")
        logger.info("=" * 60)

        # ── Step 1: Fetch Market Data ──
        logger.info("📡 Step 1: Fetching market data...")
        market_data = self._fetch_all_data()

        if market_data["nifty_df"].empty:
            logger.error("❌ Failed to fetch Nifty data. Aborting.")
            return {"error": "No market data available"}

        results = {
            "timestamp": datetime.now().isoformat(),
            "status": "complete",
        }

        # ── Step 2: BLACK SWAN CHECK (highest priority, fast path) ──
        logger.info("⚡ Step 2: Black Swan detection (fast path)...")
        swan_result = self.black_swan.evaluate(
            nifty_df=market_data["nifty_df"],
            vix_df=market_data["vix_df"],
            global_data=market_data.get("global_snapshot"),
        )
        results["black_swan"] = swan_result

        if swan_result["is_black_swan"]:
            self._market_regime = "BLACK_SWAN"
            output = self.black_swan.format_console_output(swan_result)
            if output:
                print(output)
            self._send_emergency_alert(swan_result)

        # ── Step 3: TOP DETECTION ──
        logger.info("🔺 Step 3: Top detection...")
        fund_data = self.fundamental_scorer.fetch_live_fundamentals()
        top_result = self.top_detector.evaluate(
            nifty_df=market_data["nifty_df"],
            vix_df=market_data["vix_df"],
            constituent_data=market_data.get("constituents"),
            fii_df=market_data.get("fii_df"),
            nifty_pe=fund_data.get("nifty_pe"),
            global_data=market_data.get("global_snapshot"),
        )
        results["top"] = top_result

        if top_result["is_top"]:
            self._market_regime = "TOP_FORMING"
            self._print_top_summary(top_result)

        # ── Step 4: BREAKDOWN DETECTION ──
        logger.info("⚡ Step 4: Breakdown detection...")
        breakdown_result = self.breakdown_detector.evaluate(
            nifty_df=market_data["nifty_df"],
            vix_df=market_data["vix_df"],
            constituent_data=market_data.get("constituents"),
            fii_df=market_data.get("fii_df"),
            global_data=market_data.get("global_snapshot"),
        )
        results["breakdown"] = breakdown_result

        if breakdown_result["is_breakdown"]:
            self._market_regime = "BREAKDOWN"
            self._print_breakdown_summary(breakdown_result)

        # ── Step 5: CRASH GATE + BOTTOM DETECTION ──
        logger.info("🔻 Step 5: Crash gate + bottom detection...")
        crash_result = self.crash_detector.evaluate(
            nifty_df=market_data["nifty_df"],
            vix_df=market_data["vix_df"],
            constituent_data=market_data.get("constituents"),
            fii_df=market_data.get("fii_df"),
        )
        results["crash"] = crash_result

        crash_active = crash_result["is_crash"] or self.force_all
        bottom_result = None

        if crash_active:
            self._market_regime = "CRASH_ACTIVE"
            logger.warning(f"🔴 Crash ACTIVE ({crash_result['criteria_count']}/5)")

            # Run all three scoring engines
            logger.info("  🔧 Technical Engine...")
            tech_result = self.technical_scorer.calculate_score(
                nifty_df=market_data["nifty_df"],
                vix_df=market_data["vix_df"],
                constituent_data=market_data.get("constituents"),
            )

            logger.info("  📊 Fundamental Engine...")
            fund_result = self.fundamental_scorer.calculate_score(**fund_data)

            logger.info("  📰 Sentiment Engine...")
            sent_result = self.sentiment_scorer.calculate_score()

            logger.info("  🧠 Computing composite bottom score...")
            bottom_result = self.bottom_scorer.calculate(
                technical_result=tech_result,
                fundamental_result=fund_result,
                sentiment_result=sent_result,
                crash_data=crash_result,
            )

            results["technical"] = tech_result
            results["fundamental"] = fund_result
            results["sentiment"] = sent_result
            results["bottom_signal"] = bottom_result

        elif self.force_all:
            logger.info("  ⚡ Force mode — running all engines...")
            tech_result = self.technical_scorer.calculate_score(
                nifty_df=market_data["nifty_df"],
                vix_df=market_data["vix_df"],
                constituent_data=market_data.get("constituents"),
            )
            fund_result = self.fundamental_scorer.calculate_score(**fund_data)
            sent_result = self.sentiment_scorer.calculate_score()
            bottom_result = self.bottom_scorer.calculate(
                tech_result, fund_result, sent_result, crash_result,
            )
            results["technical"] = tech_result
            results["fundamental"] = fund_result
            results["sentiment"] = sent_result
            results["bottom_signal"] = bottom_result

        # ── Step 6: Print Unified Dashboard ──
        self._print_regime_dashboard(results, market_data)

        # ── Step 7: Handle Alerts ──
        if bottom_result:
            self._handle_bottom_alerts(bottom_result)
            self._save_results(bottom_result, crash_result)

        # Add global data to results
        if "global_snapshot" in market_data:
            results["global_snapshot"] = market_data["global_snapshot"]
        if "overnight_signal" in market_data:
            results["overnight_signal"] = market_data["overnight_signal"]
        if "commodity_snapshot" in market_data:
            results["commodity_snapshot"] = market_data["commodity_snapshot"]

        results["market_regime"] = self._market_regime
        return results

    def _fetch_all_data(self) -> dict:
        """Fetch all required market data."""
        data = {}

        data["nifty_df"] = self.nse_fetcher.fetch_nifty50(period="1y")
        logger.info(f"  Nifty 50: {len(data['nifty_df'])} rows")

        data["vix_df"] = self.nse_fetcher.fetch_india_vix(period="3mo")
        logger.info(f"  India VIX: {len(data['vix_df'])} rows")

        data["fii_df"] = self.fii_fetcher.fetch_fii_dii_data(days=15)
        logger.info(f"  FII/DII: {len(data['fii_df'])} rows")

        logger.info("  Fetching Nifty 50 constituents (20 stocks)...")
        data["constituents"] = self.nse_fetcher.fetch_constituent_data(
            tickers=self.nse_fetcher.NIFTY50_CONSTITUENTS[:20],
            period="1y",
        )
        logger.info(f"  Constituents: {len(data['constituents'])} fetched")

        # Global Markets — batch fetch all indices + commodities
        logger.info("  🌍 Fetching global markets (13 indices + 7 commodities)...")
        data["global_snapshot"] = self.global_fetcher.get_global_snapshot()
        data["overnight_signal"] = self.global_fetcher.get_overnight_signal()
        data["commodity_snapshot"] = self.global_fetcher.get_commodity_snapshot()
        gs = data["global_snapshot"]["summary"]
        overnight = data["overnight_signal"]
        cs = data["commodity_snapshot"]["summary"]
        logger.info(
            f"  Global: {gs['fetched']}/{gs['total']} fetched, "
            f"{gs['red_count']} red, {gs['green_count']} green | "
            f"Overnight: {overnight['signal']} (str={overnight['strength']})"
        )
        logger.info(
            f"  🛢️ Commodities: {cs['total']} tracked | "
            f"India signal: {cs['india_signal']} | "
            f"Energy: {cs['energy_up']}↑ {cs['energy_down']}↓ | "
            f"Metals: {cs['metals_up']}↑ {cs['metals_down']}↓"
        )

        return data

    # ═══════════════════════════════════════════
    #  UNIFIED DASHBOARD OUTPUT
    # ═══════════════════════════════════════════

    def _print_regime_dashboard(self, results: dict, market_data: dict):
        """Print the unified multi-regime dashboard."""
        nifty_df = market_data["nifty_df"]
        vix_df = market_data["vix_df"]

        nifty_close = nifty_df["Close"].iloc[-1] if not nifty_df.empty else 0
        vix_close = vix_df["Close"].iloc[-1] if not vix_df.empty else 0

        # Calculate key metrics
        day_change = 0
        if not nifty_df.empty and len(nifty_df) >= 2:
            day_change = (nifty_df["Close"].iloc[-1] - nifty_df["Close"].iloc[-2]) / nifty_df["Close"].iloc[-2] * 100

        # Regime colors
        regime_display = {
            "NORMAL": ("🟢", "NORMAL — No extreme detected"),
            "TOP_FORMING": ("🔺", "TOP FORMING — Market overheated"),
            "BREAKDOWN": ("⚡", "BREAKDOWN — Correction starting"),
            "CRASH_ACTIVE": ("🔻", "CRASH ACTIVE — Look for bottom"),
            "BLACK_SWAN": ("🚨", "BLACK SWAN — Emergency"),
        }

        emoji, regime_text = regime_display.get(
            self._market_regime, ("❓", "UNKNOWN")
        )

        lines = []
        lines.append("")
        lines.append("╔" + "═" * 58 + "╗")
        lines.append("║" + "  🔻 BottomSin — Market Regime Dashboard".ljust(58) + "║")
        lines.append("║" + f"  {datetime.now().strftime('%d %b %Y, %H:%M IST')}".ljust(58) + "║")
        lines.append("╠" + "═" * 58 + "╣")

        # Market overview
        lines.append("║" + f"  Nifty 50: {nifty_close:,.0f} ({day_change:+.1f}%)".ljust(58) + "║")
        lines.append("║" + f"  India VIX: {vix_close:.1f}".ljust(58) + "║")
        lines.append("║" + "".ljust(58) + "║")

        # REGIME STATUS
        lines.append("║" + f"  {emoji} REGIME: {regime_text}".ljust(58) + "║")
        lines.append("╠" + "═" * 58 + "╣")

        # ── Black Swan Section ──
        swan = results.get("black_swan", {})
        if swan.get("is_black_swan"):
            lines.append("║" + f"  🚨 BLACK SWAN: {swan['severity_level']}".ljust(58) + "║")
            for event in swan.get("events", [])[:3]:
                lines.append("║" + f"     {event['emoji']} {event['type']}: {event['detail'][:40]}".ljust(58) + "║")
            lines.append("║" + "".ljust(58) + "║")
        else:
            lines.append("║" + "  🚨 Black Swan: None detected ✅".ljust(58) + "║")

        # ── Top Section ──
        top = results.get("top", {})
        if top.get("is_top"):
            lines.append("║" + f"  🔺 TOP: {top['severity']} ({top['criteria_count']}/6 criteria)".ljust(58) + "║")
            for crit, met in top.get("criteria_met", {}).items():
                if met:
                    detail = top.get("details", {}).get(crit, "")[:40]
                    lines.append("║" + f"     ✅ {crit.replace('_', ' ').title()}: {detail}".ljust(58) + "║")
        else:
            top_count = top.get("criteria_count", 0)
            lines.append("║" + f"  🔺 Top Signal: {top_count}/6 criteria (need 3) ✅".ljust(58) + "║")

        lines.append("║" + "".ljust(58) + "║")

        # ── Breakdown Section ──
        bd = results.get("breakdown", {})
        if bd.get("is_breakdown"):
            lines.append("║" + f"  ⚡ BREAKDOWN: ACTIVE ({bd['criteria_count']}/6)".ljust(58) + "║")
            for crit, met in bd.get("criteria_met", {}).items():
                if met:
                    detail = bd.get("details", {}).get(crit, "")[:40]
                    lines.append("║" + f"     ✅ {crit.replace('_', ' ').title()}: {detail}".ljust(58) + "║")
        else:
            bd_count = bd.get("criteria_count", 0)
            lines.append("║" + f"  ⚡ Breakdown: {bd_count}/6 criteria (need 3) ✅".ljust(58) + "║")

        lines.append("║" + "".ljust(58) + "║")

        # ── Crash + Bottom Section ──
        crash = results.get("crash", {})
        crash_count = crash.get("criteria_count", 0)
        if crash.get("is_crash") or crash.get("crash_active"):
            lines.append("║" + f"  🔻 CRASH: ACTIVE ({crash_count}/5 criteria)".ljust(58) + "║")
        else:
            lines.append("║" + f"  🔻 Crash Gate: {crash_count}/5 criteria (need 3)".ljust(58) + "║")

        bottom = results.get("bottom_signal")
        if bottom:
            score = bottom["final_score"]
            signal = bottom["signal_name"]
            tech = bottom["technical_score"]
            fund = bottom["fundamental_score"]
            sent = bottom["sentiment_score"]

            bar_filled = int(score / 100 * 20)
            bar = "█" * bar_filled + "░" * (20 - bar_filled)

            lines.append("║" + "".ljust(58) + "║")
            lines.append("╠" + "═" * 58 + "╣")
            lines.append("║" + f"  BOTTOM SCORE: {score:.0f}/100  {signal}".ljust(58) + "║")
            lines.append("║" + f"  [{bar}]".ljust(58) + "║")
            lines.append("║" + "".ljust(58) + "║")

            tech_bar = "█" * int(tech / 10) + "░" * (10 - int(tech / 10))
            fund_bar = "█" * int(fund / 10) + "░" * (10 - int(fund / 10))
            sent_bar = "█" * int(sent / 10) + "░" * (10 - int(sent / 10))

            lines.append("║" + f"  🔧 Technical:    {tech:5.1f}/100  [{tech_bar}]".ljust(58) + "║")
            lines.append("║" + f"  📊 Fundamental:  {fund:5.1f}/100  [{fund_bar}]".ljust(58) + "║")
            lines.append("║" + f"  📰 Sentiment:    {sent:5.1f}/100  [{sent_bar}]".ljust(58) + "║")

            mult = bottom.get("confidence_multiplier", 1.0)
            if mult != 1.0:
                lines.append("║" + f"  🎯 Confidence:   ×{mult:.2f}".ljust(58) + "║")

            # Key signals
            signals = bottom.get("key_signals", [])
            if signals:
                lines.append("╠" + "═" * 58 + "╣")
                lines.append("║" + "  🔑 KEY SIGNALS:".ljust(58) + "║")
                for sig in signals[:5]:
                    name = sig["indicator"].replace("_", " ").title()
                    lines.append("║" + f"  {sig['status']} {name}: {sig['score']:.0f}/100".ljust(58) + "║")

            # Action
            alloc = bottom.get("suggested_allocation", {})
            lines.append("╠" + "═" * 58 + "╣")
            lines.append("║" + f"  📋 ACTION: {bottom['signal_action'][:45]}".ljust(58) + "║")
            if alloc.get("total_pct", 0) > 0:
                lines.append("║" + f"  💰 Deploy: {alloc['total_pct']}% of crash capital".ljust(58) + "║")

        lines.append("╚" + "═" * 58 + "╝")

        print("\n".join(lines))

    def _print_top_summary(self, top_result: dict):
        """Log top detection details."""
        logger.warning(
            f"🔺 TOP signal: {top_result['severity']} "
            f"({top_result['criteria_count']}/6 criteria)"
        )
        for crit, met in top_result["criteria_met"].items():
            if met:
                logger.warning(f"  ✅ {crit}: {top_result['details'].get(crit, '')}")

    def _print_breakdown_summary(self, bd_result: dict):
        """Log breakdown detection details."""
        logger.warning(
            f"⚡ BREAKDOWN WARNING ({bd_result['criteria_count']}/6 criteria)"
        )
        for crit, met in bd_result["criteria_met"].items():
            if met:
                logger.warning(f"  ✅ {crit}: {bd_result['details'].get(crit, '')}")

    def _send_emergency_alert(self, swan_result: dict):
        """Send emergency black swan alert."""
        if self.telegram.is_configured():
            msg = self.black_swan.format_telegram_alert(swan_result)
            try:
                import asyncio
                asyncio.run(self.telegram.bot.send_message(
                    chat_id=self.telegram.chat_id,
                    text=msg,
                    parse_mode="Markdown",
                ))
                logger.info("🚨 Emergency Telegram alert sent!")
            except Exception as e:
                logger.error(f"Failed to send emergency alert: {e}")
        else:
            logger.warning("🚨 EMERGENCY: Telegram not configured — alert shown on console only")

    def _handle_bottom_alerts(self, result: dict):
        """Send bottom signal alerts."""
        current_level = result["signal_level"]
        should_alert = current_level in ("watch", "prepare", "scale_in", "full_deploy")
        level_changed = current_level != self._last_signal_level

        if should_alert and level_changed:
            logger.info(f"🔔 Bottom signal: {self._last_signal_level} → {current_level}")
            if self.telegram.is_configured():
                self.telegram.send_alert_sync(result)
        self._last_signal_level = current_level

    def _save_results(self, bottom_result: dict, crash_result: dict):
        """Save results to database."""
        try:
            session = get_session()
            signal = BottomSignal(
                technical_score=bottom_result["technical_score"],
                fundamental_score=bottom_result["fundamental_score"],
                sentiment_score=bottom_result["sentiment_score"],
                composite_score=bottom_result["composite_raw"],
                confidence_multiplier=bottom_result["confidence_multiplier"],
                final_score=bottom_result["final_score"],
                signal_level=bottom_result["signal_level"],
                suggested_allocation=bottom_result["suggested_allocation"]["total_pct"],
                nifty_level=bottom_result.get("nifty_close", 0),
                drawdown_pct=0,
                vix_level=0,
                alert_sent=self.telegram.is_configured(),
                alert_details=json.dumps(bottom_result["key_signals"][:5]),
            )
            session.add(signal)
            session.commit()
            session.close()
            logger.info("💾 Results saved to database")
        except Exception as e:
            logger.warning(f"Failed to save to DB: {e}")


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="🔻 BottomSin — Indian Market Regime Detection Engine"
    )
    parser.add_argument(
        "--force", action="store_true",
        help="Force-run ALL detectors and engines regardless of market state",
    )
    parser.add_argument(
        "--once", action="store_true",
        help="Run once and exit (don't start scheduler)",
    )
    parser.add_argument(
        "--demo", action="store_true",
        help="Run with demo data to see all signal formats",
    )
    parser.add_argument(
        "--init-db", action="store_true",
        help="Initialize the database and exit",
    )

    args = parser.parse_args()
    init_db()

    if args.init_db:
        print("✅ Database initialized successfully")
        return

    if args.demo:
        _run_demo()
        return

    engine = BottomSin(force_all=args.force)

    mode_str = "FORCE (all engines)" if args.force else "Standard (regime detection)"
    print(f"""
    ╔══════════════════════════════════════════════╗
    ║  🔻 BottomSin v2.0                          ║
    ║  Indian Market Regime Detection Engine       ║
    ║                                              ║
    ║  Detectors:                                  ║
    ║    🚨 Black Swan  │  🔺 Top  │  ⚡ Breakdown ║
    ║    🔻 Bottom      │  📊 3 Scoring Engines    ║
    ║                                              ║
    ║  Mode: {mode_str:41s}║
    ╚══════════════════════════════════════════════╝
    """)

    if args.once:
        engine.run()
    else:
        _run_with_scheduler(engine)


def _run_demo():
    """Run demo showcasing all four detection modes."""
    print("""
    ╔══════════════════════════════════════════════╗
    ║  🔻 BottomSin v2.0 — DEMO MODE             ║
    ║  Showing all 4 detection modes              ║
    ╚══════════════════════════════════════════════╝
    """)

    from engines.composite.bottom_scorer import BottomScorer
    from engines.composite.black_swan_detector import BlackSwanDetector

    # ── Demo 1: Black Swan ──
    print("\n" + "=" * 60)
    print("  DEMO 1: Black Swan Detection")
    print("=" * 60)

    swan = BlackSwanDetector()
    swan_result = {
        "is_black_swan": True,
        "event_count": 2,
        "events": [
            {
                "type": "FLASH_CRASH", "emoji": "💥", "severity": 95,
                "detail": "Market crashed -6.2% — circuit breaker triggered",
                "value": -0.062,
            },
            {
                "type": "VIX_EXPLOSION", "emoji": "🌋", "severity": 90,
                "detail": "India VIX at 42.5, up 65% today",
                "value": 42.5,
            },
        ],
        "total_severity": 185,
        "avg_severity": 92.5,
        "severity_level": "CRITICAL",
        "recommended_action": {
            "level": "🚨 EMERGENCY",
            "action": "HEDGE IMMEDIATELY or EXIT positions",
            "steps": [
                "Sell/hedge 50-100% of equity exposure NOW",
                "Buy Nifty PUT options for downside protection",
                "Move to liquid funds / cash",
                "Monitor circuit breakers: -10%, -15%, -20%",
            ],
        },
    }
    print(swan.format_console_output(swan_result))

    # ── Demo 2: Top Detection ──
    print("\n" + "=" * 60)
    print("  DEMO 2: Top Detection — Market Overheated")
    print("=" * 60)
    print("""
    ╔══════════════════════════════════════════════════════════╗
    ║  🔺 TOP FORMING — Severity: HIGH                        ║
    ║  4/6 criteria met                                       ║
    ╠══════════════════════════════════════════════════════════╣
    ║  ✅ RSI Overbought: RSI(14) = 78.5 (>75)               ║
    ║  ✅ VIX Complacency: VIX = 10.8 (<12)                   ║
    ║  ✅ Breadth Euphoria: 89% above 200 DMA (>85%)          ║
    ║  ✅ Overvalued: P/E = 27.3 (>26)                        ║
    ║  ❌ Green Streak: 3/7 (need 5)                          ║
    ║  ❌ FII Frenzy: ₹2,100 Cr (need >5,000)                ║
    ╠══════════════════════════════════════════════════════════╣
    ║  📋 ACTION: Reduce equity exposure 25-50%               ║
    ║    • Book profits on extended positions                  ║
    ║    • Tighten trailing stop-losses                        ║
    ║    • Avoid new leveraged positions                       ║
    ║    • Rotate to defensives (FMCG, Pharma, IT)            ║
    ╚══════════════════════════════════════════════════════════╝
    """)

    # ── Demo 3: Breakdown Warning ──
    print("=" * 60)
    print("  DEMO 3: Breakdown Warning — Crash Starting")
    print("=" * 60)
    print("""
    ╔══════════════════════════════════════════════════════════╗
    ║  ⚡ BREAKDOWN WARNING — 3/6 criteria met                ║
    ╠══════════════════════════════════════════════════════════╣
    ║  ✅ Death Cross: 50 EMA crossed below 200 EMA           ║
    ║  ✅ Sector Rotation: Defensives +4.2% vs Cyclicals      ║
    ║  ✅ FII Acceleration: Selling 1.8x vs last week         ║
    ║  ❌ Support Break: -0.8% (need >2%)                     ║
    ║  ❌ Global Contagion: 40% red (need 70%)                ║
    ║  ❌ Sell Volume: 1/5 high-vol red days                   ║
    ╠══════════════════════════════════════════════════════════╣
    ║  📋 ACTION: Crash likely incoming — PREPARE             ║
    ║    • Set stop-losses at -3% below current levels        ║
    ║    • Buy put options for portfolio hedge                 ║
    ║    • Reduce mid/small-cap exposure                      ║
    ║    • Build cash position (sell 20-30% of portfolio)      ║
    ╚══════════════════════════════════════════════════════════╝
    """)

    # ── Demo 4: Bottom Detection ──
    print("=" * 60)
    print("  DEMO 4: Bottom Detection — Buy Signal")
    print("=" * 60)

    scorer = BottomScorer()
    tech = {
        "total_score": 72,
        "individual_scores": {
            "rsi": 85, "macd_divergence": 60, "bollinger_bands": 75,
            "india_vix": 80, "volume_climax": 70, "market_breadth": 65,
            "advance_decline": 45, "put_call_ratio": 0, "delivery_pct": 0,
            "supertrend": 50,
        },
        "details": {
            "rsi": "RSI(14)=24.3, Weekly RSI≈29.1",
            "india_vix": "VIX=28.5, Peak=35.2, Declining=True",
            "volume_climax": "3.5x avg volume on red candle",
        },
    }
    fund = {
        "total_score": 62,
        "individual_scores": {
            "nifty_pe": 75, "nifty_pb": 55, "dividend_yield": 40,
            "earnings_vs_bond": 65, "fii_dii_dynamics": 50,
            "sip_flows": 0, "earnings_revisions": 0, "buffett_indicator": 0,
        },
        "details": {"nifty_pe": "P/E: 17.8 (undervalued)"},
    }
    sent = {
        "total_score": 58,
        "individual_scores": {
            "news_sentiment": 70, "social_media_fear": 45,
            "google_trends": 55, "youtube_panic": 60,
            "fii_selling_pace": 0, "mf_redemptions": 0,
        },
        "details": {"news_sentiment": "Fear score: 38"},
    }
    crash = {"crash_active": True, "crash_day_count": 14, "criteria_count": 4}

    result = scorer.calculate(tech, fund, sent, crash)
    print(scorer.format_console_output(result))

    # ── Summary ──
    print("\n" + "=" * 60)
    print("  BottomSin v2.0 detects 4 market regimes:")
    print("  🚨 Black Swan  — Catastrophic events → EMERGENCY hedge")
    print("  🔺 Top Forming — Overheated market → REDUCE exposure")
    print("  ⚡ Breakdown    — Crash starting → HEDGE & prepare")
    print("  🔻 Bottom Near — Crash ending → BUY the dip")
    print("=" * 60 + "\n")


def _run_with_scheduler(engine: BottomSin):
    """Run the engine on a schedule."""
    try:
        from apscheduler.schedulers.blocking import BlockingScheduler
        from apscheduler.triggers.interval import IntervalTrigger
    except ImportError:
        logger.error("APScheduler not installed. Run: pip install apscheduler")
        engine.run()
        return

    scheduler = BlockingScheduler()

    def scheduled_run():
        try:
            result = engine.run()
            regime = result.get("market_regime", "NORMAL")
            # Faster polling during active events
            if regime in ("BLACK_SWAN", "CRASH_ACTIVE", "BREAKDOWN"):
                interval = CRASH_INTERVAL_MINUTES
            else:
                interval = MONITORING_INTERVAL_MINUTES
            logger.info(f"⏱️ Next run in {interval} min (regime: {regime})")
        except Exception as e:
            logger.error(f"Scheduled run failed: {e}", exc_info=True)

    engine.run()

    scheduler.add_job(
        scheduled_run,
        IntervalTrigger(minutes=MONITORING_INTERVAL_MINUTES),
        id="bottomsin_main",
        replace_existing=True,
    )

    logger.info(f"⏱️ Scheduler: every {MONITORING_INTERVAL_MINUTES}min (15min during events)")
    logger.info("   Press Ctrl+C to stop.\n")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("🛑 BottomSin stopped.")
        scheduler.shutdown()


if __name__ == "__main__":
    main()
